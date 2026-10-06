"""Analyse quantitative calculée par le code (jamais par l'IA) : indicateurs, cône de probabilité, backtest.

Tout part des clôtures journalières (idéalement 5 ans). Les fonctions sont pures et testables.
"""

from __future__ import annotations

import math
import statistics
from datetime import UTC, datetime

from ..market.provider import Bar

TRADING_DAYS = 252
CONE_HORIZONS = (5, 21, 63)  # 1 semaine, 1 mois, 3 mois de bourse
# Quantiles d'une loi normale : 5 %, 16 %, 50 %, 84 %, 95 %
Z = {"p05": -1.6449, "p16": -0.9945, "p50": 0.0, "p84": 0.9945, "p95": 1.6449}
BACKTEST_HORIZON = 21
BACKTEST_STEP = 5


def sma(values: list[float], n: int) -> float | None:
    return sum(values[-n:]) / n if len(values) >= n else None


def sma_series(values: list[float], n: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= n:
            s -= values[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def rsi(closes: list[float], n: int = 14) -> float | None:
    """RSI de Wilder."""
    if len(closes) <= n:
        return None
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    avg_g, avg_l = gains / n, losses / n
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        avg_g = (avg_g * (n - 1) + max(d, 0)) / n
        avg_l = (avg_l * (n - 1) + max(-d, 0)) / n
    if avg_l == 0:
        return 100.0
    return 100 - 100 / (1 + avg_g / avg_l)


def log_returns(closes: list[float]) -> list[float]:
    return [math.log(b / a) for a, b in zip(closes, closes[1:], strict=False) if a > 0 and b > 0]


def volatility(closes: list[float], days: int) -> float | None:
    """Volatilité annualisée (en %) sur les `days` dernières séances."""
    r = log_returns(closes[-(days + 1):])
    if len(r) < max(10, days // 2):
        return None
    return statistics.stdev(r) * math.sqrt(TRADING_DAYS) * 100


def perf(closes: list[float], days: int) -> float | None:
    if len(closes) <= days or closes[-days - 1] <= 0:
        return None
    return (closes[-1] / closes[-days - 1] - 1) * 100


def max_drawdown(closes: list[float]) -> float | None:
    if not closes:
        return None
    peak, mdd = closes[0], 0.0
    for c in closes:
        peak = max(peak, c)
        mdd = min(mdd, c / peak - 1)
    return mdd * 100


def trend_label(price: float, s50: float | None, s200: float | None) -> str:
    if s50 is None or s200 is None:
        return "indéterminée"
    above50, above200, golden = price > s50, price > s200, s50 > s200
    if above50 and above200 and golden:
        return "haussière"
    if not above50 and not above200 and not golden:
        return "baissière"
    return "mitigée"


def indicators(bars: list[Bar], price: float | None = None) -> dict:
    closes = [b.close for b in bars]
    if price is not None and closes:
        closes = closes[:-1] + [price]
    if len(closes) < 30:
        return {"enough_data": False}
    last = closes[-1]
    year = closes[-TRADING_DAYS:]
    vols = [b.volume for b in bars]
    s20, s50, s200 = sma(closes, 20), sma(closes, 50), sma(closes, 200)
    hi52, lo52 = max(year), min(year)
    ytd_start = None
    this_year = datetime.now(UTC).year
    for b in bars:
        if datetime.fromtimestamp(b.time, UTC).year == this_year:
            ytd_start = b.close
            break
    avg_vol20 = sma(vols[:-1], 20) if len(vols) > 21 else None

    def dist(ma: float | None) -> float | None:
        return (last / ma - 1) * 100 if ma else None

    return {
        "enough_data": True,
        "price": last,
        "sma20": s20,
        "sma50": s50,
        "sma200": s200,
        "dist_sma50": dist(s50),
        "dist_sma200": dist(s200),
        "trend": trend_label(last, s50, s200),
        "rsi14": rsi(closes[-300:]),
        "vol20": volatility(closes, 20),
        "vol1y": volatility(closes, TRADING_DAYS),
        "perf_1w": perf(closes, 5),
        "perf_1m": perf(closes, 21),
        "perf_3m": perf(closes, 63),
        "perf_1y": perf(closes, TRADING_DAYS),
        "perf_ytd": (last / ytd_start - 1) * 100 if ytd_start else None,
        "high_52w": hi52,
        "low_52w": lo52,
        "from_high_52w": (last / hi52 - 1) * 100,
        "max_drawdown_1y": max_drawdown(year),
        "volume_ratio": (vols[-1] / avg_vol20) if avg_vol20 else None,
        "low_3m": min(closes[-63:]),
        "high_3m": max(closes[-63:]),
    }


def probability_cone(closes: list[float], price: float | None = None) -> dict | None:
    """Fourchettes de prix à horizon donné, si le titre garde sa volatilité d'un an.

    Hypothèses (affichées dans l'app) : rendements log-normaux, sans tendance, volatilité constante.
    C'est une mesure du risque, pas une prévision de direction.
    """
    r = log_returns(closes[-(TRADING_DAYS + 1):])
    if len(r) < 60:
        return None
    sigma = statistics.stdev(r)
    p0 = price if price is not None else closes[-1]
    horizons = {}
    for h in CONE_HORIZONS:
        s = sigma * math.sqrt(h)
        horizons[str(h)] = {k: p0 * math.exp(z * s) for k, z in Z.items()}
    path = [{"day": d, **{k: p0 * math.exp(z * sigma * math.sqrt(d)) for k, z in Z.items() if k != "p50"}}
            for d in range(1, max(CONE_HORIZONS) + 1)]
    return {"sigma_daily": sigma, "price": p0, "horizons": horizons, "path": path}


# --- Backtest -------------------------------------------------------------------------------------
MODELS = {
    "momentum": "Momentum 3 mois : hausse prévue si le cours a monté sur les 3 derniers mois",
    "trend": "Tendance : hausse prévue si le cours est au-dessus de sa moyenne 200 jours",
    "always_up": "Référence naïve : toujours prévoir la hausse",
}


def _predict(model: str, closes: list[float], s200: list[float | None], t: int) -> bool | None:
    if model == "momentum":
        return closes[t] > closes[t - 63] if t >= 63 else None
    if model == "trend":
        return closes[t] > s200[t] if s200[t] is not None else None
    return True


def backtest(closes: list[float], horizon: int = BACKTEST_HORIZON) -> dict | None:
    """Taux de réussite de chaque modèle sur la direction à `horizon` séances, mesuré sur l'historique.

    Échantillon tous les 5 jours ; chaque prévision n'utilise que les données disponibles à sa date.
    """
    n = len(closes)
    if n < 200 + horizon + 50:
        return None
    s200 = sma_series(closes, 200)
    out: dict[str, dict] = {}
    up_count = total = 0
    for t in range(200, n - horizon, BACKTEST_STEP):
        total += 1
        up_count += closes[t + horizon] > closes[t]
    for model, label in MODELS.items():
        hits = count = 0
        for t in range(200, n - horizon, BACKTEST_STEP):
            p = _predict(model, closes, s200, t)
            if p is None:
                continue
            count += 1
            hits += p == (closes[t + horizon] > closes[t])
        now = _predict(model, closes, s200, n - 1)
        out[model] = {
            "label": label,
            "hit_rate": hits / count * 100 if count else None,
            "samples": count,
            "prediction": None if now is None else ("hausse" if now else "baisse"),
        }
    return {
        "horizon_days": horizon,
        "years": round(n / TRADING_DAYS, 1),
        "up_share": up_count / total * 100 if total else None,
        "models": out,
    }


def analyze(bars: list[Bar], price: float | None = None) -> dict:
    closes = [b.close for b in bars]
    if price is not None and closes:
        closes = closes[:-1] + [price]
    return {
        "indicators": indicators(bars, price),
        "cone": probability_cone(closes, price),
        "backtest": backtest(closes),
        "signal": signal(closes),
        "data_points": len(closes),
    }


# --- Signal Achat / Neutre / Vente ------------------------------------------------------------------
# Règles fixes et publiques, calculées uniquement avec les données disponibles à la date t
# (donc testables sur le passé). Pas d'IA, pas d'actualités : elles ne sont pas testables.
SIGNAL_WEIGHTS = {"trend": 0.4, "momentum": 0.4, "rsi": 0.2}
SIGNAL_THRESHOLD = 0.35
STRONG_THRESHOLD = 0.7
TRADE_COST = 0.001  # 0,1 % par changement de position (frais + écart achat/vente)


def rsi_series(closes: list[float], n: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    avg_g, avg_l = gains / n, losses / n
    out[n] = 100.0 if avg_l == 0 else 100 - 100 / (1 + avg_g / avg_l)
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        avg_g = (avg_g * (n - 1) + max(d, 0)) / n
        avg_l = (avg_l * (n - 1) + max(-d, 0)) / n
        out[i] = 100.0 if avg_l == 0 else 100 - 100 / (1 + avg_g / avg_l)
    return out


def _components(t: int, closes: list[float], s50: list[float | None], s200: list[float | None],
                rsis: list[float | None]) -> dict[str, float] | None:
    if t < 200 or s50[t] is None or s200[t] is None or rsis[t] is None:
        return None
    price = closes[t]
    trend = (0.5 if price > s200[t] else -0.5) + (0.5 if s50[t] > s200[t] else -0.5)
    momentum = math.tanh((closes[t] / closes[t - 63] - 1) / 0.10)  # ±10 % sur 3 mois ≈ ±0,76
    r = rsis[t]
    rsi_c = 1.0 if r <= 30 else -1.0 if r >= 70 else (50 - r) / 20 * 0.5  # survendu = favorable
    return {"trend": trend, "momentum": momentum, "rsi": rsi_c}


def _score(c: dict[str, float]) -> float:
    return sum(SIGNAL_WEIGHTS[k] * v for k, v in c.items())


def _label(score: float) -> str:
    return "achat" if score >= SIGNAL_THRESHOLD else "vente" if score <= -SIGNAL_THRESHOLD else "neutre"


def signal(closes: list[float], horizon: int = BACKTEST_HORIZON) -> dict | None:
    """Signal du jour + bilan de la stratégie « suivre le signal » sur tout l'historique.

    Stratégie testée : investi quand le signal est « achat », en liquidités sinon (pas de vente à découvert).
    Le signal de la veille décide de la position du jour : aucune information du futur n'est utilisée.
    """
    n = len(closes)
    if n < 260:
        return None
    s50, s200, rsis = sma_series(closes, 50), sma_series(closes, 200), rsi_series(closes)
    comps_now = _components(n - 1, closes, s50, s200, rsis)
    if comps_now is None:
        return None
    score_now = _score(comps_now)

    start = 200
    strat = hold = 1.0
    peak_s = peak_h = 1.0
    mdd_s = mdd_h = 0.0
    invested = False
    days_in = trades = 0
    buy_hits = buy_n = sell_hits = sell_n = 0
    for t in range(start, n - 1):
        c = _components(t, closes, s50, s200, rsis)
        if c is None:
            continue
        lab = _label(_score(c))
        want = lab == "achat"
        if want != invested:
            strat *= 1 - TRADE_COST
            trades += 1
            invested = want
        ret = closes[t + 1] / closes[t]
        if invested:
            strat *= ret
            days_in += 1
        hold *= ret
        peak_s, peak_h = max(peak_s, strat), max(peak_h, hold)
        mdd_s, mdd_h = min(mdd_s, strat / peak_s - 1), min(mdd_h, hold / peak_h - 1)
        if t + horizon < n and (t - start) % BACKTEST_STEP == 0:
            fwd_up = closes[t + horizon] > closes[t]
            if lab == "achat":
                buy_n += 1
                buy_hits += fwd_up
            elif lab == "vente":
                sell_n += 1
                sell_hits += not fwd_up
    days = n - 1 - start
    years = days / TRADING_DAYS
    comp_labels = {"trend": "Tendance (cours et moyennes 50/200 j)", "momentum": "Élan sur 3 mois", "rsi": "RSI (survendu = favorable)"}
    return {
        "label": _label(score_now),
        "strength": "fort" if abs(score_now) >= STRONG_THRESHOLD else "modéré",
        "score": score_now,
        "threshold": SIGNAL_THRESHOLD,
        "components": [{"key": k, "label": comp_labels[k], "value": v, "weight": SIGNAL_WEIGHTS[k]} for k, v in comps_now.items()],
        "backtest": {
            "years": round(years, 1),
            "strategy_return": (strat - 1) * 100,
            "buyhold_return": (hold - 1) * 100,
            "strategy_max_drawdown": mdd_s * 100,
            "buyhold_max_drawdown": mdd_h * 100,
            "time_in_market": days_in / days * 100 if days else None,
            "trades": trades,
            "trade_cost_pct": TRADE_COST * 100,
            "horizon_days": horizon,
            "buy_hit_rate": buy_hits / buy_n * 100 if buy_n else None,
            "buy_samples": buy_n,
            "sell_hit_rate": sell_hits / sell_n * 100 if sell_n else None,
            "sell_samples": sell_n,
        },
    }
