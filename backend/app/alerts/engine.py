"""Évaluation des règles d'alerte — logique pure, sans I/O.

Anti-spam :
- seuils (prix, variation du jour) : déclenchement au franchissement, puis l'alerte est « désarmée »
  jusqu'à ce que le cours repasse nettement de l'autre côté (hystérésis) ;
- paliers : chaque palier n'est notifié qu'une fois par jour et par sens ;
- fréquence : une fois (puis désactivée) / cooldown minimum / une fois par jour ;
- plage horaire « marché » : rien hors séance (l'alerte reste armée et partira à l'ouverture si besoin).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

ALERT_TYPES = ("price", "day_change", "steps")
FREQUENCIES = ("once", "cooldown", "daily")

PRICE_HYSTERESIS = 0.001  # 0,1 % du seuil
PCT_HYSTERESIS = 0.1  # 0,1 point de %


@dataclass
class Snapshot:
    price: float
    prev_close: float | None
    ts: float
    market_open: bool
    local_date: str  # date de séance (fuseau de la place), pour les remises à zéro quotidiennes

    @property
    def change_pct(self) -> float | None:
        if not self.prev_close:
            return None
        return (self.price / self.prev_close - 1) * 100


@dataclass
class Fire:
    type: str
    price: float
    change_pct: float | None
    threshold: float | None = None
    direction: str | None = None
    level: float | None = None  # palier franchi (en %), pour le type "steps"
    extra: dict[str, Any] = field(default_factory=dict)


def _threshold_check(alert: dict, snap: Snapshot) -> tuple[bool, bool, Fire] | None:
    """Renvoie (condition remplie, condition de réarmement, Fire) pour les alertes à seuil."""
    p = alert["params"]
    direction = p.get("direction")
    if alert["type"] == "price":
        thr = float(p["price"])
        v = snap.price
        if direction == "above":
            met, rearm = v >= thr, v < thr * (1 - PRICE_HYSTERESIS)
        else:
            met, rearm = v <= thr, v > thr * (1 + PRICE_HYSTERESIS)
    else:  # day_change
        chg = snap.change_pct
        if chg is None:
            return None
        thr = abs(float(p["pct"]))
        if direction == "up":
            met, rearm = chg >= thr, chg < thr - PCT_HYSTERESIS
        else:
            met, rearm = chg <= -thr, chg > -thr + PCT_HYSTERESIS
    return met, rearm, Fire(type=alert["type"], price=snap.price, change_pct=snap.change_pct, threshold=thr,
                            direction=direction)


def evaluate(alert: dict, snap: Snapshot, now: float) -> tuple[Fire | None, dict]:
    """Évalue une alerte sur un nouveau prix.

    Renvoie (Fire ou None, nouvel état). L'appelant persiste l'état s'il a changé, enregistre
    l'événement et désactive l'alerte si sa fréquence est « once ».
    """
    state: dict = dict(alert.get("state") or {})
    commit: dict = {}
    fire: Fire | None = None

    if alert["type"] in ("price", "day_change"):
        res = _threshold_check(alert, snap)
        if res is None:
            return None, state
        met, rearm, candidate = res
        armed = state.get("armed", True)
        if not armed and rearm:
            state["armed"] = armed = True
        if armed and met:
            fire = candidate
            commit = {"armed": False}

    elif alert["type"] == "steps":
        chg = snap.change_pct
        step = abs(float(alert["params"].get("step") or 0))
        if chg is None or step <= 0:
            return None, state
        if state.get("date") != snap.local_date:
            state = {"date": snap.local_date, "up": 0, "down": 0}
        level = int(chg / step)  # tronqué vers zéro : +4,7 % avec un pas de 2 → palier 2 (+4 %)
        if level > state.get("up", 0):
            commit = {"up": level}
        elif -level > state.get("down", 0):
            commit = {"down": -level}
        if commit:
            fire = Fire(type="steps", price=snap.price, change_pct=chg, level=level * step,
                        direction="up" if level > 0 else "down", threshold=step)
    else:
        return None, state

    if fire is None:
        return None, state

    # Filtres : plage horaire et fréquence. S'ils bloquent, rien n'est consommé.
    if alert.get("active_hours") == "market" and not snap.market_open:
        return None, state
    freq = alert.get("frequency", "once")
    last = alert.get("last_triggered_at")
    if freq == "cooldown" and last is not None and now - last < max(0, int(alert.get("cooldown_min") or 0)) * 60:
        return None, state
    if freq == "daily" and state.get("fired_date") == snap.local_date:
        return None, state

    state.update(commit)
    state["fired_date"] = snap.local_date
    return fire, state
