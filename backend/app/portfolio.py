"""Portefeuille : positions (quantité, prix de revient), valeur et gains en euros."""

from __future__ import annotations

from .db import USER_ID, Database
from .market.lsx import LSPrices
from .market.provider import Quote

BASE_CURRENCY = "EUR"


def fx_symbol(currency: str) -> str | None:
    """Paire Yahoo donnant le nombre d'unités de `currency` pour 1 €, ex. EURUSD=X."""
    c = "GBP" if currency == "GBp" else currency
    return None if not c or c == BASE_CURRENCY else f"EUR{c}=X"


def to_eur(amount: float, currency: str, quotes: dict[str, Quote]) -> float | None:
    if currency == "GBp":
        amount, currency = amount / 100, "GBP"
    sym = fx_symbol(currency)
    if sym is None:
        return amount
    q = quotes.get(sym)
    return amount / q.price if q and q.price else None


def positions(db: Database) -> list[dict]:
    return db.all("SELECT ticker, quantity, cost_price, note, updated_at, isin, ls_id FROM positions "
                  "WHERE user_id = ? ORDER BY ticker", (USER_ID,))


def summary(db: Database, quotes: dict[str, Quote], ls_prices: LSPrices | None = None) -> dict:
    """Valeur, gains du jour et gains totaux, par ligne et au total (en euros).

    Prix LS Exchange (celui de Trade Republic) quand la position a un ISIN et que LS répond,
    sinon prix Yahoo de la cotation suivie.
    """
    rows, total = [], {"value": 0.0, "cost": 0.0, "day_pnl": 0.0, "complete": True}
    for p in positions(db):
        q = quotes.get(p["ticker"])
        cur = q.currency if q else ""
        price = q.price if q else None
        prev = q.prev_close if q else None
        source = "yahoo"
        ls = ls_prices.get(p["ticker"]) if ls_prices and p.get("ls_id") else None
        if ls and cur == "EUR":
            price, prev, source = ls["price"], ls["prev_close"] or prev, "ls"
        row = {**p, "currency": cur, "name": q.name if q else p["ticker"], "price": price, "price_source": source,
               "ls_error": ls_prices.errors.get(p["ticker"]) if ls_prices else None}
        if price is None:
            total["complete"] = False
            rows.append(row)
            continue
        value = price * p["quantity"]
        cost = p["cost_price"] * p["quantity"]
        day = (price - prev) * p["quantity"] if prev else 0.0
        row.update(value=value, pnl=value - cost, pnl_pct=(value / cost - 1) * 100 if cost else None, day_pnl=day)
        v_eur, c_eur, d_eur = to_eur(value, cur, quotes), to_eur(cost, cur, quotes), to_eur(day, cur, quotes)
        row.update(value_eur=v_eur)
        if v_eur is None or c_eur is None or d_eur is None:
            total["complete"] = False
        else:
            total["value"] += v_eur
            total["cost"] += c_eur
            total["day_pnl"] += d_eur
        rows.append(row)
    for r in rows:
        r["weight"] = (r["value_eur"] / total["value"] * 100) if r.get("value_eur") and total["value"] else None
    prev = total["value"] - total["day_pnl"]
    total.update(
        currency=BASE_CURRENCY,
        pnl=total["value"] - total["cost"],
        pnl_pct=(total["value"] / total["cost"] - 1) * 100 if total["cost"] else None,
        day_pct=(total["day_pnl"] / prev * 100) if prev else None,
    )
    return {"positions": rows, "total": total}


def needed_symbols(db: Database, quotes: dict[str, Quote]) -> set[str]:
    """Titres en portefeuille + paires de devises nécessaires à la conversion en euros."""
    out = set()
    for p in positions(db):
        out.add(p["ticker"])
        q = quotes.get(p["ticker"])
        fx = fx_symbol(q.currency) if q else None
        if fx:
            out.add(fx)
    return out
