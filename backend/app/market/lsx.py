"""Prix LS Exchange (Lang & Schwarz), la bourse partenaire de Trade Republic.

Utilisé pour valoriser le portefeuille au même prix que Trade Republic (prix d'offre, « bid »).
Source non officielle : les données publiques du site ls-tc.de. En cas d'échec, le portefeuille
retombe sur le prix Yahoo ; les graphiques, alertes et analyses restent sur Yahoo.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime, time as dtime
from zoneinfo import ZoneInfo

import httpx

log = logging.getLogger(__name__)

BASE = "https://www.ls-tc.de/_rpc/json"
HEADERS = {"User-Agent": "Mozilla/5.0 (StockWatch, usage personnel)", "Accept": "application/json"}
BERLIN = ZoneInfo("Europe/Berlin")
OPEN, CLOSE = dtime(7, 30), dtime(23, 0)  # LS Exchange : 7 h 30 – 23 h (heure de Berlin), lundi-vendredi


class LSError(Exception):
    pass


def is_trading(now: datetime | None = None) -> bool:
    now = (now or datetime.now(BERLIN)).astimezone(BERLIN)
    return now.weekday() < 5 and OPEN <= now.time() < CLOSE


def parse_prev_close(info: dict) -> float | None:
    """Clôture de la veille : ligne de référence « Vortag 213,400 » du graphique."""
    for line in info.get("plotlines") or []:
        label = str(line.get("label") or "")
        if label.lower().startswith("vortag"):
            if isinstance(line.get("value"), (int, float)):
                return float(line["value"])
            m = re.search(r"([\d.]+,\d+|\d+(?:\.\d+)?)", label)
            if m:
                return float(m.group(1).replace(".", "").replace(",", ".")) if "," in m.group(1) else float(m.group(1))
    return None


class LSExchange:
    def __init__(self) -> None:
        self.http = httpx.AsyncClient(timeout=15, headers=HEADERS)

    async def close(self) -> None:
        await self.http.aclose()

    async def find(self, isin: str) -> dict:
        """Instrument LS correspondant à un ISIN : {instrument_id, isin, name}."""
        isin = isin.strip().upper()
        try:
            r = await self.http.get(f"{BASE}/.lstc/instrument/search/main", params={"q": isin, "localeId": 2})
            r.raise_for_status()
            items = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise LSError(f"LS Exchange injoignable ({e.__class__.__name__}).") from e
        for it in items if isinstance(items, list) else []:
            if str(it.get("isin", "")).upper() == isin and it.get("instrumentId"):
                return {"instrument_id": int(it["instrumentId"]), "isin": isin, "name": str(it.get("displayname", "")).strip()}
        raise LSError(f"ISIN {isin} introuvable sur LS Exchange.")

    async def quote(self, instrument_id: int) -> dict:
        """Dernier prix d'offre (bid) du jour et clôture de la veille."""
        try:
            r = await self.http.get(f"{BASE}/instrument/chart/dataForInstrument", params={
                "container": "chart1", "instrumentId": instrument_id, "marketId": 1, "quotetype": "bid",
                "series": "intraday", "type": "", "localeId": 2,
            })
            r.raise_for_status()
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise LSError(f"LS Exchange injoignable ({e.__class__.__name__}).") from e
        points = ((data.get("series") or {}).get("intraday") or {}).get("data") or []
        points = [p for p in points if isinstance(p, list) and len(p) == 2 and p[1] is not None]
        prev = parse_prev_close(data.get("info") or {})
        if not points:
            if prev is None:
                raise LSError(f"Aucun prix LS pour l'instrument {instrument_id}.")
            return {"price": prev, "prev_close": prev, "ts": None}
        ts, price = points[-1]
        return {"price": float(price), "prev_close": prev, "ts": ts / 1000}


class LSPrices:
    """Cache des prix LS des positions, rafraîchi par la boucle de tâches (Jobs)."""

    REFRESH_OPEN_S = 60
    REFRESH_CLOSED_S = 1800

    def __init__(self) -> None:
        self.client = LSExchange()
        self.quotes: dict[str, dict] = {}  # ticker -> {price, prev_close, ts, fetched_at}
        self.errors: dict[str, str] = {}
        self._last_refresh = 0.0

    async def refresh(self, positions: list[dict], force: bool = False) -> None:
        every = self.REFRESH_OPEN_S if is_trading() else self.REFRESH_CLOSED_S
        if not force and time.time() - self._last_refresh < every:
            return
        self._last_refresh = time.time()
        for p in positions:
            if not p.get("ls_id"):
                continue
            try:
                q = await self.client.quote(p["ls_id"])
                self.quotes[p["ticker"]] = {**q, "fetched_at": time.time()}
                self.errors.pop(p["ticker"], None)
            except LSError as e:
                self.errors[p["ticker"]] = str(e)
                log.warning("LS %s : %s", p["ticker"], e)

    def get(self, ticker: str, max_age_s: float = 3 * 3600) -> dict | None:
        q = self.quotes.get(ticker)
        if not q or time.time() - q["fetched_at"] > max_age_s:
            return None
        return q
