from __future__ import annotations

import asyncio
import re
import time
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator, model_validator

from ..alerts import messages
from ..alerts.service import event_out
from .. import portfolio
from ..core import Core
from ..market.lsx import LSError
from ..db import USER_ID, dumps
from ..market.hours import EXCHANGES, market_status
from ..market.provider import PERIODS
from ..market.service import INDICES
from ..notify.channels import CHANNELS, ChannelError, Message
from ..user_settings import get_settings, update_settings

router = APIRouter(prefix="/api")


def core(request: Request) -> Core:
    return request.app.state.core


def require_auth(request: Request) -> None:
    c = core(request)
    if not c.auth_required:
        return
    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else None
    if not c.check_token(token):
        raise HTTPException(401, "Connexion requise.")


authed = APIRouter(dependencies=[Depends(require_auth)])


# --- Authentification / configuration -------------------------------------------------
class LoginIn(BaseModel):
    password: str


@router.get("/config")
def config(c: Core = Depends(core)) -> dict:
    return {"auth_required": c.auth_required, "vapid_public_key": c.notifier.vapid_public_key,
            "provider": c.market.provider.name, "channels": list(CHANNELS)}


def client_id(request: Request) -> str:
    # Derrière Tailscale, l'adresse réelle arrive dans X-Forwarded-For (uvicorn --proxy-headers).
    return request.client.host if request.client else "?"


@router.post("/auth/login")
async def login(body: LoginIn, request: Request, c: Core = Depends(core)) -> dict:
    who = client_id(request)
    wait = c.auth.blocked_for(who)
    if wait:
        raise HTTPException(429, f"Trop d'essais. Réessaie dans {wait // 60 + 1} min.")
    if not c.auth.check_password(body.password):
        c.auth.record_failure(who)
        await asyncio.sleep(1)  # freine les essais en rafale
        raise HTTPException(401, "Mot de passe incorrect.")
    c.auth.clear_failures(who)
    return {"token": c.auth.issue_token()}


class PasswordIn(BaseModel):
    current: str
    new: str


@authed.post("/auth/password")
async def change_password(body: PasswordIn, request: Request, c: Core = Depends(core)) -> dict:
    if not c.auth.check_password(body.current):
        c.auth.record_failure(client_id(request))
        raise HTTPException(400, "Mot de passe actuel incorrect.")
    try:
        c.auth.set_password(body.new)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    # Toutes les sessions sont révoquées : on renvoie un nouveau jeton pour l'appareil courant.
    return {"token": c.auth.issue_token()}


@authed.post("/auth/revoke-all")
def revoke_all(c: Core = Depends(core)) -> dict:
    c.auth.revoke_all()
    return {"token": c.auth.issue_token()}


@authed.get("/auth/me")
def me(c: Core = Depends(core)) -> dict:
    return {"ok": True, "user_id": USER_ID, "password_source": c.auth.source}


# --- Marché ----------------------------------------------------------------------------
@authed.get("/search")
async def search(q: str = Query(min_length=1, max_length=50), c: Core = Depends(core)) -> list[dict]:
    try:
        results = await c.market.provider.search(q)
    except Exception as e:
        raise HTTPException(502, f"Recherche indisponible : {e}") from e
    return [r.model_dump() for r in results]


async def _snapshot_or_404(c: Core, symbol: str) -> dict:
    q = await c.market.get_quote(symbol)
    if q is None:
        raise HTTPException(404, f"Ticker introuvable : {symbol}")
    return c.market.snapshot(q)


@authed.get("/quote")
async def quote(symbol: str, c: Core = Depends(core)) -> dict:
    return await _snapshot_or_404(c, symbol.upper())


@authed.get("/quotes")
async def quotes(symbols: str, c: Core = Depends(core)) -> list[dict]:
    syms = [s.strip().upper() for s in symbols.split(",") if s.strip()][:100]
    qs = await asyncio.gather(*(c.market.get_quote(s) for s in syms))
    return [c.market.snapshot(q) for q in qs if q is not None]


@authed.get("/indices")
async def indices(c: Core = Depends(core)) -> list[dict]:
    return await quotes(",".join(INDICES), c)


@authed.get("/history")
async def history(symbol: str, period: str = "1D", c: Core = Depends(core)) -> dict:
    period = period.upper()
    if period not in PERIODS:
        raise HTTPException(400, f"Période inconnue : {period}")
    try:
        h = await c.market.provider.history(symbol.upper(), period)
    except Exception as e:
        raise HTTPException(502, f"Historique indisponible : {e}") from e
    return h.model_dump()


