import math
import random

import pytest

from app.analysis import screener as sc
from app.market.provider import Bar


def series(n=400, drift=0.001, vol=0.01, seed=1, last_volume_mult=1.0):
    rng = random.Random(seed)
    closes = [100.0]
    for _ in range(n - 1):
        closes.append(closes[-1] * math.exp(drift + rng.gauss(0, vol)))
    vols = [1e6] * n
    vols[-1] *= last_volume_mult
    return closes, vols


def test_already_soared_is_excluded():
    c, v = series(drift=0.006, vol=0.005)  # +45 % en 3 mois : déjà parti
    assert sc.technicals(c, v) is None


def test_short_history_ignored():
    c, v = series(n=100)
    assert sc.technicals(c, v) is None


def test_undervalued_growth_scores_decote_with_estimates():
    c, v = series(drift=0.0, vol=0.01)
    t = sc.technicals(c, v)
    price = t["indicators"]["price"]
    f = {"target_mean": price * 1.5, "analyst_count": 12, "revenue_growth": 25.0}
    s = sc.score_candidate(t, f)
    assert s and "decote" in s["themes"] and s["upside"] == pytest.approx(50)
    e = sc.estimates(s, f)
    assert e["analyst_upside"] == pytest.approx(50) and e["m3"]["low"] < 0 < e["m3"]["high"]
    assert e["m3"]["high"] > e["m1"]["high"]  # la fourchette s'élargit avec l'horizon


def test_volume_without_move_is_accumulation():
    c, v = series(drift=0.0, vol=0.004, last_volume_mult=5)
    s = sc.score_candidate(sc.technicals(c, v), {})
    assert s and "accumulation" in s["themes"]


def test_heavy_short_interest_is_squeeze():
    c, v = series(drift=0.0, vol=0.01)
    s = sc.score_candidate(sc.technicals(c, v), {"short_pct_float": 32.0})
    assert s and "squeeze" in s["themes"]


def test_shortlist_keeps_variety():
    scored = {f"M{i}": {"theme": "decote", "score": 0.9 - i / 100} for i in range(6)}
    scored |= {"O1": {"theme": "rebond", "score": 0.5}, "V1": {"theme": "accumulation", "score": 0.4}}
    out = sc.shortlist(scored, 5)
    assert sum(s.startswith("M") for s in out) == sc.MAX_PER_THEME
    assert "O1" in out and "V1" in out


def test_parse_picks_filters_unknown_and_duplicates():
    text = '{"picks": [{"symbol": "aapl", "reason": "x"}, {"symbol": "AAPL", "reason": "y"}, {"symbol": "ZZZ", "reason": "z"}, {"symbol": "MSFT", "reason": ""}]}'
    assert sc.parse_picks(text, ["AAPL", "MSFT"]) == [{"symbol": "AAPL", "reason": "x"}]
    assert sc.parse_picks('Voici : {"picks": [{"symbol": "MSFT", "reason": "ok"}]} merci', ["MSFT"])[0]["symbol"] == "MSFT"
    assert sc.parse_picks("pas du json", ["MSFT"]) == []


def test_return_after_uses_trading_days_from_pick_day():
    # Barres journalières européennes : minuit Paris = 22 h UTC la veille.
    day0 = 1791237600  # 2026-10-05 22:00 UTC = 2026-10-06 00:00 à Paris
    bars = [Bar(time=day0 + i * 86400, open=1, high=1, low=1, close=100 + i, volume=0) for i in range(5)]
    assert sc._ret_after(bars, "2026-10-06", 100.0, 1) == 0.0  # clôture du jour de sélection
    assert sc._ret_after(bars, "2026-10-06", 100.0, 3) == pytest.approx(2.0)
    assert sc._ret_after(bars, "2026-10-06", 100.0, 9) is None


def test_shortlist_one_per_industry():
    scored = {"NLY": {"theme": "decote", "score": 0.9}, "AGNC": {"theme": "rebond", "score": 0.8},
              "WDC": {"theme": "decote", "score": 0.7}}
    extras = {"NLY": {"industry": "REIT - Mortgage", "sector": "Real Estate"},
              "AGNC": {"industry": "REIT - Mortgage", "sector": "Real Estate"},
              "WDC": {"industry": "Computer Hardware", "sector": "Technology"}}
    assert sc.shortlist(scored, 5, extras) == ["NLY", "WDC"]
