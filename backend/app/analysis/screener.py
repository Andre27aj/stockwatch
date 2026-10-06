"""« Actions à surveiller » : chaque jour, 5 titres hors watchlist qui méritent un coup d'œil.

1. Candidats : listes Yahoo (actions US) + grandes valeurs européennes fixes.
2. Notation par le code (élan, survente, volume inhabituel, plus haut annuel, décote des analystes).
3. Choix des 5 et explication par l'IA locale parmi les 10 meilleurs ; repli sur les règles si l'IA est indisponible.
4. Bilan : rendement après 1, 5 et 21 séances comparé à l'indice de référence.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from datetime import UTC, datetime

import yfinance as yf

from .. import fmt
from ..db import Database, dumps
from ..market.provider import Bar, Provider
from . import quant
from .llm import RULES, Ollama, OllamaError, _n, _p

log = logging.getLogger(__name__)

YAHOO_SCREENS = ("most_actives", "day_gainers", "day_losers", "undervalued_large_caps", "growth_technology_stocks")
EUROPE = (
    # CAC 40
    "AI.PA AIR.PA ALO.PA MT.AS CS.PA BNP.PA EN.PA CAP.PA CA.PA ACA.PA BN.PA DSY.PA EDEN.PA ENGI.PA EL.PA ERF.PA "
    "RMS.PA KER.PA OR.PA LR.PA MC.PA ML.PA ORA.PA RI.PA PUB.PA RNO.PA SAF.PA SGO.PA SAN.PA SU.PA GLE.PA STLAP.PA "
    "STMPA.PA TEP.PA HO.PA TTE.PA URW.PA VIE.PA DG.PA VIV.PA "
    # Euro Stoxx 50 (hors France)
    "ASML.AS SAP.DE SIE.DE ALV.DE DTE.DE MBG.DE BMW.DE BAS.DE IFX.DE ADS.DE MUV2.DE DB1.DE RHM.DE ITX.MC SAN.MC "
    "IBE.MC ENEL.MI ISP.MI UCG.MI RACE.MI INGA.AS PRX.AS ADYEN.AS AD.AS NOKIA.HE ABI.BR KBC.BR "
    # PSI (Lisbonne)
    "GALP.LS EDP.LS EDPR.LS JMT.LS BCP.LS NOS.LS SON.LS NVG.LS CTT.LS"
).split()
BENCHMARK_US, BENCHMARK_EU = "^GSPC", "^STOXX50E"
HORIZONS = (1, 5, 21)
PICKS = 5
SHORTLIST = 10
MAX_PER_THEME = 3

THEMES = {
    "momentum": "Élan fort",
    "oversold": "Survendu",
    "volume": "Volume inhabituel",
    "breakout": "Proche du plus haut annuel",
    "upside": "Décote selon les analystes",
}


def benchmark_for(symbol: str) -> str:
    return BENCHMARK_EU if "." in symbol else BENCHMARK_US


# --- Notation (code) ---------------------------------------------------------------------------------
def score_candidate(closes: list[float], volumes: list[float]) -> dict | None:
    """Score d'intérêt par thème (0 à 1) ; None si l'historique est trop court ou le titre trop peu liquide."""
    if len(closes) < 260 or closes[-1] <= 0:
        return None
    bars = [Bar(time=i, open=c, high=c, low=c, close=c, volume=v) for i, (c, v) in enumerate(zip(closes, volumes, strict=False))]
    ind = quant.indicators(bars)
    sig = quant.signal(closes)
    if not ind.get("enough_data") or sig is None:
        return None
    themes: dict[str, float] = {}
    p3 = ind["perf_3m"] or 0
    if sig["label"] == "achat" and p3 > 0:
        themes["momentum"] = min(1.0, 0.5 * sig["score"] + p3 / 60)
    r = ind["rsi14"]
    if r is not None and r < 35:
        # Survente dans une tendance de fond pas totalement cassée : plus intéressant qu'une chute sans fin.
        themes["oversold"] = min(1.0, (35 - r) / 15 * (0.8 if ind["trend"] != "baissière" else 0.5))
    vr = ind["volume_ratio"]
    if vr is not None and vr >= 2:
        themes["volume"] = min(1.0, (vr - 1) / 4)
    if ind["from_high_52w"] > -2 and ind["trend"] == "haussière":
        themes["breakout"] = 0.6 + min(0.4, (ind["perf_1m"] or 0) / 25)
    if not themes:
        return None
    theme, value = max(themes.items(), key=lambda kv: kv[1])
    return {"theme": theme, "score": value, "themes": themes, "indicators": ind, "signal": sig}


def shortlist(scored: dict[str, dict], n: int = SHORTLIST) -> list[str]:
    """Les meilleurs scores, avec au plus 3 titres par thème pour garder de la variété."""
    out, per_theme = [], {}
    for sym, s in sorted(scored.items(), key=lambda kv: kv[1]["score"], reverse=True):
        if per_theme.get(s["theme"], 0) >= MAX_PER_THEME:
            continue
        out.append(sym)
        per_theme[s["theme"]] = per_theme.get(s["theme"], 0) + 1
        if len(out) == n:
            break
    return out


def rule_reason(s: dict) -> str:
    i = s["indicators"]
    return {
        "momentum": f"Tendance {i['trend']}, {_p(i['perf_3m'])} sur 3 mois, signal {s['signal']['label']}.",
        "oversold": f"RSI à {fmt.num(i['rsi14'], 0)} (zone de survente), {_p(i['perf_1m'])} sur 1 mois.",
        "volume": f"Volume {fmt.num(i['volume_ratio'], 1)}× supérieur à la normale, {_p(i['perf_1w'])} sur 1 semaine.",
        "breakout": f"À {_p(i['from_high_52w'])} de son plus haut annuel, tendance {i['trend']}.",
        "upside": "Objectif moyen des analystes nettement au-dessus du cours.",
    }[s["theme"]]


# --- IA ------------------------------------------------------------------------------------------------
PICK_SYSTEM = (
    "Tu sélectionnes, pour un particulier, 5 actions à SURVEILLER aujourd'hui parmi une liste de candidats déjà "
    "présélectionnés par des calculs. Privilégie la variété (thèmes, secteurs, régions) et les situations les plus "
    "nettes. Pour chacune, écris une raison de 25 mots maximum, en français, en citant les chiffres fournis.\n"
    + RULES.replace("Réponds en français, en 4 à 6 puces courtes, 120 mots maximum, sans titre ni introduction.",
                    "Réponds UNIQUEMENT avec un objet JSON de la forme "
                    '{"picks": [{"symbol": "...", "reason": "..."}]} contenant exactement 5 symboles de la liste.')
)


def candidate_line(sym: str, name: str, currency: str, s: dict, extra: dict) -> str:
    i = s["indicators"]
    up = extra.get("upside")
    return (f"- {sym} ({name}, {extra.get('sector') or 'secteur n.d.'}) · thème : {THEMES[s['theme']]} · cours {fmt.price(i['price'], currency)} · "
            f"tendance {i['trend']} · RSI {fmt.num(i['rsi14'], 0)} · 1 mois {_p(i['perf_1m'])} · 3 mois {_p(i['perf_3m'])} · "
            f"à {_p(i['from_high_52w'])} du plus haut annuel · volume {_n(i['volume_ratio'], 1, '×')} la moyenne · "
            f"signal calculé {s['signal']['label']} · objectif analystes {_p(up) if up is not None else 'n.d.'}")


def parse_picks(text: str, allowed: list[str]) -> list[dict]:
    try:
        data = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        try:
            data = json.loads(text[start:end + 1]) if start >= 0 else {}
        except ValueError:
            return []
    out, seen = [], set()
    for p in (data.get("picks") if isinstance(data, dict) else None) or []:
        sym = str(p.get("symbol", "")).strip().upper()
        if sym in allowed and sym not in seen and str(p.get("reason", "")).strip():
            out.append({"symbol": sym, "reason": str(p["reason"]).strip()[:300]})
            seen.add(sym)
    return out[:PICKS]


class Screener:
    def __init__(self, db: Database, provider: Provider) -> None:
        self.db = db
        self.provider = provider
        self.status: dict = {"state": "idle"}
        self._lock = asyncio.Lock()

    # --- candidats -------------------------------------------------------------------------------------
    def _universe(self) -> list[str]:
        syms: list[str] = []
        for name in YAHOO_SCREENS:
            try:
                res = yf.screen(name, count=25)
                syms += [q["symbol"] for q in res.get("quotes", []) if q.get("quoteType") == "EQUITY"]
            except Exception as e:
                log.warning("liste Yahoo %s : %s", name, e)
        syms += EUROPE
        excluded = {r["ticker"] for r in self.db.all("SELECT ticker FROM watchlist_items")}
        excluded |= {r["ticker"] for r in self.db.all("SELECT ticker FROM positions")}
        return [s for s in dict.fromkeys(syms) if s not in excluded and "^" not in s]

    def _download(self, symbols: list[str]) -> dict[str, tuple[list[float], list[float]]]:
        out = {}
        for i in range(0, len(symbols), 60):
            chunk = symbols[i:i + 60]
            df = yf.download(chunk, period="2y", interval="1d", group_by="ticker", progress=False,
                             auto_adjust=True, threads=True, multi_level_index=True)
            for s in chunk:
                try:
                    sub = df[s].dropna(subset=["Close"])
                except KeyError:
                    continue
                closes = [float(c) for c in sub["Close"]]
                vols = [float(v) if not math.isnan(v) else 0.0 for v in sub["Volume"]]
                if closes:
                    out[s] = (closes, vols)
        return out

    # --- sélection du jour ------------------------------------------------------------------------------
    async def run(self, ai: dict, trigger: str = "auto") -> list[dict]:
        async with self._lock:
            self.status = {"state": "running", "step": "candidats", "started_at": time.time()}
            try:
                return await self._run(ai, trigger)
            except Exception as e:
                log.exception("actions à surveiller")
                self.status = {"state": "error", "error": str(e), "finished_at": time.time()}
                raise

    async def _run(self, ai: dict, trigger: str) -> list[dict]:
        universe = await asyncio.to_thread(self._universe)
        self.status["step"] = f"historique de {len(universe)} titres"
        data = await asyncio.to_thread(self._download, universe)
        self.status["step"] = "notation"
        scored = {s: r for s, (c, v) in data.items() if (r := score_candidate(c, v))}
        short = shortlist(scored, SHORTLIST * 2)

        # Fondamentaux et décote des analystes, seulement pour la présélection.
        extras: dict[str, dict] = {}
        quotes = {}
        for sym in short:
            q = await self.provider.quote(sym)
            if q is None:
                continue
            quotes[sym] = q
            up = (q.target_mean / q.price - 1) * 100 if q.target_mean and q.price else None
            extras[sym] = {"sector": q.sector, "upside": up}
            if up is not None and up >= 20 and (q.analyst_count or 0) >= 5:
                scored[sym]["themes"]["upside"] = min(1.0, up / 60)
        short = [s for s in short if s in quotes][:SHORTLIST]

        picks: list[dict] = []
        source, model = "règles", None
        if ai.get("enabled") and short:
            self.status["step"] = "choix par l'IA"
            model = ai.get("model")
            lines = "\n".join(candidate_line(s, quotes[s].name, quotes[s].currency, scored[s], extras.get(s, {})) for s in short)
            try:
                text, _ = await Ollama(ai.get("url") or "http://127.0.0.1:11434").chat(
                    model, PICK_SYSTEM, f"Candidats du {datetime.now().strftime('%d/%m/%Y')} :\n{lines}", json_mode=True)
                picks = parse_picks(text, short)
                source = "ia" if picks else "règles"
            except OllamaError as e:
                log.warning("actions à surveiller, IA : %s", e)
        # Complète avec les règles si l'IA a renvoyé moins de 5 titres valides.
        for s in short:
            if len(picks) >= PICKS:
                break
            if s not in {p["symbol"] for p in picks}:
                picks.append({"symbol": s, "reason": rule_reason(scored[s]), "by_rules": True})

        day = datetime.now().date().isoformat()
        self.db.execute("DELETE FROM watch_picks WHERE day = ?", (day,))
        now = time.time()
        for rank, p in enumerate(picks, 1):
            sym = p["symbol"]
            q, s = quotes[sym], scored[sym]
            bench = benchmark_for(sym)
            bq = await self.provider.quote(bench)
            self.db.execute(
                """INSERT INTO watch_picks (day, rank, created_at, symbol, name, currency, price, theme, score, reason,
                   source, model, bench, bench_price, outcomes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}')""",
                (day, rank, now, sym, q.name, q.currency, q.price, s["theme"], s["score"], p["reason"],
                 "règles" if p.get("by_rules") else source, model if not p.get("by_rules") else None,
                 bench, bq.price if bq else None),
            )
        self.status = {"state": "done", "finished_at": time.time(), "candidates": len(universe), "scored": len(scored),
                       "trigger": trigger}
        return self.today()

    def today(self) -> list[dict]:
        last = self.db.one("SELECT MAX(day) AS d FROM watch_picks")
        if not last or not last["d"]:
            return []
        return self.db.all("SELECT * FROM watch_picks WHERE day = ? ORDER BY rank", (last["d"],))

    # --- bilan -----------------------------------------------------------------------------------------
    async def update_outcomes(self) -> None:
        """Renseigne le rendement à 1, 5 et 21 séances des sélections passées (et celui de l'indice)."""
        rows = self.db.all("SELECT * FROM watch_picks WHERE created_at > ?", (time.time() - 60 * 86400,))
        cache: dict[str, list] = {}
        for r in rows:
            done = r["outcomes"] or {}
            if all(str(h) in done for h in HORIZONS):
                continue
            for sym in (r["symbol"], r["bench"]):
                if sym not in cache:
                    try:
                        cache[sym] = (await self.provider.history(sym, "6M")).bars
                    except Exception:
                        cache[sym] = []
            out = dict(done)
            for h in HORIZONS:
                ret = _ret_after(cache[r["symbol"]], r["day"], r["price"], h)
                bret = _ret_after(cache[r["bench"]], r["day"], r["bench_price"], h)
                if ret is not None:
                    out[str(h)] = {"ret": ret, "bench": bret}
            if out != done:
                self.db.execute("UPDATE watch_picks SET outcomes = ? WHERE id = ?", (dumps(out), r["id"]))

    def scoreboard(self) -> dict:
        rows = self.db.all("SELECT outcomes, source FROM watch_picks WHERE created_at > ?", (time.time() - 90 * 86400,))
        board = {}
        for h in HORIZONS:
            vals = [(o[str(h)]["ret"], o[str(h)]["bench"]) for r in rows if (o := r["outcomes"] or {}).get(str(h))]
            vals = [(a, b) for a, b in vals if a is not None and b is not None]
            if vals:
                board[str(h)] = {
                    "n": len(vals),
                    "avg": sum(a for a, _ in vals) / len(vals),
                    "bench_avg": sum(b for _, b in vals) / len(vals),
                    "beat_share": sum(a > b for a, b in vals) / len(vals) * 100,
                }
        return board


def _bar_day(ts: float) -> str:
    # Les barres journalières sont horodatées à minuit heure de la place (veille au soir en UTC pour
    # l'Europe) : décaler de 12 h donne la bonne date quel que soit le fuseau.
    return datetime.fromtimestamp(ts + 12 * 3600, UTC).date().isoformat()


def _ret_after(bars: list, pick_day: str, base: float | None, h: int) -> float | None:
    """Rendement entre le prix de sélection et la clôture de la h-ième séance à partir du jour de sélection."""
    if not base:
        return None
    after = [b for b in bars if _bar_day(b.time) >= pick_day]
    if len(after) < h:
        return None
    return (after[h - 1].close / base - 1) * 100