@authed.get("/sparklines")
async def sparklines(symbols: str, c: Core = Depends(core)) -> dict:
    syms = [s.strip().upper() for s in symbols.split(",") if s.strip()][:100]
    data = await c.market.provider.intraday(syms)
    return {s: [[t, v] for t, v in pts] for s, pts in data.items()}


@authed.get("/news")
async def news(symbol: str, c: Core = Depends(core)) -> list[dict]:
    sym = symbol.upper()
    q = await c.market.get_quote(sym)
    return [n.model_dump() for n in await c.market.provider.news(sym, q.name if q else "")]


@authed.get("/markets")
def markets() -> list[dict]:
    out = []
    for code in ("US", "PA", "LS"):
        ex = EXCHANGES[code]
        out.append({"code": code, "name": ex.name, "tz": ex.tz, "open": ex.open.strftime("%H:%M"),
                    "close": ex.close.strftime("%H:%M"), **market_status(ex)})
    return out


# --- Watchlist ---------------------------------------------------------------------------
def _watchlist_id(c: Core) -> int:
    return c.db.one("SELECT id FROM watchlists WHERE user_id = ? ORDER BY position LIMIT 1", (USER_ID,))["id"]


@authed.get("/watchlist")
def watchlist(c: Core = Depends(core)) -> dict:
    wid = _watchlist_id(c)
    w = c.db.one("SELECT id, name FROM watchlists WHERE id = ?", (wid,))
    items = c.db.all("SELECT ticker FROM watchlist_items WHERE watchlist_id = ? ORDER BY position", (wid,))
    snaps = []
    for it in items:
        q = c.market.quotes.get(it["ticker"])
        snaps.append({"symbol": it["ticker"], "quote": c.market.snapshot(q) if q else None})
    return {"id": w["id"], "name": w["name"], "items": snaps}


class AddItem(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)


@authed.post("/watchlist/items")
async def add_item(body: AddItem, c: Core = Depends(core)) -> dict:
    sym = body.symbol.strip().upper()
    snap = await _snapshot_or_404(c, sym)
    wid = _watchlist_id(c)
    pos = c.db.one("SELECT COALESCE(MAX(position), -1) + 1 AS p FROM watchlist_items WHERE watchlist_id = ?", (wid,))["p"]
    c.db.execute("INSERT OR IGNORE INTO watchlist_items (watchlist_id, ticker, position) VALUES (?, ?, ?)", (wid, sym, pos))
    await c.sync_symbols()
    return {"symbol": sym, "quote": snap}


@authed.delete("/watchlist/items/{symbol}")
async def remove_item(symbol: str, c: Core = Depends(core)) -> dict:
    c.db.execute("DELETE FROM watchlist_items WHERE watchlist_id = ? AND ticker = ?", (_watchlist_id(c), symbol.upper()))
    await c.sync_symbols()
    return {"ok": True}


class Reorder(BaseModel):
    symbols: list[str]


@authed.put("/watchlist/order")
def reorder(body: Reorder, c: Core = Depends(core)) -> dict:
    wid = _watchlist_id(c)
    for i, s in enumerate(body.symbols):
        c.db.execute("UPDATE watchlist_items SET position = ? WHERE watchlist_id = ? AND ticker = ?", (i, wid, s.upper()))
    return {"ok": True}


# --- Alertes -----------------------------------------------------------------------------
class AlertIn(BaseModel):
    ticker: str = Field(min_length=1, max_length=20)
    type: Literal["price", "day_change", "steps"]
    params: dict[str, Any]
    channels: list[Literal["push", "ntfy", "discord"]] = ["push"]
    frequency: Literal["once", "cooldown", "daily"] = "once"
    cooldown_min: int = Field(30, ge=1, le=7 * 24 * 60)
    active_hours: Literal["market", "always"] = "market"
    note: str = Field("", max_length=500)
    enabled: bool = True

    @field_validator("ticker")
    @classmethod
    def upper(cls, v: str) -> str:
        return v.strip().upper()

    @model_validator(mode="after")
    def check_params(self) -> AlertIn:
        self.params = validate_params(self.type, self.params)
        return self


