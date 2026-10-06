"""Marché simulé (marche aléatoire), pour développer hors ligne ou le week-end : SW_PROVIDER=demo."""

from __future__ import annotations

import asyncio
import math
import random
import time

from .hours import exchange_for
from .provider import Bar, History, NewsItem, Provider, Quote, SearchResult, Tick, TickHandler

CATALOG: dict[str, tuple[str, str, float]] = {
    "AAPL": ("Apple Inc.", "USD", 230.0),
    "NVDA": ("NVIDIA Corporation", "USD", 180.0),
    "MSFT": ("Microsoft Corporation", "USD", 510.0),
    "TSLA": ("Tesla, Inc.", "USD", 330.0),
    "AMZN": ("Amazon.com, Inc.", "USD", 220.0),
    "MC.PA": ("LVMH Moët Hennessy Louis Vuitton", "EUR", 548.0),
    "AIR.PA": ("Airbus SE", "EUR", 190.0),
    "TTE.PA": ("TotalEnergies SE", "EUR", 56.0),
    "GALP.LS": ("Galp Energia", "EUR", 16.5),
    "EDP.LS": ("EDP - Energias de Portugal", "EUR", 3.9),
    "SAP.DE": ("SAP SE", "EUR", 240.0),
    "^GSPC": ("S&P 500", "USD", 6650.0),
    "^IXIC": ("NASDAQ Composite", "USD", 22500.0),
    "^FCHI": ("CAC 40", "EUR", 7850.0),
    "PSI20.LS": ("PSI", "EUR", 9400.0),
    "^STOXX50E": ("EURO STOXX 50", "EUR", 5500.0),
    "EURUSD=X": ("EUR/USD", "USD", 1.17),
}
STEP_S = {"1D": 60, "5D": 300, "1M": 1800, "6M": 86400, "YTD": 86400, "1Y": 86400, "5Y": 604800, "MAX": 2592000, "5YD": 86400}
SPAN_S = {"1D": 6.5 * 3600, "5D": 5 * 86400, "1M": 30 * 86400, "6M": 182 * 86400, "1Y": 365 * 86400,
          "5Y": 5 * 365 * 86400, "5YD": 5 * 365 * 86400, "MAX": 20 * 365 * 86400}


class DemoProvider(Provider):
    name = "demo"

    def __init__(self, seed: int = 42, tick_interval: float = 1.0) -> None:
        self._rng = random.Random(seed)
        self._symbols: set[str] = set()
        self._tick_interval = tick_interval
        self._state: dict[str, dict] = {}
        for sym, (_, _, base) in CATALOG.items():
            prev = base
            price = base * (1 + self._rng.gauss(0, 0.012))
            self._state[sym] = {"prev": prev, "price": price, "open": prev, "high": max(prev, price),
                                "low": min(prev, price), "volume": 0.0}

    def _known(self, symbol: str) -> bool:
        return symbol in CATALOG

    async def search(self, q: str) -> list[SearchResult]:
        ql = q.lower().strip()
        return [
            SearchResult(symbol=s, name=n, exchange_name=exchange_for(s).name, type="INDEX" if s.startswith("^") else "EQUITY", currency=c)
            for s, (n, c, _) in CATALOG.items()
            if ql and (ql in s.lower() or ql in n.lower())
        ][:10]

    async def quote(self, symbol: str) -> Quote | None:
        if not self._known(symbol):
            return None
        name, cur, base = CATALOG[symbol]
        st = self._state[symbol]
        ex = exchange_for(symbol)
        return Quote(symbol=symbol, name=name, currency=cur, exchange=ex.code, exchange_name=ex.name,
                     price=st["price"], prev_close=st["prev"], open=st["open"], high=st["high"], low=st["low"],
                     volume=st["volume"], ts=time.time(), market_cap=base * 2e9, pe=24.3, dividend_yield=1.2,
                     high_52w=base * 1.25, low_52w=base * 0.78, avg_volume=4e6)

    def _walk(self, symbol: str, period: str) -> list[Bar]:
        rng = random.Random(f"{symbol}-{period}")
        step = STEP_S[period]
        now = int(time.time())
        span = SPAN_S.get(period, 280 * 86400)
        n = max(10, int(span // step))
        end_price = self._state[symbol]["price"]
        vol = 0.002 * math.sqrt(step / 60)
        closes = [end_price]
        for _ in range(n - 1):
            closes.append(closes[-1] / (1 + rng.gauss(0, min(vol, 0.08))))
        closes.reverse()
        bars = []
        for i, c in enumerate(closes):
            o = closes[i - 1] if i else c
            bars.append(Bar(time=now - (n - 1 - i) * step, open=o, high=max(o, c) * (1 + abs(rng.gauss(0, vol / 3))),
                            low=min(o, c) * (1 - abs(rng.gauss(0, vol / 3))), close=c, volume=rng.uniform(1e4, 1e5)))
        return bars

    async def history(self, symbol: str, period: str) -> History:
        period = period.upper()
        bars = self._walk(symbol, period) if self._known(symbol) else []
        prev = self._state[symbol]["prev"] if self._known(symbol) and period in ("1D", "5D") else None
        return History(symbol=symbol, period=period, interval_s=STEP_S[period], prev_close=prev, bars=bars)

    async def intraday(self, symbols: list[str]) -> dict[str, list[tuple[int, float]]]:
        out = {}
        for s in symbols:
            bars = self._walk(s, "1D")[::5] if self._known(s) else []
            out[s] = [(b.time, b.close) for b in bars]
        return out

    async def news(self, symbol: str, name: str = "") -> list[NewsItem]:
        return [NewsItem(title=f"{CATALOG.get(symbol, (symbol,))[0]} : actualité de démonstration", source="Démo",
                         url="https://example.com", ts=time.time() - 3600)]

    async def set_symbols(self, symbols: set[str]) -> None:
        self._symbols = {s for s in symbols if self._known(s)}

    async def stream(self, on_tick: TickHandler) -> None:
        while True:
            await asyncio.sleep(self._tick_interval)
            for sym in list(self._symbols):
                if self._rng.random() < 0.4:
                    continue
                st = self._state[sym]
                st["price"] *= 1 + self._rng.gauss(0, 0.0012)
                st["high"] = max(st["high"], st["price"])
                st["low"] = min(st["low"], st["price"])
                st["volume"] += self._rng.uniform(100, 5000)
                await on_tick(Tick(symbol=sym, price=st["price"], ts=time.time(), day_volume=st["volume"]))
