"""Horaires des places de cotation, jours fériés compris.

Statuts : "open" (séance), "pre" (pré-marché), "post" (après-clôture), "closed".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import holidays
from dateutil.easter import easter


def _euronext_holidays(year: int) -> set[date]:
    e = easter(year)
    return {
        date(year, 1, 1),
        e - timedelta(days=2),  # Vendredi saint
        e + timedelta(days=1),  # Lundi de Pâques
        date(year, 5, 1),
        date(year, 12, 25),
        date(year, 12, 26),
    }


def _financial(market: str, year: int) -> set[date]:
    return set(holidays.financial_holidays(market, years=year).keys())


@lru_cache(maxsize=64)
def _holidays_for(kind: str, year: int) -> frozenset[date]:
    if kind == "euronext":
        return frozenset(_euronext_holidays(year))
    return frozenset(_financial(kind, year)) if kind else frozenset()


@dataclass(frozen=True)
class Exchange:
    code: str
    name: str
    tz: str
    open: time
    close: time
    pre_open: time | None = None
    post_close: time | None = None
    holiday_kind: str = ""
    # Marché des changes : ouvert 24 h sur 5 jours.
    fx: bool = False
    aliases: tuple[str, ...] = field(default=())

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.tz)

    def is_trading_day(self, d: date) -> bool:
        return d.weekday() < 5 and d not in _holidays_for(self.holiday_kind, d.year)


EXCHANGES: dict[str, Exchange] = {
    e.code: e
    for e in [
        Exchange("US", "New York", "America/New_York", time(9, 30), time(16, 0), time(4, 0), time(20, 0), "XNYS",
                 aliases=("NMS", "NYQ", "NGM", "NCM", "ASE", "PCX", "BTS", "NAS", "NYS", "SNP", "NIM", "DJI", "WCB", "CXI")),
        Exchange("PA", "Paris", "Europe/Paris", time(9, 0), time(17, 30), holiday_kind="euronext", aliases=("PAR", "ENX")),
        Exchange("LS", "Lisbonne", "Europe/Lisbon", time(8, 0), time(16, 30), holiday_kind="euronext", aliases=("LIS",)),
        Exchange("AS", "Amsterdam", "Europe/Amsterdam", time(9, 0), time(17, 30), holiday_kind="euronext", aliases=("AMS",)),
        Exchange("BR", "Bruxelles", "Europe/Brussels", time(9, 0), time(17, 30), holiday_kind="euronext", aliases=("BRU",)),
        Exchange("DE", "Francfort", "Europe/Berlin", time(9, 0), time(17, 30), holiday_kind="XETR", aliases=("GER", "ETR", "FRA", "STO")),
        Exchange("MI", "Milan", "Europe/Rome", time(9, 0), time(17, 30), holiday_kind="euronext", aliases=("MIL",)),
        Exchange("MC", "Madrid", "Europe/Madrid", time(9, 0), time(17, 30), holiday_kind="XMAD", aliases=("MCE",)),
        Exchange("SW", "Zurich", "Europe/Zurich", time(9, 0), time(17, 30), holiday_kind="XSWX", aliases=("EBS",)),
        Exchange("L", "Londres", "Europe/London", time(8, 0), time(16, 30), holiday_kind="XLON", aliases=("LSE", "IOB")),
        Exchange("FX", "Devises", "America/New_York", time(0, 0), time(0, 0), fx=True, aliases=("CCY",)),
    ]
}

_ALIASES = {a: e.code for e in EXCHANGES.values() for a in e.aliases}
_SUFFIX = {"PA": "PA", "LS": "LS", "AS": "AS", "BR": "BR", "DE": "DE", "F": "DE", "MI": "MI", "MC": "MC", "SW": "SW", "L": "L"}
_INDEX_EXCHANGE = {"^FCHI": "PA", "^STOXX50E": "DE", "^GDAXI": "DE", "^AEX": "AS", "^FTSE": "L", "^IBEX": "MC", "^SSMI": "SW"}


def exchange_for(symbol: str, yahoo_exchange: str | None = None) -> Exchange:
    """Place de cotation d'un symbole Yahoo (suffixe .PA, .LS, =X…) ou du code d'échange renvoyé par Yahoo."""
    s = symbol.upper()
    if s.endswith("=X"):
        return EXCHANGES["FX"]
    if s in _INDEX_EXCHANGE:
        return EXCHANGES[_INDEX_EXCHANGE[s]]
    if "." in s:
        code = _SUFFIX.get(s.rsplit(".", 1)[1])
        if code:
            return EXCHANGES[code]
    if yahoo_exchange and yahoo_exchange.upper() in _ALIASES:
        return EXCHANGES[_ALIASES[yahoo_exchange.upper()]]
    return EXCHANGES["US"]


def _at(d: date, t: time, tz: ZoneInfo) -> datetime:
    return datetime.combine(d, t, tzinfo=tz)


def market_status(ex: Exchange, now: datetime | None = None) -> dict:
    """Statut courant + prochaine ouverture / clôture (ISO 8601, UTC)."""
    tz = ex.zone
    now = (now or datetime.now(tz)).astimezone(tz)

    if ex.fx:
        # Ouvert du dimanche 17 h au vendredi 17 h (heure de New York).
        wd, t = now.weekday(), now.time()
        closed = wd == 5 or (wd == 4 and t >= time(17)) or (wd == 6 and t < time(17))
        if closed:
            days_to_sunday = (6 - wd) % 7
            nxt = _at(now.date() + timedelta(days=days_to_sunday), time(17), tz)
            return {"status": "closed", "next_open": nxt.isoformat(), "next_close": None}
        days_to_friday = (4 - wd) % 7
        return {"status": "open", "next_open": None, "next_close": _at(now.date() + timedelta(days=days_to_friday), time(17), tz).isoformat()}

    today = now.date()
    t = now.time()
    if ex.is_trading_day(today):
        if ex.open <= t < ex.close:
            return {"status": "open", "next_open": None, "next_close": _at(today, ex.close, tz).isoformat()}
        if ex.pre_open and ex.pre_open <= t < ex.open:
            return {"status": "pre", "next_open": _at(today, ex.open, tz).isoformat(), "next_close": None}
        if t < ex.open:
            return {"status": "closed", "next_open": _at(today, ex.open, tz).isoformat(), "next_close": None}
        status = "post" if ex.post_close and t < ex.post_close else "closed"
    else:
        status = "closed"

    d = today + timedelta(days=1)
    while not ex.is_trading_day(d):
        d += timedelta(days=1)
    return {"status": status, "next_open": _at(d, ex.open, tz).isoformat(), "next_close": None}


def is_open(ex: Exchange, now: datetime | None = None) -> bool:
    return market_status(ex, now)["status"] == "open"


def local_date(ex: Exchange, ts: float) -> str:
    return datetime.fromtimestamp(ts, ex.zone).date().isoformat()