def validate_params(t: str, p: dict) -> dict:
    def positive(key: str) -> float:
        try:
            v = float(p[key])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"Paramètre « {key} » manquant ou invalide.") from None
        if v <= 0:
            raise ValueError(f"« {key} » doit être positif.")
        return v

    if t == "price":
        if p.get("direction") not in ("above", "below"):
            raise ValueError("Sens attendu : above ou below.")
        return {"direction": p["direction"], "price": positive("price")}
    if t == "day_change":
        if p.get("direction") not in ("up", "down"):
            raise ValueError("Sens attendu : up ou down.")
        return {"direction": p["direction"], "pct": positive("pct")}
    if t == "steps":
        return {"step": positive("step")}
    raise ValueError(f"Type inconnu : {t}")


def alert_out(c: Core, a: dict) -> dict:
    q = c.market.quotes.get(a["ticker"])
    return {
        "id": a["id"], "ticker": a["ticker"], "type": a["type"], "params": a["params"], "channels": a["channels"],
        "frequency": a["frequency"], "cooldown_min": a["cooldown_min"], "active_hours": a["active_hours"],
        "note": a["note"], "enabled": bool(a["enabled"]), "last_triggered_at": a["last_triggered_at"],
        "created_at": a["created_at"], "rule": messages.describe(a, q.currency if q else ""),
        "name": q.name if q else a["ticker"],
    }


def _get_alert(c: Core, alert_id: int) -> dict:
    a = c.db.one("SELECT * FROM alerts WHERE id = ? AND user_id = ?", (alert_id, USER_ID))
    if not a:
        raise HTTPException(404, "Alerte introuvable.")
    return a


@authed.get("/alerts")
def list_alerts(ticker: str | None = None, c: Core = Depends(core)) -> list[dict]:
    sql, params = "SELECT * FROM alerts WHERE user_id = ?", [USER_ID]
    if ticker:
        sql += " AND ticker = ?"
        params.append(ticker.upper())
    rows = c.db.all(sql + " ORDER BY enabled DESC, created_at DESC", tuple(params))
    return [alert_out(c, a) for a in rows]


@authed.post("/alerts")
async def create_alert(body: AlertIn, c: Core = Depends(core)) -> dict:
    await _snapshot_or_404(c, body.ticker)
    cur = c.db.execute(
        """INSERT INTO alerts (user_id, ticker, type, params, channels, frequency, cooldown_min, active_hours, note,
                               enabled, state, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', ?)""",
        (USER_ID, body.ticker, body.type, dumps(body.params), dumps(body.channels), body.frequency, body.cooldown_min,
         body.active_hours, body.note, int(body.enabled), time.time()),
    )
    await c.sync_symbols()
    return alert_out(c, _get_alert(c, cur.lastrowid))


class AlertPatch(BaseModel):
    type: Literal["price", "day_change", "steps"] | None = None
    params: dict[str, Any] | None = None
    channels: list[Literal["push", "ntfy", "discord"]] | None = None
    frequency: Literal["once", "cooldown", "daily"] | None = None
    cooldown_min: int | None = Field(None, ge=1, le=7 * 24 * 60)
    active_hours: Literal["market", "always"] | None = None
    note: str | None = Field(None, max_length=500)
    enabled: bool | None = None


@authed.patch("/alerts/{alert_id}")
async def patch_alert(alert_id: int, body: AlertPatch, c: Core = Depends(core)) -> dict:
    a = _get_alert(c, alert_id)
    patch = body.model_dump(exclude_none=True)
    reset_state = False
    if "params" in patch or "type" in patch:
        t = patch.get("type", a["type"])
        try:
            patch["params"] = validate_params(t, patch.get("params", a["params"]))
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        reset_state = True
    if patch.get("enabled") and not a["enabled"]:
        reset_state = True  # réactivation : on repart d'un état armé
    sets, vals = [], []
    for k, v in patch.items():
        sets.append(f"{k} = ?")
        vals.append(dumps(v) if k in ("params", "channels") else (int(v) if isinstance(v, bool) else v))
    if reset_state:
        sets.append("state = '{}'")
    if sets:
        c.db.execute(f"UPDATE alerts SET {', '.join(sets)} WHERE id = ?", (*vals, alert_id))
    await c.sync_symbols()
    return alert_out(c, _get_alert(c, alert_id))


