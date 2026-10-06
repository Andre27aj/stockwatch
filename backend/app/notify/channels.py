"""Canaux de notification : Web Push (VAPID), ntfy, webhook Discord."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from ..db import USER_ID, Database

log = logging.getLogger(__name__)

CHANNELS = ("push", "ntfy", "discord")
AMBER = 0xF5B83D


@dataclass
class Message:
    title: str
    body: str
    url: str
    tag: str = "stockwatch"
    direction: str | None = None  # "up" / "down", pour la couleur Discord


class ChannelError(Exception):
    pass


class Notifier:
    def __init__(self, db: Database, data_dir: Path, vapid_subject: str) -> None:
        self.db = db
        self.vapid_subject = vapid_subject
        self.key_path = data_dir / "vapid_private.pem"
        if not self.key_path.exists():
            v = Vapid()
            v.generate_keys()
            v.save_key(str(self.key_path))
        v = Vapid.from_file(str(self.key_path))
        raw = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.vapid_public_key = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
        self.http = httpx.AsyncClient(timeout=10)

    async def close(self) -> None:
        await self.http.aclose()

    # --- canaux ---------------------------------------------------------------
    async def send_push(self, msg: Message) -> int:
        subs = self.db.all("SELECT endpoint, keys FROM push_subscriptions WHERE user_id = ?", (USER_ID,))
        if not subs:
            raise ChannelError("Aucun appareil abonné aux notifications push.")
        payload = json.dumps({"title": msg.title, "body": msg.body, "url": msg.url, "tag": msg.tag}, ensure_ascii=False)
        sent = 0
        for sub in subs:
            info = {"endpoint": sub["endpoint"], "keys": sub["keys"]}
            try:
                await asyncio.to_thread(
                    webpush, subscription_info=info, data=payload, vapid_private_key=str(self.key_path),
                    vapid_claims={"sub": self.vapid_subject}, ttl=3600,
                )
                sent += 1
            except WebPushException as e:
                status = getattr(e.response, "status_code", None)
                if status in (404, 410):
                    self.db.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (sub["endpoint"],))
                else:
                    log.warning("push %s : %s", sub["endpoint"][:40], e)
        if not sent:
            raise ChannelError("Aucune notification push n'a pu être livrée.")
        return sent

    async def send_ntfy(self, msg: Message, cfg: dict) -> None:
        topic = (cfg.get("topic") or "").strip()
        if not topic:
            raise ChannelError("Topic ntfy non configuré.")
        server = (cfg.get("server") or "https://ntfy.sh").rstrip("/")
        headers = {"Authorization": f"Bearer {cfg['token']}"} if cfg.get("token") else {}
        # Publication JSON : gère l'UTF-8 dans le titre (les en-têtes HTTP non).
        r = await self.http.post(server, json={"topic": topic, "title": msg.title, "message": msg.body,
                                               "click": msg.url, "priority": 4}, headers=headers)
        if r.status_code >= 300:
            raise ChannelError(f"ntfy a répondu {r.status_code} : {r.text[:200]}")

    async def send_discord(self, msg: Message, cfg: dict) -> None:
        url = (cfg.get("webhook_url") or "").strip()
        if not url:
            raise ChannelError("Webhook Discord non configuré.")
        color = {"up": 0x34D399, "down": 0xFF6B6B}.get(msg.direction or "", AMBER)
        r = await self.http.post(url, json={
            "username": "StockWatch",
            "embeds": [{"title": msg.title, "description": msg.body, "url": msg.url, "color": color,
                        "timestamp": datetime.now(UTC).isoformat()}],
        })
        if r.status_code >= 300:
            raise ChannelError(f"Discord a répondu {r.status_code} : {r.text[:200]}")

    async def send(self, channel: str, msg: Message, settings: dict) -> None:
        if channel == "push":
            await self.send_push(msg)
        elif channel == "ntfy":
            await self.send_ntfy(msg, settings.get("ntfy", {}))
        elif channel == "discord":
            await self.send_discord(msg, settings.get("discord", {}))
        else:
            raise ChannelError(f"Canal inconnu : {channel}")

    async def dispatch(self, channels: list[str], msg: Message, settings: dict) -> list[str]:
        """Envoie sur chaque canal en parallèle ; renvoie la liste des canaux livrés."""
        wanted = [c for c in channels if c in CHANNELS]

        async def one(c: str) -> str | None:
            try:
                await self.send(c, msg, settings)
                return c
            except Exception as e:
                log.warning("notification %s : %s", c, e)
                return None

        results = await asyncio.gather(*(one(c) for c in wanted))
        return [c for c in results if c]
