"""Assemblage des services et diffusion temps réel vers les navigateurs (WebSocket)."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from .alerts.service import AlertService
from . import portfolio
from .auth import Auth
from .analysis.screener import Screener
from .jobs import Jobs
from .market.lsx import LSPrices
from .analysis.service import AnalysisService
from .config import Settings
from .db import USER_ID, Database
from .market.demo import DemoProvider
from .market.provider import Provider, Quote, Tick
from .market.service import MarketService
from .market.yahoo import YahooProvider
from .notify.channels import Notifier

log = logging.getLogger(__name__)

FLUSH_INTERVAL_S = 0.5


@dataclass(eq=False)  # identité = hashable, pour être rangé dans un set
class Client:
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=200))
    symbols: set[str] = field(default_factory=set)


class Hub:
    """Regroupe les ticks et les pousse aux clients par lots (toutes les 500 ms)."""

    def __init__(self, market: MarketService) -> None:
        self.market = market
        self.clients: set[Client] = set()
        self._pending: dict[str, Quote] = {}
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._flush_loop(), name="hub-flush")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def on_quote(self, q: Quote, _tick: Tick) -> None:
        self._pending[q.symbol] = q

    def send(self, client: Client, msg: dict) -> None:
        try:
            client.queue.put_nowait(msg)
        except asyncio.QueueFull:
            pass  # client trop lent : il rattrapera au lot suivant

    def broadcast(self, msg: dict) -> None:
        for c in list(self.clients):
            self.send(c, msg)

    async def on_event(self, event: dict) -> None:
        self.broadcast({"type": "alert_event", "event": event})

    async def _flush_loop(self) -> None:
        while True:
            await asyncio.sleep(FLUSH_INTERVAL_S)
            if not self._pending or not self.clients:
                continue
            batch, self._pending = self._pending, {}
            self.broadcast({"type": "quotes", "quotes": [self.market.snapshot(q) for q in batch.values()]})


class Core:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.db = Database(settings.data_dir / "stockwatch.db")
        self.auth = Auth(self.db, settings.password)
        provider: Provider = DemoProvider() if settings.provider == "demo" else YahooProvider()
        self.market = MarketService(provider)
        self.notifier = Notifier(self.db, settings.data_dir, settings.vapid_subject)
        self.alerts = AlertService(self.db, self.notifier, settings.public_url)
        self.hub = Hub(self.market)
        self.analysis = AnalysisService(self.db, self.market)
        self.ls = LSPrices()
        self.screener = Screener(self.db, provider)
        self.jobs = Jobs(self)
        self.market.add_listener(self.alerts.on_quote)
        self.market.add_listener(self.hub.on_quote)
        self.alerts.add_listener(self.hub.on_event)

    async def start(self) -> None:
        self.hub.start()
        self.analysis.start()
        self.jobs.start()
        await self.market.start()
        await self.sync_symbols()

    async def stop(self) -> None:
        await self.hub.stop()
        await self.analysis.stop()
        await self.jobs.stop()
        await self.market.stop()
        await self.notifier.close()
        await self.ls.client.close()

    # --- symboles suivis en permanence -----------------------------------------
    def watchlist_tickers(self) -> list[str]:
        return [r["ticker"] for r in self.db.all(
            """SELECT i.ticker FROM watchlist_items i JOIN watchlists w ON w.id = i.watchlist_id
               WHERE w.user_id = ? ORDER BY w.position, i.position""", (USER_ID,))]

    async def sync_symbols(self) -> None:
        self.alerts.reload()
        base = set(self.watchlist_tickers()) | self.alerts.tickers() | {p["symbol"] for p in self.screener.today()}
        await self.market.set_base_symbols(base | portfolio.needed_symbols(self.db, self.market.quotes))
        # 2e passe : les devises des titres en portefeuille ne sont connues qu'une fois leurs cotations chargées.
        await self.market.set_base_symbols(base | portfolio.needed_symbols(self.db, self.market.quotes))

    # --- authentification -------------------------------------------------------------------------
    @property
    def auth_required(self) -> bool:
        return self.auth.required

    def check_token(self, token: str | None) -> bool:
        return self.auth.check_token(token)