@authed.post("/alerts/{alert_id}/duplicate")
async def duplicate_alert(alert_id: int, c: Core = Depends(core)) -> dict:
    a = _get_alert(c, alert_id)
    cur = c.db.execute(
        """INSERT INTO alerts (user_id, ticker, type, params, channels, frequency, cooldown_min, active_hours, note,
                               enabled, state, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '{}', ?)""",
        (USER_ID, a["ticker"], a["type"], dumps(a["params"]), dumps(a["channels"]), a["frequency"], a["cooldown_min"],
         a["active_hours"], a["note"], time.time()),
    )
    return alert_out(c, _get_alert(c, cur.lastrowid))


@authed.delete("/alerts/{alert_id}")
async def delete_alert(alert_id: int, c: Core = Depends(core)) -> dict:
    _get_alert(c, alert_id)
    c.db.execute("DELETE FROM alerts WHERE id = ?", (alert_id,))
    await c.sync_symbols()
    return {"ok": True}


# --- Historique des notifications ------------------------------------------------------
@authed.get("/events")
def events(ticker: str | None = None, type: str | None = None, since: float | None = None,
           until: float | None = None, limit: int = Query(100, le=500), offset: int = 0,
           c: Core = Depends(core)) -> dict:
    where, params = ["1 = 1"], []
    if ticker:
        where.append("ticker = ?")
        params.append(ticker.upper())
    if type:
        where.append("type = ?")
        params.append(type)
    if since:
        where.append("triggered_at >= ?")
        params.append(since)
    if until:
        where.append("triggered_at < ?")
        params.append(until)
    rows = c.db.all(f"SELECT * FROM alert_events WHERE {' AND '.join(where)} ORDER BY triggered_at DESC LIMIT ? OFFSET ?",
                    (*params, limit, offset))
    unread = c.db.one("SELECT COUNT(*) AS n FROM alert_events WHERE read = 0")["n"]
    return {"events": [event_out(r) for r in rows], "unread": unread}


@authed.get("/events/{event_id}")
def event(event_id: int, c: Core = Depends(core)) -> dict:
    row = c.db.one("SELECT * FROM alert_events WHERE id = ?", (event_id,))
    if not row:
        raise HTTPException(404, "Notification introuvable.")
    return event_out(row)


class ReadIn(BaseModel):
    ids: list[int] | None = None


@authed.post("/events/read")
def mark_read(body: ReadIn, c: Core = Depends(core)) -> dict:
    if body.ids:
        c.db.execute(f"UPDATE alert_events SET read = 1 WHERE id IN ({','.join('?' * len(body.ids))})", tuple(body.ids))
    else:
        c.db.execute("UPDATE alert_events SET read = 1 WHERE read = 0")
    return {"unread": c.db.one("SELECT COUNT(*) AS n FROM alert_events WHERE read = 0")["n"]}


# --- Réglages & notifications --------------------------------------------------------------
@authed.get("/settings")
def read_settings(c: Core = Depends(core)) -> dict:
    return get_settings(c.db)


@authed.put("/settings")
def write_settings(patch: dict = Body(...), c: Core = Depends(core)) -> dict:
    return update_settings(c.db, patch)


class TestIn(BaseModel):
    channel: Literal["push", "ntfy", "discord"]


@authed.post("/notify/test")
async def test_notification(body: TestIn, c: Core = Depends(core)) -> dict:
    msg = Message(title="StockWatch : notification de test",
                  body="Si tu lis ceci, le canal fonctionne.", url=c.settings.public_url, tag="test")
    try:
        await c.notifier.send(body.channel, msg, get_settings(c.db))
    except ChannelError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        raise HTTPException(502, f"Échec de l'envoi : {e}") from e
    return {"ok": True}


class PushSub(BaseModel):
    endpoint: str
    keys: dict[str, str] = {}


@authed.post("/push/subscribe")
def push_subscribe(sub: PushSub, c: Core = Depends(core)) -> dict:
    if not sub.keys.get("p256dh") or not sub.keys.get("auth"):
        raise HTTPException(422, "Abonnement push incomplet.")
    c.db.execute(
        "INSERT INTO push_subscriptions (endpoint, user_id, keys) VALUES (?, ?, ?) "
        "ON CONFLICT(endpoint) DO UPDATE SET keys = excluded.keys",
        (sub.endpoint, USER_ID, dumps(sub.keys)),
    )
    return {"ok": True}


@authed.post("/push/unsubscribe")
def push_unsubscribe(sub: PushSub, c: Core = Depends(core)) -> dict:
    c.db.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (sub.endpoint,))
    return {"ok": True}


