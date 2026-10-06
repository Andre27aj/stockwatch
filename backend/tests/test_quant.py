import math
import random
from datetime import datetime
from zoneinfo import ZoneInfo

from app.analysis import quant
from app.analysis.service import AnalysisService
from app.db import Database
from app.market.provider import Bar
from app.user_settings import update_settings


def bars_from(closes):
    t0 = 1_600_000_000
    return [Bar(time=t0 + i * 86400, open=c, high=c, low=c, close=c, volume=1000 + i) for i, c in enumerate(closes)]


def test_sma_and_rsi_extremes():
    up = [float(i) for i in range(1, 60)]
    assert quant.sma(up, 10) == sum(up[-10:]) / 10
    assert quant.rsi(up) == 100.0  # que des hausses
    down = list(reversed(up))
    assert quant.rsi(down) < 1


def test_indicators_trend_and_perf():
    closes = [100 * 1.001 ** i for i in range(300)]
    ind = quant.indicators(bars_from(closes))
    assert ind["trend"] == "haussière"
    assert math.isclose(ind["perf_1m"], (1.001 ** 21 - 1) * 100, rel_tol=1e-9)
    assert ind["from_high_52w"] == 0
    assert quant.indicators(bars_from(closes[:10])) == {"enough_data": False}


def test_cone_is_symmetric_in_log_and_widens():
    rng = random.Random(1)
    closes = [100.0]
    for _ in range(400):
        closes.append(closes[-1] * math.exp(rng.gauss(0, 0.01)))
    cone = quant.probability_cone(closes)
    h5, h63 = cone["horizons"]["5"], cone["horizons"]["63"]
    p = cone["price"]
    assert h5["p05"] < h5["p16"] < h5["p50"] == p < h5["p84"] < h5["p95"]
    assert math.isclose(math.log(h5["p95"] / p), -math.log(h5["p05"] / p), rel_tol=1e-9)
    assert h63["p95"] > h5["p95"] and h63["p05"] < h5["p05"]


def test_backtest_on_steady_uptrend():
    closes = [100 * 1.002 ** i for i in range(800)]
    bt = quant.backtest(closes)
    # En hausse permanente, tous les modèles « hausse » ont 100 % et prévoient la hausse.
    for m in bt["models"].values():
        assert m["hit_rate"] == 100 and m["prediction"] == "hausse"
    assert bt["up_share"] == 100
    assert quant.backtest(closes[:100]) is None


def test_backtest_does_not_peek_into_future():
    # Série en dents de scie : le momentum 3 mois se trompe systématiquement.
    closes = []
    for k in range(12):
        seg = [100 + (j if k % 2 == 0 else 84 - j) for j in range(84)]
        closes += seg
    bt = quant.backtest(closes)
    assert bt["models"]["momentum"]["hit_rate"] < 60


def test_nightly_runs_once_per_weekday(tmp_path):
    db = Database(tmp_path / "t.db")
    db.execute("INSERT INTO watchlist_items (watchlist_id, ticker, position) VALUES (1, 'AAPL', 0)")
    svc = AnalysisService(db, market=None)  # type: ignore[arg-type]
    tz = ZoneInfo("Europe/Paris")
    tue_evening = datetime(2026, 10, 6, 22, 45, tzinfo=tz)
    assert svc._nightly_tick(tue_evening) is False  # IA désactivée par défaut
    update_settings(db, {"ai": {"enabled": True}})
    assert svc._nightly_tick(datetime(2026, 10, 6, 21, 0, tzinfo=tz)) is False  # trop tôt
    assert svc._nightly_tick(tue_evening) is True
    assert svc.status["AAPL"]["state"] == "queued"
    assert svc._nightly_tick(tue_evening) is False  # déjà fait aujourd'hui
    assert svc._nightly_tick(datetime(2026, 10, 10, 23, 0, tzinfo=tz)) is False  # samedi


def test_signal_on_uptrend_is_buy_and_backtest_consistent():
    closes = [100 * 1.002 ** i for i in range(800)]
    sig = quant.signal(closes)
    assert sig["label"] == "achat"
    bt = sig["backtest"]
    # Toujours investi après la période de chauffe : un seul achat, frais compris.
    assert bt["trades"] == 1
    assert bt["strategy_return"] < bt["buyhold_return"]
    assert bt["buy_hit_rate"] == 100


def test_signal_on_downtrend_is_sell_and_stays_in_cash():
    closes = [100 * 0.998 ** i for i in range(800)]
    sig = quant.signal(closes)
    assert sig["label"] == "vente"
    bt = sig["backtest"]
    assert bt["strategy_return"] == 0 and bt["time_in_market"] == 0
    assert bt["buyhold_return"] < -50
    assert bt["sell_hit_rate"] == 100


def test_signal_uses_only_past_data():
    rng = random.Random(7)
    closes = [100.0]
    for _ in range(700):
        closes.append(closes[-1] * math.exp(rng.gauss(0.0003, 0.015)))

    def comps(series, t):
        return quant._components(t, series, quant.sma_series(series, 50), quant.sma_series(series, 200), quant.rsi_series(series))

    # À chaque date, le signal calculé avec tout l'historique = celui calculé en coupant au jour même.
    for t in (250, 400, 650):
        assert comps(closes, t) == comps(closes[: t + 1], t)


def test_ls_prev_close_and_hours():
    from app.market.lsx import is_trading, parse_prev_close

    assert parse_prev_close({"plotlines": [{"label": "Vortag 213,400"}]}) == 213.4
    assert parse_prev_close({"plotlines": [{"label": "Vortag 1.234,50"}]}) == 1234.5
    assert parse_prev_close({"plotlines": [{"label": "Vortag", "value": 99.5}]}) == 99.5
    assert parse_prev_close({}) is None
    berlin = ZoneInfo("Europe/Berlin")
    assert is_trading(datetime(2026, 10, 6, 22, 30, tzinfo=berlin))
    assert not is_trading(datetime(2026, 10, 6, 23, 5, tzinfo=berlin))
    assert not is_trading(datetime(2026, 10, 10, 12, 0, tzinfo=berlin))  # samedi
