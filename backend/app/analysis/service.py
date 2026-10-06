"""Orchestration des analyses : chiffres (code) puis analystes IA (Ollama), une analyse à la fois.

- À la demande depuis la fiche d'un titre.
- Automatiquement chaque soir de semaine (heure réglable) pour toute la watchlist.
Une seule analyse tourne à la fois : un petit PC sans carte graphique ne supporte pas mieux.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from ..db import USER_ID, Database, dumps
from ..market.service import MarketService
from ..user_settings import get_settings
from . import llm, quant

log = logging.getLogger(__name__)

QUANT_TTL_S = 600
KEEP_PER_TICKER = 30


class AnalysisService:
    def __init__(self, db: Database, market: MarketService) -> None:
        self.db = db
        self.market = market
        self._queue: asyncio.Queue[tuple[str, str]] = asyncio.Queue()
        self.status: dict[str, dict] = {}
        self._quant_cache: dict[str, tuple[float, dict]] = {}
        self._tasks: list[asyncio.Task] = []

    def start(self) -> None:
        self._tasks = [asyncio.create_task(self._worker(), name="analysis-worker"),
                       asyncio.create_task(self._nightly_loop(), name="analysis-nightly")]

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()

    # --- chiffres -----------------------------------------------------------------------------------
    async def quant(self, symbol: str) -> dict:
        hit = self._quant_cache.get(symbol)
        if hit and time.monotonic() - hit[0] < QUANT_TTL_S:
            return hit[1]
        h = await self.market.provider.history(symbol, "5YD")
        q = await self.market.get_quote(symbol)
        price = q.price if q and q.price is not None else None
        result = await asyncio.to_thread(quant.analyze, h.bars, price)
        self._quant_cache[symbol] = (time.monotonic(), result)
        return result

    # --- file d'attente -------------------------------------------------------------------------------
    def enqueue(self, symbol: str, trigger: str = "manual") -> dict:
        cur = self.status.get(symbol)
        if cur and cur["state"] in ("queued", "running"):
            return cur
        self.status[symbol] = {"state": "queued", "step": None, "trigger": trigger, "queued_at": time.time()}
        self._queue.put_nowait((symbol, trigger))
        return self.status[symbol]

    async def _worker(self) -> None:
        while True:
            symbol, trigger = await self._queue.get()
            try:
                await self.run(symbol, trigger)
            except Exception as e:
                log.exception("analyse %s", symbol)
                self.status[symbol] = {"state": "error", "error": str(e), "finished_at": time.time()}

    async def run(self, symbol: str, trigger: str = "manual") -> int:
        self.status[symbol] = {"state": "running", "step": "quant", "trigger": trigger, "started_at": time.time()}
        self._quant_cache.pop(symbol, None)
        qd = await self.quant(symbol)
        q = await self.market.get_quote(symbol)
        snap = self.market.snapshot(q) if q else {"symbol": symbol, "name": symbol, "currency": ""}
        settings = get_settings(self.db)
        ai = settings["ai"]
        reports: dict[str, dict] = {}
        error = None

        if ai.get("enabled"):
            client = llm.Ollama(ai.get("url") or "http://127.0.0.1:11434")
            news = [{"title": n.title, "source": n.source,
                     "date": datetime.fromtimestamp(n.ts).strftime("%d/%m") if n.ts else "?"}
                    for n in await self.market.provider.news(symbol, snap.get("name") or "")]
            name, cur, ind = snap.get("name") or symbol, snap.get("currency", ""), qd["indicators"]
            inputs = {
                "technical": llm.technical_data(name, symbol, cur, ind, qd.get("signal")),
                "fundamental": llm.fundamental_data(snap, ind),
                "news": llm.news_data(name, symbol, news),
            }
            texts: dict[str, str] = {}
            try:
                for role in llm.ANALYST_ORDER:
                    self.status[symbol]["step"] = role
                    if role == "contrarian":
                        inputs[role] = llm.contrarian_data(texts)
                    elif role == "synthesis":
                        inputs[role] = llm.synthesis_data(name, symbol, cur, texts, qd["cone"], qd["backtest"], qd.get("signal"))
                    model = (ai.get("models") or {}).get(role) or ai.get("model")
                    text, secs = await client.chat(model, llm.ROLES[role]["system"], inputs[role])
                    if role == "synthesis":
                        fixed = llm.fixed_sections(cur, qd["cone"], qd.get("signal"))
                        text = f"{text}\n\n{fixed}" if fixed else text
                    texts[role] = text
                    reports[role] = {"label": llm.ROLES[role]["label"], "text": text, "model": model, "seconds": round(secs, 1)}
            except llm.OllamaError as e:
                error = str(e)
        else:
            error = "IA locale désactivée : active-la dans Réglages › IA locale."

        cur_ = self.db.execute(
            "INSERT INTO analyses (ticker, created_at, trigger, quant, reports, error) VALUES (?, ?, ?, ?, ?, ?)",
            (symbol, time.time(), trigger, dumps(qd), dumps(reports), error),
        )
        self.db.execute(
            """DELETE FROM analyses WHERE ticker = ? AND id NOT IN
               (SELECT id FROM analyses WHERE ticker = ? ORDER BY created_at DESC LIMIT ?)""",
            (symbol, symbol, KEEP_PER_TICKER),
        )
        self.status[symbol] = {"state": "done" if not error else "partial", "error": error, "finished_at": time.time()}
        return cur_.lastrowid

    def latest(self, symbol: str) -> dict | None:
        return self.db.one("SELECT * FROM analyses WHERE ticker = ? ORDER BY created_at DESC LIMIT 1", (symbol,))

    # --- analyse du soir --------------------------------------------------------------------------------
    async def _nightly_loop(self) -> None:
        while True:
            await asyncio.sleep(60)
            try:
                self._nightly_tick()
            except Exception:
                log.exception("analyse du soir")

    def _nightly_tick(self, now: datetime | None = None) -> bool:
        settings = get_settings(self.db)
        ai = settings["ai"]
        if not ai.get("enabled") or not ai.get("nightly"):
            return False
        tz = ZoneInfo(settings.get("timezone") or "Europe/Paris")
        now = (now or datetime.now(tz)).astimezone(tz)
        if now.weekday() >= 5 or now.strftime("%H:%M") < (ai.get("nightly_time") or "22:30"):
            return False
        today = now.date().isoformat()
        if self.db.kv_get("analysis_nightly_date") == today:
            return False
        self.db.kv_set("analysis_nightly_date", today)
        tickers = [r["ticker"] for r in self.db.all(
            """SELECT i.ticker FROM watchlist_items i JOIN watchlists w ON w.id = i.watchlist_id
               WHERE w.user_id = ? ORDER BY i.position""", (USER_ID,))]
        for t in tickers:
            self.enqueue(t, "nightly")
        log.info("Analyse du soir : %d titres en file", len(tickers))
        return True