# --- Portefeuille -------------------------------------------------------------------------------
@authed.get("/portfolio")
async def get_portfolio(c: Core = Depends(core)) -> dict:
    return portfolio.summary(c.db, c.market.quotes, c.ls)


class PositionIn(BaseModel):
    quantity: float = Field(gt=0)
    cost_price: float = Field(gt=0)
    note: str = Field("", max_length=300)
    # ISIN facultatif : permet de valoriser la position au prix LS Exchange (celui de Trade Republic).
    isin: str = Field("", max_length=12)


@authed.put("/portfolio/{symbol}")
async def set_position(symbol: str, body: PositionIn, c: Core = Depends(core)) -> dict:
    sym = symbol.upper()
    await _snapshot_or_404(c, sym)
    isin = body.isin.strip().upper()
    ls_id = None
    if isin:
        if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin):
            raise HTTPException(422, f"ISIN invalide : {isin}")
        try:
            ls_id = (await c.ls.client.find(isin))["instrument_id"]
        except LSError as e:
            raise HTTPException(404, str(e)) from e
    c.db.execute(
        """INSERT INTO positions (ticker, user_id, quantity, cost_price, note, updated_at, isin, ls_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(ticker) DO UPDATE SET quantity = excluded.quantity, cost_price = excluded.cost_price,
           note = excluded.note, updated_at = excluded.updated_at, isin = excluded.isin, ls_id = excluded.ls_id""",
        (sym, USER_ID, body.quantity, body.cost_price, body.note, time.time(), isin, ls_id),
    )
    await c.sync_symbols()
    await c.ls.refresh(portfolio.positions(c.db), force=True)
    return portfolio.summary(c.db, c.market.quotes, c.ls)


@authed.delete("/portfolio/{symbol}")
async def delete_position(symbol: str, c: Core = Depends(core)) -> dict:
    c.db.execute("DELETE FROM positions WHERE ticker = ? AND user_id = ?", (symbol.upper(), USER_ID))
    await c.sync_symbols()
    return portfolio.summary(c.db, c.market.quotes, c.ls)


# --- Analyse -----------------------------------------------------------------------------------
@authed.get("/analysis")
async def analysis(symbol: str, c: Core = Depends(core)) -> dict:
    sym = symbol.upper()
    try:
        q = await c.analysis.quant(sym)
    except Exception as e:
        raise HTTPException(502, f"Historique indisponible : {e}") from e
    latest = c.analysis.latest(sym)
    return {"symbol": sym, "quant": q, "latest": latest, "status": c.analysis.status.get(sym)}


class RunIn(BaseModel):
    symbol: str


@authed.post("/analysis/run")
async def run_analysis(body: RunIn, c: Core = Depends(core)) -> dict:
    sym = body.symbol.strip().upper()
    await _snapshot_or_404(c, sym)
    return c.analysis.enqueue(sym, "manual")


@authed.get("/ai/models")
async def ai_models(url: str | None = None, c: Core = Depends(core)) -> dict:
    from ..analysis.llm import Ollama, OllamaError

    base = url or get_settings(c.db)["ai"]["url"]
    try:
        return {"ok": True, "models": await Ollama(base).models()}
    except OllamaError as e:
        return {"ok": False, "models": [], "error": str(e)}


# --- Actions à surveiller --------------------------------------------------------------------------
@authed.get("/picks")
def get_picks(c: Core = Depends(core)) -> dict:
    from ..analysis.screener import THEMES

    picks = c.screener.today()
    for p in picks:
        q = c.market.quotes.get(p["symbol"])
        p["current"] = q.price if q else None
        p["theme_label"] = THEMES.get(p["theme"], p["theme"])
        p["theme_labels"] = [THEMES.get(t, t) for t in (p.get("themes") or [])] if isinstance(p.get("themes"), list) else []
    return {"day": picks[0]["day"] if picks else None, "picks": picks, "status": c.screener.status,
            "scoreboard": c.screener.scoreboard()}


@authed.post("/picks/run")
async def run_picks(c: Core = Depends(core)) -> dict:
    # async obligatoire : la sélection démarre une tâche de fond sur la boucle d'événements
    # (une route synchrone s'exécute dans un thread sans boucle → erreur 500).
    started = c.jobs.start_picks("manual")
    return {"started": started, "status": c.screener.status}


