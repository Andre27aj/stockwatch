from app.alerts import messages
from app.alerts.engine import Snapshot, evaluate
from app.fmt import price, signed_pct

DAY = "2026-10-06"


def snap(p: float, prev: float = 100.0, open_: bool = True, day: str = DAY) -> Snapshot:
    return Snapshot(price=p, prev_close=prev, ts=0, market_open=open_, local_date=day)


def alert(type_: str, params: dict, **kw) -> dict:
    base = {"id": 1, "ticker": "TEST", "type": type_, "params": params, "frequency": "cooldown", "cooldown_min": 0,
            "active_hours": "always", "state": {}, "last_triggered_at": None, "note": ""}
    base.update(kw)
    return base


def run(a: dict, prices: list[float], now: float = 1000.0, **snap_kw) -> list[float]:
    """Fait défiler des prix et renvoie ceux qui ont déclenché l'alerte."""
    fired = []
    for p in prices:
        fire, a["state"] = evaluate(a, snap(p, **snap_kw), now)
        if fire:
            fired.append(p)
            a["last_triggered_at"] = now
    return fired


def test_price_above_fires_once_per_crossing():
    a = alert("price", {"direction": "above", "price": 100})
    # Oscillation autour du seuil : un seul déclenchement tant qu'on ne repasse pas nettement dessous.
    assert run(a, [99, 100.5, 99.95, 100.2, 101]) == [100.5]
    # Repasse sous le seuil moins l'hystérésis (0,1 %) puis remonte : nouveau déclenchement.
    assert run(a, [99.8, 100.1]) == [100.1]


def test_price_below():
    a = alert("price", {"direction": "below", "price": 50})
    assert run(a, [52, 49.9, 49, 51, 49.5]) == [49.9, 49.5]


def test_day_change_down():
    a = alert("day_change", {"direction": "down", "pct": 3})
    assert run(a, [98, 97.1, 96.9, 96.5, 97.5, 96.8]) == [96.9, 96.8]


def test_day_change_without_prev_close_is_ignored():
    a = alert("day_change", {"direction": "up", "pct": 1})
    fire, _ = evaluate(a, Snapshot(price=10, prev_close=None, ts=0, market_open=True, local_date=DAY), 0)
    assert fire is None


def test_steps_each_new_level_once_per_day():
    a = alert("steps", {"step": 2})
    # +2 %, +2,5 % (même palier), +4,1 % (palier 2), retour à +1 %, +3 % (palier 1 déjà vu), −2 % (palier baissier)
    assert run(a, [101, 102, 102.5, 104.1, 101, 103, 98]) == [102, 104.1, 98]
    # Le lendemain, les paliers repartent de zéro.
    assert run(a, [102.1], day="2026-10-07") == [102.1]


def test_cooldown_blocks_then_releases():
    a = alert("price", {"direction": "above", "price": 100}, cooldown_min=10)
    assert run(a, [101], now=0) == [101]
    assert run(a, [99, 101], now=60) == []  # réarmée mais encore en cooldown
    assert run(a, [101.5], now=700) == [101.5]  # toujours armée, cooldown écoulé


def test_daily_frequency():
    a = alert("price", {"direction": "above", "price": 100}, frequency="daily")
    assert run(a, [101, 99, 101]) == [101]
    assert run(a, [99, 101], day="2026-10-07") == [101]


def test_market_hours_only():
    a = alert("price", {"direction": "above", "price": 100}, active_hours="market")
    assert run(a, [101], open_=False) == []
    # Toujours armée : part à l'ouverture si la condition tient encore.
    assert run(a, [101], open_=True) == [101]


def test_messages_fr_format():
    a = alert("price", {"direction": "above", "price": 260}, note="acheter si ça casse 200")
    fire, _ = evaluate(a, snap(261.5, prev=255), 0)
    title, body = messages.build(a, fire, "Apple Inc.", "USD")
    assert title == "TEST ≥ 260,00 $"
    assert "261,50 $" in body and "+2,55 %" in body and "Note : acheter" in body
    assert price(7412.85, "EUR") == "7 412,85 €"
    assert signed_pct(-3.12) == "−3,12 %"
    assert messages.describe(alert("day_change", {"direction": "down", "pct": 3}), "USD") == "−3 % dans la journée"


def test_news_keywords():
    from app.market.yahoo import news_keywords as k

    assert k("NVDA", "NVIDIA Corporation") == ["NVDA", "NVIDIA"]
    assert k("MC.PA", "LVMH Moët Hennessy - Louis Vuitton, Société Européenne") == ["LVMH"]
    assert k("AMD", "Advanced Micro Devices, Inc.") == ["AMD"]
    assert k("GALP.LS", "Galp Energia, SGPS, S.A.") == ["GALP"]
