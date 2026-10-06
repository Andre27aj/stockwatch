"""WebSocket /ws : cotations en direct + alertes déclenchées.

Client → serveur : {"type": "subscribe" | "unsubscribe", "symbols": [...]}  (titres hors watchlist consultés)
Serveur → client : {"type": "snapshot", "quotes": [...], "unread": n}
                   {"type": "quotes", "quotes": [...]}   (lots toutes les 500 ms)
                   {"type": "alert_event", "event": {...}}
"""

from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..core import Client, Core

router = APIRouter()

MAX_CLIENT_SYMBOLS = 50


@router.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    c: Core = ws.app.state.core
    if not c.check_token(ws.query_params.get("token")):
        await ws.close(code=4401)
        return
    await ws.accept()
    client = Client()
    c.hub.clients.add(client)
    unread = c.db.one("SELECT COUNT(*) AS n FROM alert_events WHERE read = 0")["n"]
    await ws.send_json({
        "type": "snapshot",
        "quotes": [c.market.snapshot(q) for q in c.market.quotes.values()],
        "unread": unread,
    })

    async def writer() -> None:
        while True:
            await ws.send_json(await client.queue.get())

    async def reader() -> None:
        while True:
            msg = await ws.receive_json()
            syms = {str(s).upper() for s in msg.get("symbols", [])}
            if msg.get("type") == "subscribe":
                syms -= client.symbols
                syms = set(list(syms)[: max(0, MAX_CLIENT_SYMBOLS - len(client.symbols))])
                client.symbols |= syms
                await c.market.client_subscribe(syms)
                fresh = [c.market.quotes[s] for s in syms if s in c.market.quotes]
                if fresh:
                    c.hub.send(client, {"type": "quotes", "quotes": [c.market.snapshot(q) for q in fresh]})
            elif msg.get("type") == "unsubscribe":
                syms &= client.symbols
                client.symbols -= syms
                await c.market.client_unsubscribe(syms)
            elif msg.get("type") == "ping":
                c.hub.send(client, {"type": "pong"})

    tasks = [asyncio.create_task(writer()), asyncio.create_task(reader())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
    except WebSocketDisconnect:
        pass
    finally:
        for t in tasks:
            t.cancel()
        with contextlib.suppress(Exception):
            await asyncio.gather(*tasks, return_exceptions=True)
        c.hub.clients.discard(client)
        await c.market.client_unsubscribe(client.symbols)
