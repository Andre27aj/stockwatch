"""Branche le moteur d'alertes sur le flux de cotations : évaluation, historique, envoi."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from urllib.parse import quote as urlquote

from ..db import USER_ID, Database, dumps
from ..market.hours import EXCHANGES, is_open, local_date
from ..market.provider import Quote, Tick
from ..notify.channels import Message, Notifier
from ..user_settings import enabled_channels, get_settings, in_dnd
from . import messages
from .engine import Snapshot, evaluate

log = logging.getLogger(__name__)

EventListener = Callable[[dict], Awaitable[None]]


def event_out(row: dict) -> dict:
    return {
        "id": row["id"], "alert_id": row["alert_id"], "ticker": row["ticker"], "type": row["type"],
        "triggered_at": row["triggered_at"], "price": row["price"], "payload": row["payload"],
        "delivered_channels": row["delivered_channels"], "read": bool(row["read"]),
    }


class AlertService:
    def __init__(self, db: Database, notifier: Notifier, public_url: str) -> None:
        self.db = db
        self.notifier = notifier
        self.public_url = public_url.rstrip("/")
        self._by_ticker: dict[str, list[dict]] = defaultdict(list)
        self._listeners: list[EventListener] = []
        self._bg: set[asyncio.Task] = set()
        self.reload()

    def add_listener(self, fn: EventListener) -> None:
        self._listeners.append(fn)

    def reload(self) -> None:
        idx: dict[str, list[dict]] = defaultdict(list)
        for a in self.db.all("SELECT * FROM alerts WHERE user_id = ? AND enabled = 1", (USER_ID,)):
            idx[a["ticker"]].append(a)
        self._by_ticker = idx

    def tickers(self) -> set[str]:
        return set(self._by_ticker)

    async def on_quote(self, q: Quote, tick: Tick) -> None:
        alerts = self._by_ticker.get(q.symbol)
        if not alerts or q.price is None:
            return
        ex = EXCHANGES.get(q.exchange, EXCHANGES["US"])
        now = time.time()
        snap = Snapshot(price=q.price, prev_close=q.prev_close, ts=tick.ts, market_open=is_open(ex),
                        local_date=local_date(ex, now))
        changed = False
        for alert in list(alerts):
            fire, state = evaluate(alert, snap, now)
            if state != alert["state"]:
                alert["state"] = state
                self.db.execute("UPDATE alerts SET state = ? WHERE id = ?", (dumps(state), alert["id"]))
            if fire is None:
                continue
            changed = True
            alert["last_triggered_at"] = now
            disable = alert["frequency"] == "once"
            self.db.execute("UPDATE alerts SET last_triggered_at = ?, enabled = ? WHERE id = ?",
                            (now, 0 if disable else 1, alert["id"]))
            title, body = messages.build(alert, fire, q.name or q.symbol, q.currency)
            payload = {
                "title": title, "body": body, "rule": messages.describe(alert, q.currency), "name": q.name,
                "currency": q.currency, "change_pct": fire.change_pct, "threshold": fire.threshold,
                "direction": fire.direction, "level": fire.level, "note": alert.get("note") or "",
            }
            cur = self.db.execute(
                "INSERT INTO alert_events (alert_id, ticker, type, triggered_at, price, payload) VALUES (?, ?, ?, ?, ?, ?)",
                (alert["id"], q.symbol, alert["type"], now, fire.price, dumps(payload)),
            )
            event_id = cur.lastrowid
            task = asyncio.create_task(self._deliver(event_id, alert, Message(
                title=title, body=body, url=f"{self.public_url}/stock/{urlquote(q.symbol, safe='')}?event={event_id}",
                tag=f"alert-{alert['id']}", direction=fire.direction,
            )))
            self._bg.add(task)
            task.add_done_callback(self._bg.discard)
        if changed:
            self.reload()

    async def _deliver(self, event_id: int, alert: dict, msg: Message) -> None:
        settings = get_settings(self.db)
        silenced = in_dnd(settings)
        delivered: list[str] = []
        if not silenced:
            channels = [c for c in alert["channels"] if c in enabled_channels(settings)]
            delivered = await self.notifier.dispatch(channels, msg, settings)
        row = self.db.one("SELECT * FROM alert_events WHERE id = ?", (event_id,))
        if row is None:
            return
        row["payload"]["silenced"] = silenced
        self.db.execute("UPDATE alert_events SET delivered_channels = ?, payload = ? WHERE id = ?",
                        (dumps(delivered), dumps(row["payload"]), event_id))
        row["delivered_channels"] = delivered
        out = event_out(row)
        for fn in self._listeners:
            try:
                await fn(out)
            except Exception:
                log.exception("listener d'événement")
