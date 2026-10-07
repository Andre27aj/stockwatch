"""Tâches de fond : battement de cœur, surveillance du flux, sauvegardes, récap de clôture."""

from __future__ import annotations

import asyncio
import logging
import shutil
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import httpx

from . import fmt, portfolio
from .market.service import change_of
from .notify.channels import Message
from .user_settings import enabled_channels, get_settings, in_dnd

if TYPE_CHECKING:
    from .core import Core

log = logging.getLogger(__name__)

HEARTBEAT_EVERY_S = 300
BACKUP_KEEP = 14
BACKUP_HOUR = "03:00"


class Jobs:
    def __init__(self, core: Core) -> None:
        self.c = core
        self.backup_dir = core.settings.data_dir / "backups"
        self.extra_backup_dir = core.settings.backup_dir
        self._task: asyncio.Task | None = None
        self._last_heartbeat = 0.0
        self.stream_alerted = False
        self.last_heartbeat: dict | None = None
        self._picks_task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="jobs")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def _loop(self) -> None:
        await asyncio.sleep(30)  # laisse le flux démarrer
        while True:
            for job in (self.refresh_ls, self.check_stream, self.heartbeat, self.daily_backup, self.daily_recap,
                        self.daily_picks, self.daily_pick_outcomes):
                try:
                    await job()
                except Exception:
                    log.exception("tâche %s", job.__name__)
            await asyncio.sleep(60)

    def _now(self, settings: dict) -> datetime:
        return datetime.now(ZoneInfo(settings.get("timezone") or "Europe/Paris"))

    async def _notify(self, title: str, body: str, settings: dict, path: str = "/") -> list[str]:
        channels = [ch for ch in settings.get("default_channels", []) if ch in enabled_channels(settings)]
        if not channels or in_dnd(settings):
            return []
        url = f"{self.c.settings.public_url.rstrip('/')}{path}"
        return await self.c.notifier.dispatch(channels, Message(title=title, body=body, url=url, tag="system"), settings)

    # --- actions à surveiller ------------------------------------------------------------------------------
    def start_picks(self, trigger: str = "manual") -> bool:
        """Lance la sélection en arrière-plan (plusieurs minutes) ; False si elle tourne déjà."""
        if self._picks_task and not self._picks_task.done():
            started = self.c.screener.status.get("started_at") or 0
            if time.time() - started < 15 * 60:
                return False
            self._picks_task.cancel()  # sélection bloquée depuis plus de 15 min : on repart de zéro
        self._picks_task = asyncio.create_task(self._run_picks(trigger), name="picks")
        return True

    async def _run_picks(self, trigger: str) -> None:
        settings = get_settings(self.c.db)
        try:
            picks = await self.c.screener.run(settings["ai"], trigger)
        except Exception:
            return
        await self.c.sync_symbols()  # prix en direct des 5 titres du jour
        if trigger == "auto" and settings["picks"].get("notify") and picks:
            await self._notify("Actions à surveiller aujourd'hui",
                               " · ".join(p["symbol"] for p in picks) + "\nOuvre l'app pour voir pourquoi.", settings)

    async def daily_picks(self) -> None:
        settings = get_settings(self.c.db)
        pk = settings["picks"]
        now = self._now(settings)
        if not pk.get("enabled") or now.weekday() >= 5 or now.strftime("%H:%M") < (pk.get("time") or "08:00"):
            return
        if self.c.db.kv_get("picks_date") == now.date().isoformat():
            return
        self.c.db.kv_set("picks_date", now.date().isoformat())
        self.start_picks("auto")

    async def daily_pick_outcomes(self) -> None:
        settings = get_settings(self.c.db)
        now = self._now(settings)
        if now.strftime("%H:%M") < "23:00" or self.c.db.kv_get("pick_outcomes_date") == now.date().isoformat():
            return
        self.c.db.kv_set("pick_outcomes_date", now.date().isoformat())
        await self.c.screener.update_outcomes()

    async def refresh_ls(self) -> None:
        await self.c.ls.refresh(portfolio.positions(self.c.db))

    # --- surveillance du flux de prix ----------------------------------------------------------------
    async def check_stream(self) -> None:
        settings = get_settings(self.c.db)
        health = self.c.market.stream_health()
        if not settings["monitoring"].get("stream_alerts"):
            self.stream_alerted = not health["ok"]
            return
        if not health["ok"] and not self.stream_alerted:
            self.stream_alerted = True
            await self._notify("StockWatch : flux de prix interrompu",
                               f"Aucun prix en direct depuis 15 min pour : {', '.join(health['stale'])}. "
                               "Les alertes sur ces places sont suspendues jusqu'au retour du flux.", settings)
        elif health["ok"] and self.stream_alerted:
            self.stream_alerted = False
            await self._notify("StockWatch : flux de prix rétabli", "Les prix en direct arrivent de nouveau.", settings)

    # --- battement de cœur (surveillance externe) -------------------------------------------------------
    async def heartbeat(self, force: bool = False) -> dict | None:
        settings = get_settings(self.c.db)
        url = (settings["monitoring"].get("heartbeat_url") or "").strip()
        if not url or (not force and time.time() - self._last_heartbeat < HEARTBEAT_EVERY_S):
            return None
        self._last_heartbeat = time.time()
        health = self.c.market.stream_health()
        # healthchecks.io : /fail signale un problème ; le corps du message apparaît dans le tableau de bord.
        target = url if health["ok"] else url.rstrip("/") + "/fail"
        body = "ok" if health["ok"] else "flux interrompu : " + ", ".join(health["stale"])
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.post(target, content=body.encode())
            self.last_heartbeat = {"at": time.time(), "ok": r.status_code < 300, "status": r.status_code}
        except httpx.HTTPError as e:
            self.last_heartbeat = {"at": time.time(), "ok": False, "error": e.__class__.__name__}
        return self.last_heartbeat

    # --- sauvegardes ----------------------------------------------------------------------------------
    def backup_now(self) -> Path:
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        dest = self.backup_dir / f"stockwatch-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
        with self.c.db.lock:
            target = sqlite3.connect(dest)
            try:
                self.c.db.conn.backup(target)
            finally:
                target.close()
        backups = sorted(self.backup_dir.glob("stockwatch-*.db"))
        for old in backups[:-BACKUP_KEEP]:
            old.unlink(missing_ok=True)
        if self.extra_backup_dir:
            try:
                self.extra_backup_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, self.extra_backup_dir / dest.name)
                for old in sorted(self.extra_backup_dir.glob("stockwatch-*.db"))[:-BACKUP_KEEP]:
                    old.unlink(missing_ok=True)
            except OSError as e:
                log.warning("copie de sauvegarde vers %s : %s", self.extra_backup_dir, e)
        self.c.db.kv_set("last_backup", str(time.time()))
        return dest

    def backups(self) -> list[dict]:
        if not self.backup_dir.exists():
            return []
        return [{"name": p.name, "size": p.stat().st_size, "at": p.stat().st_mtime}
                for p in sorted(self.backup_dir.glob("stockwatch-*.db"), reverse=True)]

    async def daily_backup(self) -> None:
        settings = get_settings(self.c.db)
        now = self._now(settings)
        last = float(self.c.db.kv_get("last_backup") or 0)
        due_today = now.strftime("%H:%M") >= BACKUP_HOUR
        last_day = datetime.fromtimestamp(last, now.tzinfo).date() if last else None
        if (due_today and last_day != now.date()) or (last and time.time() - last > 26 * 3600) or not last:
            path = await asyncio.to_thread(self.backup_now)
            log.info("Sauvegarde : %s", path.name)

    # --- récap de clôture -----------------------------------------------------------------------------
    def build_recap(self) -> tuple[str, str] | None:
        quotes = self.c.market.quotes
        moves = []
        for sym in self.c.watchlist_tickers():
            q = quotes.get(sym)
            if q:
                _, pct = change_of(q)
                if pct is not None:
                    moves.append((sym, pct))
        if not moves:
            return None
        moves.sort(key=lambda m: m[1], reverse=True)
        avg = sum(p for _, p in moves) / len(moves)
        lines = [" · ".join(f"{s} {fmt.signed_pct(p)}" for s, p in moves[:12])]
        since = time.time() - 86400
        n_alerts = self.c.db.one("SELECT COUNT(*) AS n FROM alert_events WHERE triggered_at >= ?", (since,))["n"]
        if n_alerts:
            lines.append(f"{n_alerts} alerte{'s' if n_alerts > 1 else ''} déclenchée{'s' if n_alerts > 1 else ''} aujourd'hui.")
        pf = portfolio.summary(self.c.db, quotes, self.c.ls)
        if pf["positions"] and pf["total"]["value"]:
            t = pf["total"]
            lines.append(f"Portefeuille : {fmt.price(t['value'], 'EUR')} ({fmt.signed_pct(t['day_pct'] or 0)} aujourd'hui, "
                         f"{fmt.num(t['day_pnl'], 2)} €).")
        title = f"Clôture : watchlist {fmt.signed_pct(avg)} en moyenne"
        return title, "\n".join(lines)

    async def daily_recap(self, force: bool = False) -> bool:
        settings = get_settings(self.c.db)
        rc = settings["recap"]
        now = self._now(settings)
        if not force:
            if not rc.get("enabled") or now.weekday() >= 5 or now.strftime("%H:%M") < (rc.get("time") or "22:15"):
                return False
            if self.c.db.kv_get("recap_date") == now.date().isoformat():
                return False
            self.c.db.kv_set("recap_date", now.date().isoformat())
        built = self.build_recap()
        if not built:
            return False
        await self._notify(*built, settings, path="/watchlist")
        return True


