"""Interface commune des fournisseurs de données de marché."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import Literal

from pydantic import BaseModel

Period = Literal["1D", "5D", "1M", "6M", "YTD", "1Y", "5Y", "MAX"]
PERIODS: tuple[str, ...] = ("1D", "5D", "1M", "6M", "YTD", "1Y", "5Y", "MAX")


class Quote(BaseModel):
    symbol: str
    name: str = ""
    currency: str = ""
    exchange: str = "US"  # code de place interne (cf. hours.EXCHANGES)
    exchange_name: str = ""
    quote_type: str = "EQUITY"
    price: float | None = None
    prev_close: float | None = None
    open: float | None = None
    high: float | None = None
    low: float | None = None
    volume: float | None = None
    ts: float | None = None  # horodatage (epoch s) du dernier prix
    market_cap: float | None = None
    pe: float | None = None
    dividend_yield: float | None = None  # en %
    high_52w: float | None = None
    low_52w: float | None = None
    avg_volume: float | None = None
    # Fondamentaux complémentaires (en % pour les taux de croissance et la marge)
    sector: str = ""
    industry: str = ""
    forward_pe: float | None = None
    price_to_book: float | None = None
    revenue_growth: float | None = None
    earnings_growth: float | None = None
    profit_margin: float | None = None
    debt_to_equity: float | None = None
    beta: float | None = None
    target_mean: float | None = None
    analyst_count: float | None = None
    analyst_rating: str = ""
    short_pct_float: float | None = None  # part du flottant vendue à découvert, en %


class Tick(BaseModel):
    symbol: str
    price: float
    ts: float
    day_volume: float | None = None
    # True si le prix vient du flux temps réel, False s'il vient d'un rafraîchissement périodique.
    streamed: bool = True


class Bar(BaseModel):
    time: int
    open: float
    high: float
    low: float
    close: float
    volume: float = 0


class History(BaseModel):
    symbol: str
    period: str
    interval_s: int
    prev_close: float | None = None
    bars: list[Bar]


class SearchResult(BaseModel):
    symbol: str
    name: str
    exchange_name: str = ""
    type: str = ""
    currency: str = ""


class NewsItem(BaseModel):
    title: str
    source: str = ""
    url: str
    ts: float | None = None


TickHandler = Callable[[Tick], Awaitable[None]]


class Provider(ABC):
    name: str = "base"

    @abstractmethod
    async def search(self, q: str) -> list[SearchResult]: ...

    @abstractmethod
    async def quote(self, symbol: str) -> Quote | None:
        """Instantané complet (prix + fondamentaux). None si le symbole est introuvable."""

    @abstractmethod
    async def history(self, symbol: str, period: str) -> History: ...

    @abstractmethod
    async def intraday(self, symbols: list[str]) -> dict[str, list[tuple[int, float]]]:
        """Courbe du jour (pas ~5 min) pour les sparklines."""

    async def news(self, symbol: str, name: str = "") -> list[NewsItem]:
        return []

    @abstractmethod
    async def stream(self, on_tick: TickHandler) -> None:
        """Boucle infinie : appelle on_tick à chaque nouveau prix des symboles abonnés."""

    @abstractmethod
    async def set_symbols(self, symbols: set[str]) -> None:
        """Met à jour l'ensemble des symboles suivis en temps réel."""
