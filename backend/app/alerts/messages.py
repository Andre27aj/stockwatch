"""Textes des alertes : description d'une règle et message de déclenchement."""

from __future__ import annotations

from .. import fmt
from .engine import Fire


def describe(alert: dict, currency: str = "") -> str:
    """Résumé court d'une règle, ex. « ≥ 260,00 $ », « −3 % dans la journée »."""
    p, t = alert["params"], alert["type"]
    if t == "price":
        op = "≥" if p.get("direction") == "above" else "≤"
        return f"{op} {fmt.price(float(p['price']), currency)}"
    if t == "day_change":
        sign = "+" if p.get("direction") == "up" else fmt.MINUS
        return f"{sign}{fmt.pct(abs(float(p['pct'])))} dans la journée"
    if t == "steps":
        return f"chaque palier de ±{fmt.pct(abs(float(p['step'])))}"
    return t


def build(alert: dict, fire: Fire, name: str, currency: str) -> tuple[str, str]:
    """(titre, corps) de la notification."""
    sym = alert["ticker"]
    price = fmt.price(fire.price, currency)
    day = f" ({fmt.signed_pct(fire.change_pct)} aujourd'hui)" if fire.change_pct is not None else ""

    if fire.type == "price":
        above = fire.direction == "above"
        thr = fmt.price(fire.threshold or 0, currency)
        title = f"{sym} {'≥' if above else '≤'} {thr}"
        body = f"{name} est passé {'au-dessus' if above else 'en dessous'} de {thr} : {price}{day}."
    elif fire.type == "day_change":
        up = fire.direction == "up"
        title = f"{sym} {fmt.signed_pct(fire.change_pct or 0)} aujourd'hui"
        sign = "+" if up else fmt.MINUS
        body = f"{name} {'monte' if up else 'baisse'} de {fmt.num(abs(fire.change_pct or 0), 2)}{fmt.NBSP}% (seuil {sign}{fmt.pct(fire.threshold or 0)}) : {price}."
    else:  # steps
        level = fire.level or 0
        lvl = f"{'+' if level > 0 else fmt.MINUS}{fmt.pct(abs(level))}"
        title = f"{sym} {fmt.signed_pct(fire.change_pct or 0)} aujourd'hui"
        body = f"{name} a franchi le palier {lvl} : {price}."

    note = (alert.get("note") or "").strip()
    if note:
        body += f"\nNote : {note}"
    return title, body
