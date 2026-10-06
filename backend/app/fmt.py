"""Formatage des nombres à la française : 7 412,85 · +2,14 % · 548,20 € · 182,40 $."""

NNBSP = " "  # espace fine insécable (milliers)
NBSP = " "
MINUS = "−"

CURRENCY_SYMBOLS = {"EUR": "€", "USD": "$", "GBP": "£", "GBp": "p", "JPY": "¥", "CHF": "CHF"}


def decimals_for(value: float) -> int:
    return 4 if abs(value) < 2 else 2


def num(value: float, decimals: int | None = None) -> str:
    d = decimals_for(value) if decimals is None else decimals
    s = f"{abs(value):,.{d}f}".replace(",", NNBSP).replace(".", ",")
    return (MINUS + s) if value < 0 else s


def price(value: float, currency: str = "") -> str:
    sym = CURRENCY_SYMBOLS.get(currency, currency)
    return f"{num(value)}{NBSP}{sym}" if sym else num(value)


def signed_pct(value: float, decimals: int = 2) -> str:
    sign = "+" if value > 0 else (MINUS if value < 0 else "")
    return f"{sign}{num(abs(value), decimals)}{NBSP}%"


def pct(value: float) -> str:
    """Pourcentage de seuil, sans décimales inutiles : 3 %, 2,5 %."""
    s = num(value, 2).rstrip("0").rstrip(",")
    return f"{s}{NBSP}%"