# --- Surveillance, sauvegardes, récap ----------------------------------------------------------------
@authed.get("/system")
def system_status(c: Core = Depends(core)) -> dict:
    last = c.db.kv_get("last_backup")
    return {
        "stream": c.market.stream_health(),
        "heartbeat": c.jobs.last_heartbeat,
        "backups": c.jobs.backups()[:5],
        "last_backup": float(last) if last else None,
        "extra_backup_dir": str(c.settings.backup_dir) if c.settings.backup_dir else None,
    }


@authed.post("/system/heartbeat")
async def test_heartbeat(c: Core = Depends(core)) -> dict:
    r = await c.jobs.heartbeat(force=True)
    if r is None:
        raise HTTPException(400, "Aucune URL de surveillance configurée.")
    if not r["ok"]:
        raise HTTPException(502, f"Le service de surveillance n'a pas répondu correctement ({r.get('status') or r.get('error')}).")
    return r


@authed.post("/system/backup")
async def backup_now(c: Core = Depends(core)) -> dict:
    p = await asyncio.to_thread(c.jobs.backup_now)
    return {"name": p.name}


@authed.get("/system/backup/{name}")
def download_backup(name: str, c: Core = Depends(core)) -> FileResponse:
    p = c.jobs.backup_dir / name
    if not name.startswith("stockwatch-") or not name.endswith(".db") or not p.is_file():
        raise HTTPException(404, "Sauvegarde introuvable.")
    return FileResponse(p, filename=name, media_type="application/octet-stream")


@authed.post("/recap/test")
async def test_recap(c: Core = Depends(core)) -> dict:
    built = c.jobs.build_recap()
    if not built:
        raise HTTPException(400, "Pas encore de cotations pour la watchlist.")
    await c.jobs.daily_recap(force=True)
    return {"title": built[0], "body": built[1]}


# --- Export / import -----------------------------------------------------------------------
ALERT_FIELDS = ("ticker", "type", "params", "channels", "frequency", "cooldown_min", "active_hours", "note", "enabled")


@authed.get("/export")
def export(c: Core = Depends(core)) -> dict:
    alerts = c.db.all("SELECT * FROM alerts WHERE user_id = ?", (USER_ID,))
    return {
        "version": 1,
        "exported_at": time.time(),
        "watchlist": c.watchlist_tickers(),
        "alerts": [{k: (bool(a[k]) if k == "enabled" else a[k]) for k in ALERT_FIELDS} for a in alerts],
        "positions": [{k: p[k] for k in ("ticker", "quantity", "cost_price", "note", "isin")} for p in portfolio.positions(c.db)],
    }


class ImportIn(BaseModel):
    version: int = 1
    watchlist: list[str] = []
    alerts: list[AlertIn] = []
    positions: list[dict[str, Any]] = []
    replace: bool = False


@authed.post("/import")
async def import_data(body: ImportIn, c: Core = Depends(core)) -> dict:
    wid = _watchlist_id(c)
    if body.replace:
        c.db.execute("DELETE FROM watchlist_items WHERE watchlist_id = ?", (wid,))
        c.db.execute("DELETE FROM alerts WHERE user_id = ?", (USER_ID,))
        c.db.execute("DELETE FROM positions WHERE user_id = ?", (USER_ID,))
    pos = c.db.one("SELECT COALESCE(MAX(position), -1) + 1 AS p FROM watchlist_items WHERE watchlist_id = ?", (wid,))["p"]
    for i, s in enumerate(body.watchlist):
        c.db.execute("INSERT OR IGNORE INTO watchlist_items (watchlist_id, ticker, position) VALUES (?, ?, ?)",
                     (wid, s.strip().upper(), pos + i))
    for a in body.alerts:
        c.db.execute(
            """INSERT INTO alerts (user_id, ticker, type, params, channels, frequency, cooldown_min, active_hours, note,
                                   enabled, state, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', ?)""",
            (USER_ID, a.ticker, a.type, dumps(a.params), dumps(a.channels), a.frequency, a.cooldown_min,
             a.active_hours, a.note, int(a.enabled), time.time()),
        )
    for p in body.positions:
        try:
            pos = PositionIn(**p)
        except Exception:
            continue
        c.db.execute(
            "INSERT OR REPLACE INTO positions (ticker, user_id, quantity, cost_price, note, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (str(p.get("ticker", "")).upper(), USER_ID, pos.quantity, pos.cost_price, pos.note, time.time()),
        )
    await c.sync_symbols()
    return {"watchlist": len(body.watchlist), "alerts": len(body.alerts), "positions": len(body.positions)}


router.include_router(authed)

