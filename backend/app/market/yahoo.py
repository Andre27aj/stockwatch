"""Fournisseur Yahoo Finance : flux temps réel (WebSocket Yahoo) + historique/recherche via yfinance.

Gratuit et sans clé, couvre US et Europe. yfinance est bloquant : chaque appel passe par
asyncio.to_thread et les réponses sont mises en cache pour ne pas se faire limiter.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
from typing import Any

import websockets
import yfinance as yf

from .hours import exchange_for
from .provider import Bar, History, NewsItem, Provider, Quote, SearchResult, Tick, TickHandler

log = logging.getLogger(__name__)

STREAM_URL = "wss://streamer.finance.yahoo.com/?version=2"
HEARTBEAT_S = 15

# période -> (period yfinance, interval yfinance, secondes par barre)
YF_PERIODS: dict[str, tuple[str, str, int]] = {
    "1D": ("1d", "1m", 60),
    "5D": ("5d", "5m", 300),
    "1M": ("1mo", "30m", 1800),
    "6M": ("6mo", "1d", 86400),
    "YTD": ("ytd", "1d", 86400),
    "1Y": ("1y", "1d", 86400),
    "5Y": ("5y", "1wk", 604800),
    "MAX": ("max", "1mo", 2592000),
    # Interne (analyse) : 5 ans en barres journalières, pour les indicateurs et le backtest.
    "5YD": ("5y", "1d", 86400),
}
HISTORY_TTL = {"1D": 30, "5D": 120}
DEFAULT_HISTORY_TTL = 900


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


GENERIC_WORDS = {"inc", "corp", "corporation", "company", "co", "sa", "se", "plc", "ag", "nv", "group", "groupe",
                 "holding", "holdings", "the", "ltd", "limited", "de", "class", "and", "et"}


def news_keywords(symbol: str, name: str) -> list[str]:
    """Mots qui identifient l'entreprise dans un titre : ticker (sans suffixe de place) + début du nom."""
    base = symbol.split(".")[0].lstrip("^").split("=")[0]
    words = [w for w in re.findall(r"[A-Za-zÀ-ÿ0-9&'-]+", name or "") if w.lower() not in GENERIC_WORDS]
    keys = []
    if len(base) >= 3 and not base.isdigit():
        keys.append(base)
    # Ticker = acronyme du nom (AMD = Advanced Micro Devices) : le premier mot seul serait trop vague.
    is_acronym = len(words) >= len(base) and "".join(w[0] for w in words[: len(base)]).upper() == base.upper()
    if words and len(words[0]) >= 3 and not is_acronym:
        keys.append(words[0])
    return list({k.lower(): k for k in reversed(keys)}.values())[::-1]  # sans doublon de casse (GALP/Galp)


def _pct(v: Any) -> float | None:
    """Ratio Yahoo (0,12) → pourcentage (12)."""
    f = _num(v)
    return None if f is None else f * 100


class _TTLCache:
    def __init__(self) -> None:
        self._data: dict[Any, tuple[float, Any]] = {}

    def get(self, key: Any, ttl: float) -> Any | None:
        hit = self._data.get(key)
        if hit and time.monotonic() - hit[0] < ttl:
            return hit[1]
        return None

    def set(self, key: Any, value: Any) -> None:
        self._data[key] = (time.monotonic(), value)


