"""« Actions à surveiller » : chaque jour, 5 titres hors watchlist au potentiel PAS ENCORE réalisé.

1. Candidats : listes Yahoo (actions US) + grandes valeurs européennes fixes.
2. Exclusion de ce qui a déjà beaucoup monté, puis notation par le code : décote et croissance,
   compression de volatilité, accumulation (volume sans hausse), survente solide, début de tendance,
   vente à découvert massive. Estimations chiffrées : objectif des analystes et fourchettes statistiques.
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

YAHOO_SCREENS = ("undervalued_growth_stocks", "undervalued_large_caps", "growth_technology_stocks",
                 "aggressive_small_caps", "most_shorted_stocks", "most_actives", "day_losers")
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
    "decote": "Décote et croissance",
    "compression": "Compression avant mouvement",
    "accumulation": "Volume sans hausse (accumulation)",
    "rebond": "Survendu mais solide",
    "debut": "Début de tendance",
    "squeeze": "Vendeurs à découvert piégés",
}
# « Déjà beaucoup monté » : exclu, l'objectif est de repérer un potentiel pas encore réalisé.
EXTENDED_3M, EXTENDED_1M = 30.0, 15.0


def benchmark_for(symbol: str) -> str:
    return BENCHMARK_EU if "." in symbol else BENCHMARK_US


# --- Notation (code) ---------------------------------------------------------------------------------
def technicals(closes: list[float], volumes: list[float]) -> dict | None:
    """Indicateurs, signal et cône ; None si historique trop court ou titre déjà parti."""
    if len(closes) < 260 or closes[-1] <= 0:
        return None
    bars = [Bar(time=i, open=c, high=c, low=c, close=c, volume=v) for i, (c, v) in enumerate(zip(closes, volumes, strict=False))]
    ind = quant.indicators(bars)
    sig = quant.signal(closes)
    if not ind.get("enough_data") or sig is None:
        return None
    if (ind["perf_3m"] or 0) > EXTENDED_3M or (ind["perf_1m"] or 0) > EXTENDED_1M:
        return None
    s50, s200 = quant.sma_series(closes, 50), quant.sma_series(closes, 200)
    golden = any(
        s50[i - 1] is not None and s200[i - 1] is not None and s50[i] is not None and s200[i] is not None
        and s50[i - 1] <= s200[i - 1] and s50[i] > s200[i]
        for i in range(len(closes) - 30, len(closes))
    )
    # Accumulation : sur 20 séances, le volume des jours de hausse dépasse-t-il celui des jours de baisse ?
    up_v = sum(v for a, b, v in zip(closes[-21:-1], closes[-20:], volumes[-20:], strict=False) if b > a)
    down_v = sum(v for a, b, v in zip(closes[-21:-1], closes[-20:], volumes[-20:], strict=False) if b < a)
    return {"indicators": ind, "signal": sig, "cone": quant.probability_cone(closes), "golden_cross": golden,
            "updown_volume": (up_v / down_v) if down_v else None}


def score_candidate(t: dict, f: dict | None = None) -> dict | None:
    """Scores par thème (0 à 1) à partir des indicateurs `t` et des fondamentaux `f` (cotation Yahoo)."""
    ind, f = t["indicators"], f or {}
    themes: dict[str, float] = {}
    price = ind["price"]
    upside = (f["target_mean"] / price - 1) * 100 if f.get("target_mean") and price else None
    enough_analysts = (f.get("analyst_count") or 0) >= 5
    growth = max(f.get("revenue_growth") or -100, (f.get("earnings_growth") or -100) / 2)
    vr, vol20, vol1y = ind["volume_ratio"], ind["vol20"], ind["vol1y"]
    r = ind["rsi14"]

    if upside is not None and enough_analysts and upside >= 25 and growth >= 10:
        themes["decote"] = min(1.0, 0.6 * min(1, upside / 60) + 0.4 * min(1, growth / 40))
    if vol20 and vol1y and vol20 / vol1y <= 0.65 and -25 <= ind["from_high_52w"] <= -3 and ind["trend"] != "baissière":
        acc = t.get("updown_volume") or 1
        themes["compression"] = min(1.0, (0.65 - vol20 / vol1y) / 0.4 + 0.2 * min(1, max(0, acc - 1)))
    if vr is not None and vr >= 1.8 and abs(ind["perf_1w"] or 0) < 4:
        themes["accumulation"] = min(1.0, (vr - 1) / 3)
    if r is not None and r < 35 and ((upside or 0) >= 15 or ind["trend"] != "baissière"):
        themes["rebond"] = min(1.0, (35 - r) / 15 + (0.2 if (upside or 0) >= 25 else 0))
    if t.get("golden_cross") and (ind["perf_3m"] or 0) < 20:
        themes["debut"] = 0.7 + min(0.3, max(0, (ind["perf_1m"] or 0)) / 20)
    short = f.get("short_pct_float")
    if short is not None and short >= 15 and (ind["perf_1m"] or 0) > -5:
        themes["squeeze"] = min(1.0, short / 40)
    if not themes:
        return None
    theme, value = max(themes.items(), key=lambda kv: kv[1])
    # Bonus de convergence : plusieurs raisons à la fois rendent la situation plus intéressante.
    value = min(1.0, value + 0.1 * (len(themes) - 1))
    return {"theme": theme, "score": value, "themes": themes, "upside": upside, **t}


def estimates(s: dict, f: dict | None = None) -> dict:
    """Potentiel chiffré : objectif des analystes + fourchettes statistiques à 1 et 3 mois (en %)."""
    out: dict = {}
    f = f or {}
    if s.get("upside") is not None:
        out["analyst_upside"] = s["upside"]
        out["analyst_count"] = f.get("analyst_count")
    cone = s.get("cone")
    if cone:
        p0 = cone["price"]
        for h, key in (("21", "m1"), ("63", "m3")):
            c = cone["horizons"][h]
            out[key] = {"low": (c["p16"] / p0 - 1) * 100, "high": (c["p84"] / p0 - 1) * 100}
    return out


def shortlist(scored: dict[str, dict], n: int = SHORTLIST, extras: dict[str, dict] | None = None) -> list[str]:
    """Les meilleurs scores, en gardant de la variété : 3 titres max par thème, 1 par activité, 2 par secteur."""
    extras = extras or {}
    out: list[str] = []
    per_theme: dict[str, int] = {}
    per_sector: dict[str, int] = {}
    industries: set[str] = set()
    for sym, s in sorted(scored.items(), key=lambda kv: kv[1]["score"], reverse=True):
        industry = (extras.get(sym) or {}).get("industry") or ""
        sector = (extras.get(sym) or {}).get("sector") or ""
        if per_theme.get(s["theme"], 0) >= MAX_PER_THEME:
            continue
        if industry and industry in industries:
            continue
        if sector and per_sector.get(sector, 0) >= 2:
            continue
        out.append(sym)
        per_theme[s["theme"]] = per_theme.get(s["theme"], 0) + 1
        if industry:
            industries.add(industry)
        if sector:
            per_sector[sector] = per_sector.get(sector, 0) + 1
        if len(out) == n:
            break
    return out


def rule_reason(s: dict) -> str:
    i = s["indicators"]
    up = f", objectif des analystes {_p(s['upside'])}" if s.get("upside") is not None else ""
    return {
        "decote": f"Objectif des analystes {_p(s.get('upside'))} au-dessus du cours, avec de la croissance ; {_p(i['perf_3m'])} sur 3 mois.",
        "compression": f"Volatilité au plus bas ({fmt.num(i['vol20'], 0)} % contre {fmt.num(i['vol1y'], 0)} % sur un an) à {_p(i['from_high_52w'])} du plus haut : un mouvement se prépare souvent après ce calme{up}.",
        "accumulation": f"Volume {fmt.num(i['volume_ratio'], 1)}× supérieur à la normale sans que le cours ait encore bougé ({_p(i['perf_1w'])} sur 1 semaine){up}.",
        "rebond": f"RSI à {fmt.num(i['rsi14'], 0)} (survente) alors que la situation de fond reste correcte{up}.",
        "debut": f"La moyenne 50 jours vient de passer au-dessus de la 200 jours, et le titre n'a pris que {_p(i['perf_3m'])} sur 3 mois{up}.",
        "squeeze": f"Beaucoup de vendeurs à découvert : un rebond peut les forcer à racheter et accélérer la hausse{up}.",
    }[s["theme"]]


# --- IA ------------------------------------------------------------------------------------------------
PICK_SYSTEM = (
    "Tu sélectionnes, pour un particulier, 5 actions à SURVEILLER aujourd'hui parmi des candidats présélectionnés "
    "par des calculs : des titres qui n'ont PAS encore beaucoup monté mais présentent un potentiel (décote, "
    "compression avant mouvement, accumulation, survente solide, début de tendance, vendeurs à découvert piégés). "
    "Privilégie le potentiel le plus net et la variété (thèmes, secteurs, régions). Pour chacune, écris une raison "
    "de 30 mots maximum, en français, en citant les chiffres fournis, y compris le risque à la baisse.\n"
    + RULES.replace("Réponds en français, en 4 à 6 puces courtes, 120 mots maximum, sans titre ni introduction.",
                    "Réponds UNIQUEMENT avec un objet JSON de la forme "
                    '{"picks": [{"symbol": "...", "reason": "..."}]} contenant exactement 5 symboles de la liste.')
)


def candidate_line(sym: str, name: str, currency: str, s: dict, extra: dict) -> str:
    i = s["indicators"]
    e = estimates(s, extra)
    m3 = e.get("m3")
    themes = ", ".join(THEMES[k] for k in s["themes"])
    return (f"- {sym} ({name}, {extra.get('sector') or 'secteur n.d.'}) · raisons : {themes} · cours {fmt.price(i['price'], currency)} · "
            f"tendance {i['trend']} · RSI {fmt.num(i['rsi14'], 0)} · 1 mois {_p(i['perf_1m'])} · 3 mois {_p(i['perf_3m'])} · "
            f"à {_p(i['from_high_52w'])} du plus haut annuel · volume {_n(i['volume_ratio'], 1, '×')} la moyenne · "
            f"objectif analystes {_p(s.get('upside')) if s.get('upside') is not None else 'n.d.'} · "
            f"croissance du CA {_p(extra.get('revenue_growth'))} · vente à découvert {_n(extra.get('short_pct_float'), 0, ' %')} du flottant · "
            f"fourchette probable à 3 mois {(_p(m3['low']) + ' / ' + _p(m3['high'])) if m3 else 'n.d.'}")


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
                             auto_adjust=True, threads=True, multi_level_index=True, timeout=30)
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
            except asyncio.CancelledError:
                self.status = {"state": "error", "error": "Sélection interrompue (bloquée trop longtemps).", "finished_at": time.time()}
                raise
            except Exception as e:
                log.exception("actions à surveiller")
                self.status = {"state": "error", "error": str(e), "finished_at": time.time()}
                raise

    async def _run(self, ai: dict, trigger: str) -> list[dict]:
        universe = await asyncio.to_thread(self._universe)
        self.status["step"] = f"historique de {len(universe)} titres"
        data = await asyncio.to_thread(self._download, universe)
        self.status["step"] = "calcul des indicateurs"
        techs = {sym: t for sym, (c, v) in data.items() if (t := technicals(c, v))}
        # Fondamentaux (objectif des analystes, croissance, vente à découvert) pour les titres pas encore partis.
        self.status["step"] = f"fondamentaux de {len(techs)} titres"
        syms = list(techs)
        fetched = await asyncio.gather(*(self.provider.quote(sym) for sym in syms), return_exceptions=True)
        quotes = {sym: q for sym, q in zip(syms, fetched, strict=False) if q is not None and not isinstance(q, Exception)}
        extras = {sym: q.model_dump() for sym, q in quotes.items()}
        self.status["step"] = "notation"
        scored = {sym: r for sym in quotes if (r := score_candidate(techs[sym], extras[sym]))}
        short = shortlist(scored, SHORTLIST, extras)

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
                   source, model, bench, bench_price, outcomes, estimates, themes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', ?, ?)""",
                (day, rank, now, sym, q.name, q.currency, q.price, s["theme"], s["score"], p["reason"],
                 "règles" if p.get("by_rules") else source, model if not p.get("by_rules") else None,
                 bench, bq.price if bq else None, dumps(estimates(s, extras[sym])), dumps(list(s["themes"]))),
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
