"""État de marché en mémoire : dernières cotations, abonnements temps réel, fraîcheur des données."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from .hours import EXCHANGES, market_status
from .provider import Provider, Quote, Tick

log = logging.getLogger(__name__)

INDICES = ["^GSPC", "^IXIC", "^FCHI", "PSI20.LS", "^STOXX50E", "EURUSD=X"]

# Sans tick temps réel depuis ce délai, on rafraîchit par requête (titres peu liquides, flux coupé…).
POLL_IF_SILENT_S = 90
FULL_REFRESH_S = 300
# Au-delà de ce délai sans tick pendant la séance, le prix est signalé « différé ».
DELAYED_AFTER_S = 600

QuoteListener = Callable[[Quote, Tick], Awaitable[None]]


def change_of(q: Quote) -> tuple[float | None, float | None]:
    if q.price is None or not q.prev_close:
        return None, None
    ch = q.price - q.prev_close
    return ch, ch / q.prev_close * 100


class MarketService:
    def __init__(self, provider: Provider) -> None:
        self.provider = provider
        self.quotes: dict[str, Quote] = {}
        self._last_stream: dict[str, float] = {}
        self._last_refresh: dict[str, float] = {}
        self._base: set[str] = set(INDICES)
        self._clients: dict[str, int] = {}
        self._listeners: list[QuoteListener] = []
        self._tasks: list[asyncio.Task] = []
        self._fetching: dict[str, asyncio.Task] = {}
        self.connected = False

    # --- cycle de vie -------------------------------------------------------
    def add_listener(self, fn: QuoteListener) -> None:
        self._listeners.append(fn)

    async def start(self) -> None:
        self._tasks = [
            asyncio.create_task(self.provider.stream(self._on_tick), name="market-stream"),
            asyncio.create_task(self._refresh_loop(), name="market-refresh"),
        ]
        await self._apply_subscriptions()

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    # --- abonnements ----------------------------------------------------------
    @property
    def symbols(self) -> set[str]:
        return self._base | {s for s, n in self._clients.items() if n > 0}

    async def set_base_symbols(self, symbols: set[str]) -> None:
        """Symboles suivis en permanence : indices + watchlist + titres avec alertes."""
        self._base = set(INDICES) | set(symbols)
        await self._apply_subscriptions()

    async def client_subscribe(self, symbols: set[str]) -> None:
        for s in symbols:
            self._clients[s] = self._clients.get(s, 0) + 1
        await self._apply_subscriptions()

    async def client_unsubscribe(self, symbols: set[str]) -> None:
        for s in symbols:
            if s in self._clients:
                self._clients[s] -= 1
                if self._clients[s] <= 0:
                    del self._clients[s]
        await self._apply_subscriptions()

    async def _apply_subscriptions(self) -> None:
        syms = self.symbols
        await self.provider.set_symbols(syms)
        missing = [s for s in syms if s not in self.quotes]
        if missing:
            await asyncio.gather(*(self.get_quote(s) for s in missing))

    # --- cotations ------------------------------------------------------------
    async def get_quote(self, symbol: str, force: bool = False) -> Quote | None:
        if symbol in self.quotes and not force:
            return self.quotes[symbol]
        # Évite de lancer plusieurs requêtes simultanées pour le même symbole.
        task = self._fetching.get(symbol)
        if task is None:
            task = asyncio.create_task(self.provider.quote(symbol))
            self._fetching[symbol] = task
            task.add_done_callback(lambda _t, s=symbol: self._fetching.pop(s, None))
        fresh = await asyncio.shield(task)
        if fresh is None:
            return self.quotes.get(symbol)
        self._merge(fresh)
        return self.quotes[symbol]

    def _merge(self, fresh: Quote) -> None:
        cur = self.quotes.get(fresh.symbol)
        self._last_refresh[fresh.symbol] = time.time()
        if cur and cur.ts and fresh.ts and cur.ts > fresh.ts:
            # Le flux a un prix plus récent que la requête : on garde prix et extrêmes du jour.
            fresh = fresh.model_copy(update={"price": cur.price, "ts": cur.ts, "high": cur.high, "low": cur.low,
                                             "volume": cur.volume})
        self.quotes[fresh.symbol] = fresh

    async def _on_tick(self, tick: Tick) -> None:
        q = self.quotes.get(tick.symbol)
        if q is None:
            q = await self.get_quote(tick.symbol)
            if q is None:
                return
        if tick.streamed:
            self._last_stream[tick.symbol] = time.time()
            self.connected = True
        if q.ts and tick.ts < q.ts:
            return
        q = q.model_copy(update={
            "price": tick.price,
            "ts": tick.ts,
            "high": max(q.high, tick.price) if q.high is not None else tick.price,
            "low": min(q.low, tick.price) if q.low is not None else tick.price,
            "volume": tick.day_volume if tick.day_volume is not None else q.volume,
        })
        self.quotes[tick.symbol] = q
        for fn in self._listeners:
            try:
                await fn(q, tick)
            except Exception:
                log.exception("listener sur %s", tick.symbol)

    async def _refresh_loop(self) -> None:
        while True:
            await asyncio.sleep(30)
            now = time.time()
            due = []
            for s in self.symbols:
                silent = now - self._last_stream.get(s, 0) > POLL_IF_SILENT_S
                age = now - self._last_refresh.get(s, 0)
                if (silent and age > 60) or age > FULL_REFRESH_S:
                    due.append(s)
            for s in due:
                before = self.quotes.get(s)
                try:
                    q = await self.get_quote(s, force=True)
                except Exception as e:
                    log.warning("rafraîchissement %s : %s", s, e)
                    continue
                if q and q.price is not None and (before is None or before.price != q.price):
                    # Prix obtenu par requête : on le fait passer par le même circuit qu'un tick.
                    await self._on_tick(Tick(symbol=s, price=q.price, ts=q.ts or now, day_volume=q.volume, streamed=False))

    # --- santé du flux ----------------------------------------------------------------------------------
    def stream_health(self, silent_after_s: float = 900) -> dict:
        """Places ouvertes dont aucun titre suivi n'a reçu de prix temps réel depuis `silent_after_s`."""
        now = time.time()
        by_ex: dict[str, list[str]] = {}
        for s in self._base:
            q = self.quotes.get(s)
            if q:
                by_ex.setdefault(q.exchange, []).append(s)
        stale = []
        for code, syms in by_ex.items():
            ex = EXCHANGES.get(code)
            if not ex or market_status(ex)["status"] != "open":
                continue
            last = max((self._last_stream.get(s, 0) for s in syms), default=0)
            # Juste après l'ouverture, on laisse le temps aux premiers échanges d'arriver.
            if now - last > silent_after_s and self._open_for(ex) > silent_after_s:
                stale.append(ex.name)
        return {"ok": not stale, "stale": sorted(stale)}

    @staticmethod
    def _open_for(ex) -> float:
        from datetime import datetime

        now = datetime.now(ex.zone)
        opened = now.replace(hour=ex.open.hour, minute=ex.open.minute, second=0, microsecond=0)
        return (now - opened).total_seconds()

    # --- présentation ---------------------------------------------------------
    def freshness(self, q: Quote, status: str) -> str:
        if status != "open":
            return "closed"
        now = time.time()
        if now - self._last_stream.get(q.symbol, 0) < DELAYED_AFTER_S:
            return "live"
        if q.ts and now - q.ts < DELAYED_AFTER_S:
            return "live"
        return "delayed"

    def snapshot(self, q: Quote) -> dict[str, Any]:
        ex = EXCHANGES.get(q.exchange, EXCHANGES["US"])
        st = market_status(ex)
        change, change_pct = change_of(q)
        d = q.model_dump()
        d.update(change=change, change_pct=change_pct, market=st, freshness=self.freshness(q, st["status"]))
        return d