class YahooProvider(Provider):
    name = "yahoo"

    def __init__(self) -> None:
        self._cache = _TTLCache()
        self._symbols: set[str] = set()
        self._ws: Any = None
        self._decoder = yf.AsyncWebSocket(verbose=False)  # utilisé uniquement pour décoder le protobuf
        self._sem = asyncio.Semaphore(6)

    async def _run(self, fn, *args, **kwargs):
        async with self._sem:
            return await asyncio.to_thread(fn, *args, **kwargs)

    # --- Recherche ---------------------------------------------------------
    async def search(self, q: str) -> list[SearchResult]:
        q = q.strip()
        if not q:
            return []
        cached = self._cache.get(("search", q.lower()), 3600)
        if cached is not None:
            return cached

        def run() -> list[SearchResult]:
            s = yf.Search(q, max_results=10, news_count=0, enable_fuzzy_query=True)
            out = []
            # Les paires de devises (ex. AMD=X, le dram arménien) polluent la recherche d'actions :
            # on ne les garde que si la requête ressemble à une paire (EURUSD, EUR/USD, EURUSD=X).
            wants_fx = bool(re.fullmatch(r"[A-Za-z]{3}[/ ]?[A-Za-z]{3}(=X)?", q))
            allowed = {"EQUITY", "ETF", "INDEX", "CRYPTOCURRENCY", "MUTUALFUND"} | ({"CURRENCY"} if wants_fx else set())
            for r in s.quotes:
                if r.get("quoteType") not in allowed:
                    continue
                out.append(SearchResult(
                    symbol=r["symbol"],
                    name=r.get("longname") or r.get("shortname") or r["symbol"],
                    exchange_name=r.get("exchDisp") or r.get("exchange") or "",
                    type=r.get("quoteType", ""),
                ))
            return out

        res = await self._run(run)
        self._cache.set(("search", q.lower()), res)
        return res

    # --- Cotation ------------------------------------------------------------
    async def quote(self, symbol: str) -> Quote | None:
        cached = self._cache.get(("quote", symbol), 20)
        if cached is not None:
            return cached

        def run() -> Quote | None:
            info = yf.Ticker(symbol).info or {}
            price = _num(info.get("regularMarketPrice") or info.get("currentPrice"))
            if price is None:
                return None
            ex = exchange_for(symbol, info.get("exchange"))
            dy = _num(info.get("dividendYield"))
            return Quote(
                symbol=symbol,
                name=info.get("longName") or info.get("shortName") or symbol,
                currency=info.get("currency") or "",
                exchange=ex.code,
                exchange_name=info.get("fullExchangeName") or ex.name,
                quote_type=info.get("quoteType") or "EQUITY",
                price=price,
                prev_close=_num(info.get("regularMarketPreviousClose") or info.get("previousClose")),
                open=_num(info.get("regularMarketOpen")),
                high=_num(info.get("regularMarketDayHigh")),
                low=_num(info.get("regularMarketDayLow")),
                volume=_num(info.get("regularMarketVolume")),
                ts=_num(info.get("regularMarketTime")),
                market_cap=_num(info.get("marketCap")),
                pe=_num(info.get("trailingPE")),
                dividend_yield=dy,
                high_52w=_num(info.get("fiftyTwoWeekHigh")),
                low_52w=_num(info.get("fiftyTwoWeekLow")),
                avg_volume=_num(info.get("averageDailyVolume3Month") or info.get("averageVolume")),
                sector=info.get("sector") or "",
                industry=info.get("industry") or "",
                forward_pe=_num(info.get("forwardPE")),
                price_to_book=_num(info.get("priceToBook")),
                revenue_growth=_pct(info.get("revenueGrowth")),
                earnings_growth=_pct(info.get("earningsGrowth")),
                profit_margin=_pct(info.get("profitMargins")),
                debt_to_equity=_num(info.get("debtToEquity")),
                beta=_num(info.get("beta")),
                target_mean=_num(info.get("targetMeanPrice")),
                analyst_count=_num(info.get("numberOfAnalystOpinions")),
                analyst_rating=info.get("recommendationKey") or "",
                short_pct_float=_pct(info.get("shortPercentOfFloat")),
            )

        try:
            q = await self._run(run)
        except Exception as e:  # ticker inconnu, réseau…
            log.warning("quote %s: %s", symbol, e)
            return None
        if q:
            self._cache.set(("quote", symbol), q)
        return q

    # --- Historique ----------------------------------------------------------
    async def history(self, symbol: str, period: str) -> History:
        period = period.upper()
        yf_period, interval, step = YF_PERIODS[period]
        key = ("history", symbol, period)
        cached = self._cache.get(key, HISTORY_TTL.get(period, DEFAULT_HISTORY_TTL))
        if cached is not None:
            return cached

        def run() -> History:
            t = yf.Ticker(symbol)
            # Analyse (5YD) : cours ajustés des dividendes, pour que les bilans comptent le rendement total.
            df = t.history(period=yf_period, interval=interval, auto_adjust=(period == "5YD"), prepost=False)
            bars = []
            for ts, row in df.iterrows():
                c = _num(row.get("Close"))
                if c is None:
                    continue
                bars.append(Bar(
                    time=int(ts.timestamp()),
                    open=_num(row.get("Open")) or c,
                    high=_num(row.get("High")) or c,
                    low=_num(row.get("Low")) or c,
                    close=c,
                    volume=_num(row.get("Volume")) or 0,
                ))
            prev_close = None
            if period in ("1D", "5D"):
                try:
                    prev_close = _num(t.fast_info.regular_market_previous_close)
                except Exception:
                    prev_close = None
            return History(symbol=symbol, period=period, interval_s=step, prev_close=prev_close, bars=bars)

        h = await self._run(run)
        self._cache.set(key, h)
        return h

    async def intraday(self, symbols: list[str]) -> dict[str, list[tuple[int, float]]]:
        out: dict[str, list[tuple[int, float]]] = {}
        missing = []
        for s in symbols:
            c = self._cache.get(("intraday", s), 180)
            if c is None:
                missing.append(s)
            else:
                out[s] = c
        if missing:
            def run() -> dict[str, list[tuple[int, float]]]:
                df = yf.download(missing, period="1d", interval="5m", group_by="ticker", progress=False,
                                 auto_adjust=False, threads=True, multi_level_index=True)
                res: dict[str, list[tuple[int, float]]] = {}
                for s in missing:
                    try:
                        col = df[s]["Close"]
                    except KeyError:
                        res[s] = []
                        continue
                    res[s] = [(int(ts.timestamp()), float(v)) for ts, v in col.dropna().items()]
                return res

            try:
                fetched = await self._run(run)
            except Exception as e:
                log.warning("intraday %s: %s", missing, e)
                fetched = {s: [] for s in missing}
            for s, pts in fetched.items():
                self._cache.set(("intraday", s), pts)
                out[s] = pts
        return out

    async def news(self, symbol: str, name: str = "") -> list[NewsItem]:
        """Actus qui citent vraiment l'entreprise dans leur titre.

        La recherche Yahoo par ticker renvoie beaucoup d'articles sur d'autres sociétés (tous étiquetés
        avec le ticker) : on cherche aussi par nom, puis on ne garde que les titres qui mentionnent
        le ticker ou le nom.
        """
        keywords = news_keywords(symbol, name)
        cached = self._cache.get(("news", symbol), 600)
        if cached is not None:
            return cached

        def run() -> list[NewsItem]:
            raw: dict[str, dict] = {}
            for q in dict.fromkeys([symbol, *keywords]):
                for n in yf.Search(q, max_results=0, news_count=15).news or []:
                    if n.get("link"):
                        raw.setdefault(n["link"], n)
            pattern = re.compile(r"\b(" + "|".join(re.escape(k) for k in keywords) + r")\b", re.I) if keywords else None
            out = [NewsItem(title=n.get("title", ""), source=n.get("publisher", ""), url=url,
                            ts=_num(n.get("providerPublishTime")))
                   for url, n in raw.items() if pattern is None or pattern.search(n.get("title", ""))]
            out.sort(key=lambda x: x.ts or 0, reverse=True)
            return out[:15]

        try:
            res = await self._run(run)
        except Exception as e:
            log.warning("news %s: %s", symbol, e)
            return []  # pas de mise en cache d'un échec : on réessaiera au prochain appel
        self._cache.set(("news", symbol), res)
        return res

    # --- Temps réel ----------------------------------------------------------
    async def set_symbols(self, symbols: set[str]) -> None:
        added = symbols - self._symbols
        removed = self._symbols - symbols
        self._symbols = set(symbols)
        ws = self._ws
        if ws is None:
            return
        try:
            if added:
                await ws.send(json.dumps({"subscribe": sorted(added)}))
            if removed:
                await ws.send(json.dumps({"unsubscribe": sorted(removed)}))
        except Exception as e:
            log.info("set_symbols: %s (sera renvoyé à la reconnexion)", e)

    async def stream(self, on_tick: TickHandler) -> None:
        backoff = 1.0
        while True:
            try:
                async with websockets.connect(STREAM_URL, ping_interval=20, open_timeout=15) as ws:
                    self._ws = ws
                    backoff = 1.0
                    log.info("Flux Yahoo connecté (%d symboles)", len(self._symbols))
                    if self._symbols:
                        await ws.send(json.dumps({"subscribe": sorted(self._symbols)}))
                    heartbeat = asyncio.create_task(self._heartbeat(ws))
                    try:
                        async for raw in ws:
                            await self._handle(raw, on_tick)
                    finally:
                        heartbeat.cancel()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("Flux Yahoo interrompu : %s — reconnexion dans %.0fs", e, backoff)
            self._ws = None
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)

    async def _heartbeat(self, ws: Any) -> None:
        # Yahoo coupe les abonnements inactifs : on les renouvelle régulièrement.
        while True:
            await asyncio.sleep(HEARTBEAT_S)
            if self._symbols:
                await ws.send(json.dumps({"subscribe": sorted(self._symbols)}))

    async def _handle(self, raw: str | bytes, on_tick: TickHandler) -> None:
        try:
            msg = json.loads(raw)
            data = self._decoder._decode_message(msg.get("message", ""))
        except Exception:
            return
        symbol = data.get("id")
        price = _num(data.get("price"))
        if not symbol or price is None or symbol not in self._symbols:
            return
        # On ne garde que la séance régulière (1) : pré-marché / après-clôture sont ignorés en V1.
        if data.get("market_hours") not in (None, 1):
            return
        ts = (_num(data.get("time")) or time.time() * 1000) / 1000
        await on_tick(Tick(symbol=symbol, price=price, ts=ts, day_volume=_num(data.get("day_volume"))))
