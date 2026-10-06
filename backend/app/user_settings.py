"""Préférences utilisateur (stockées en JSON dans users.settings)."""

from __future__ import annotations

import copy
from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from .db import USER_ID, Database, dumps

DEFAULTS: dict[str, Any] = {
    "theme": "dark",  # dark | light | system
    "timezone": "Europe/Paris",
    "language": "fr",
    "dnd": {"enabled": False, "start": "22:00", "end": "07:00"},
    "push": {"enabled": True},
    "ntfy": {"enabled": False, "server": "https://ntfy.sh", "topic": "", "token": ""},
    "discord": {"enabled": False, "webhook_url": ""},
    "default_channels": ["push"],
    # IA locale (Ollama) pour les analyses. models : modèle par analyste, vide = modèle par défaut.
    "ai": {
        "enabled": False,
        "url": "http://127.0.0.1:11434",
        "model": "qwen2.5:7b",
        "models": {"technical": "", "fundamental": "", "news": "", "contrarian": "", "synthesis": ""},
        "nightly": True,
        "nightly_time": "22:30",
    },
    # Surveillance : URL de « ping » (healthchecks.io…) appelée toutes les 5 min, et alerte si le flux de prix se coupe.
    "monitoring": {"heartbeat_url": "", "stream_alerts": True},
    # Récap de fin de journée envoyé sur les canaux par défaut (lundi-vendredi).
    "recap": {"enabled": True, "time": "22:15"},
    # Actions à surveiller : sélection quotidienne (lundi-vendredi) de 5 titres hors watchlist.
    "picks": {"enabled": True, "time": "08:00", "notify": False},
    "onboarded": False,
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def get_settings(db: Database) -> dict:
    row = db.one("SELECT settings FROM users WHERE id = ?", (USER_ID,))
    return _merge(DEFAULTS, (row or {}).get("settings") or {})


def update_settings(db: Database, patch: dict) -> dict:
    merged = _merge(get_settings(db), patch)
    db.execute("UPDATE users SET settings = ? WHERE id = ?", (dumps(merged), USER_ID))
    return merged


def _parse(hhmm: str) -> time:
    h, m = hhmm.split(":")
    return time(int(h), int(m))


def in_dnd(settings: dict, now: datetime | None = None) -> bool:
    dnd = settings.get("dnd") or {}
    if not dnd.get("enabled"):
        return False
    try:
        tz = ZoneInfo(settings.get("timezone") or "Europe/Paris")
        start, end = _parse(dnd["start"]), _parse(dnd["end"])
    except Exception:
        return False
    t = (now or datetime.now(tz)).astimezone(tz).time()
    if start <= end:
        return start <= t < end
    return t >= start or t < end  # plage à cheval sur minuit


def enabled_channels(settings: dict) -> set[str]:
    """Canaux activés et configurés dans les réglages."""
    out = set()
    if settings["push"].get("enabled"):
        out.add("push")
    if settings["ntfy"].get("enabled") and settings["ntfy"].get("topic"):
        out.add("ntfy")
    if settings["discord"].get("enabled") and settings["discord"].get("webhook_url"):
        out.add("discord")
    return out
