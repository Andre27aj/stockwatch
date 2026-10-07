"""Tests de bout en bout de l'API, avec le marché simulé (aucun appel réseau)."""

import importlib

import pytest
from fastapi.testclient import TestClient

PASSWORD = "mot-de-passe-test"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    mp.setenv("SW_PROVIDER", "demo")
    mp.setenv("SW_PASSWORD", PASSWORD)
    mp.setenv("SW_DATA_DIR", str(tmp_path_factory.mktemp("data")))
    from app import config

    config.get_settings.cache_clear()
    import app.main

    importlib.reload(app.main)
    with TestClient(app.main.app) as c:
        yield c
    config.get_settings.cache_clear()
    mp.undo()


def login(client, password=PASSWORD):
    return client.post("/api/auth/login", json={"password": password})


def auth(client, password=PASSWORD):
    return {"Authorization": f"Bearer {login(client, password).json()['token']}"}


def test_auth_required_and_login(client):
    assert client.get("/api/config").json()["auth_required"] is True
    assert client.get("/api/watchlist").status_code == 401
    assert login(client, "faux").status_code == 401
    r = login(client)
    assert r.status_code == 200
    assert client.get("/api/watchlist", headers=auth(client)).status_code == 200


def test_watchlist_and_unknown_ticker(client):
    h = auth(client)
    assert client.post("/api/watchlist/items", json={"symbol": "AAPL"}, headers=h).status_code == 200
    assert client.post("/api/watchlist/items", json={"symbol": "ZZZZ"}, headers=h).status_code == 404
    items = client.get("/api/watchlist", headers=h).json()["items"]
    assert [i["symbol"] for i in items] == ["AAPL"]


def test_alert_crud(client):
    h = auth(client)
    body = {"ticker": "AAPL", "type": "price", "params": {"direction": "above", "price": 999}, "channels": ["push"]}
    a = client.post("/api/alerts", json=body, headers=h).json()
    assert a["rule"].startswith("≥ 999")
    bad = {**body, "params": {"direction": "sideways", "price": 1}}
    assert client.post("/api/alerts", json=bad, headers=h).status_code == 422
    assert client.patch(f"/api/alerts/{a['id']}", json={"enabled": False}, headers=h).json()["enabled"] is False
    assert client.delete(f"/api/alerts/{a['id']}", headers=h).status_code == 200
    assert client.get("/api/alerts", headers=h).json() == []


def test_portfolio_in_euros(client):
    h = auth(client)
    r = client.put("/api/portfolio/AAPL", json={"quantity": 10, "cost_price": 100}, headers=h)
    assert r.status_code == 200
    pf = client.get("/api/portfolio", headers=h).json()
    pos = pf["positions"][0]
    assert pos["ticker"] == "AAPL" and pos["currency"] == "USD"
    assert pos["value"] == pytest.approx(pos["price"] * 10)
    # Conversion USD → EUR via la paire EURUSD=X suivie automatiquement.
    assert pf["total"]["value"] == pytest.approx(pos["value_eur"]) and pf["total"]["value"] < pos["value"]
    assert client.delete("/api/portfolio/AAPL", headers=h).json()["positions"] == []


def test_backup_and_recap(client):
    h = auth(client)
    name = client.post("/api/system/backup", headers=h).json()["name"]
    assert client.get(f"/api/system/backup/{name}", headers=h).status_code == 200
    assert client.get("/api/system/backup/..%2Fstockwatch.db", headers=h).status_code == 404
    assert any(b["name"] == name for b in client.get("/api/system", headers=h).json()["backups"])
    recap = client.post("/api/recap/test", headers=h).json()
    assert recap["title"].startswith("Clôture : watchlist") and "AAPL" in recap["body"]


def test_analysis_quant(client):
    d = client.get("/api/analysis?symbol=AAPL", headers=auth(client)).json()
    assert d["quant"]["indicators"]["enough_data"] is True
    assert d["quant"]["signal"]["label"] in ("achat", "neutre", "vente")


def test_change_password_revokes_sessions_then_rate_limit(client):
    h = auth(client)
    assert client.post("/api/auth/password", json={"current": PASSWORD, "new": "court"}, headers=h).status_code == 422
    r = client.post("/api/auth/password", json={"current": PASSWORD, "new": "nouveau-mot-de-passe"}, headers=h)
    assert r.status_code == 200
    assert client.get("/api/watchlist", headers=h).status_code == 401  # ancienne session révoquée
    assert client.get("/api/watchlist", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200
    assert login(client).status_code == 401  # l'ancien mot de passe (.env) ne marche plus
    assert login(client, "nouveau-mot-de-passe").status_code == 200
    for _ in range(5):
        login(client, "mauvais")
    assert login(client, "nouveau-mot-de-passe").status_code == 429  # bloqué après 5 échecs


def test_picks_rerun_starts_in_background(client, monkeypatch):
    core = client.app.state.core
    calls = []

    async def fake_run(ai, trigger="auto"):
        calls.append(trigger)
        return []

    monkeypatch.setattr(core.screener, "run", fake_run)
    h = {"Authorization": f"Bearer {core.auth.issue_token()}"}  # le test précédent a bloqué les connexions
    r = client.post("/api/picks/run", headers=h)
    assert r.status_code == 200 and r.json()["started"] is True
    assert client.get("/api/picks", headers=h).status_code == 200
