"""Client Ollama (IA locale) et consignes des analystes."""

from __future__ import annotations

import re
import time

import httpx

from .. import fmt

TIMEOUT = httpx.Timeout(connect=5, read=600, write=30, pool=5)


class OllamaError(Exception):
    pass


class Ollama:
    def __init__(self, url: str) -> None:
        self.url = url.rstrip("/")

    async def models(self) -> list[str]:
        try:
            async with httpx.AsyncClient(timeout=5) as c:
                r = await c.get(f"{self.url}/api/tags")
                r.raise_for_status()
        except Exception as e:
            raise OllamaError(f"Ollama injoignable sur {self.url} ({e.__class__.__name__}).") from e
        return sorted(m["name"] for m in r.json().get("models", []))

    async def chat(self, model: str, system: str, user: str, json_mode: bool = False) -> tuple[str, float]:
        t0 = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as c:
                payload = {
                    "model": model,
                    "stream": False,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    "options": {"temperature": 0.3, "num_ctx": 4096},
                }
                if json_mode:
                    payload["format"] = "json"  # Ollama contraint la sortie à du JSON valide
                r = await c.post(f"{self.url}/api/chat", json=payload)
        except httpx.HTTPError as e:
            raise OllamaError(f"Ollama injoignable sur {self.url} ({e.__class__.__name__}).") from e
        if r.status_code == 404:
            raise OllamaError(f"Modèle « {model} » absent : lance « ollama pull {model} » sur le PC.")
        if r.status_code >= 300:
            raise OllamaError(f"Ollama a répondu {r.status_code} : {r.text[:200]}")
        text = r.json().get("message", {}).get("content", "")
        # Certains modèles « raisonnent » à voix haute entre balises <think> : on ne garde que la réponse.
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
        return text, time.monotonic() - t0


# --- Consignes ----------------------------------------------------------------------------------------
RULES = """Règles impératives :
- Utilise UNIQUEMENT les données fournies. N'invente aucun chiffre, aucune date, aucun fait.
- Si une donnée manque, dis-le au lieu de supposer.
- Ne formule pas ta propre recommandation d'achat ou de vente ni d'objectif de cours. Si un signal calculé est fourni, tu peux le citer tel quel, avec son bilan.
- Les interprétations entre crochets [ ] sont déjà correctes : reprends-les, ne les recalcule pas.
- Exprime l'incertitude. Le passé ne prédit pas l'avenir.
- Réponds en français, en 4 à 6 puces courtes, 120 mots maximum, sans titre ni introduction."""

ROLES: dict[str, dict[str, str]] = {
    "technical": {
        "label": "Analyste technique",
        "system": "Tu es l'analyste technique d'une équipe d'analyse boursière. Ton angle : tendance, dynamique, "
                  "volatilité et niveaux de prix clés, à partir des indicateurs calculés fournis.\n" + RULES,
    },
    "fundamental": {
        "label": "Analyste fondamental",
        "system": "Tu es l'analyste fondamental d'une équipe d'analyse boursière. Ton angle : valorisation "
                  "(PER, rendement, capitalisation) et ce qu'elle implique, avec prudence. Les données sont "
                  "limitées : signale ce qu'il faudrait de plus pour conclure.\n" + RULES,
    },
    "news": {
        "label": "Analyste actualités",
        "system": "Tu es l'analyste actualités d'une équipe d'analyse boursière. Ton angle : les thèmes des "
                  "titres d'articles récents fournis et leur tonalité (positive, négative, neutre). Ne spécule "
                  "pas au-delà de ce que disent les titres.\n" + RULES,
    },
    "contrarian": {
        "label": "Contradicteur",
        "system": "Tu es le contradicteur d'une équipe d'analyse boursière. On te donne les avis des autres "
                  "analystes. Ton rôle : trouver 3 à 4 failles, angles morts, hypothèses fragiles ou risques "
                  "qu'ils ont minimisés. Sois précis et constructif.\n" + RULES,
    },
    "synthesis": {
        "label": "Synthèse",
        "system": "Tu rédiges la synthèse finale d'une équipe d'analyse boursière, pour un particulier. "
"Structure exactement en 3 parties avec ces titres en gras : **Consensus**, **Divergences**, "
                  "**Risques**. Ne parle ni de scénarios chiffrés ni du signal : ces parties sont ajoutées "
                  "automatiquement après ton texte. 170 mots maximum.\n" + RULES.replace("en 4 à 6 puces courtes, 120 mots maximum, sans titre ni introduction", "de façon concise"),
    },
}
ANALYST_ORDER = ("technical", "fundamental", "news", "contrarian", "synthesis")


def _n(v: float | None, d: int = 2, suffix: str = "") -> str:
    return "n.d." if v is None else f"{fmt.num(v, d)}{suffix}"


def _p(v: float | None) -> str:
    return "n.d." if v is None else fmt.signed_pct(v)


def _rsi_note(v: float | None) -> str:
    if v is None:
        return "n.d."
    if v >= 70:
        return f"{fmt.num(v, 0)} [zone de surachat : au-dessus du seuil de 70]"
    if v <= 30:
        return f"{fmt.num(v, 0)} [zone de survente : en dessous du seuil de 30]"
    side = "plutôt haut" if v >= 60 else "plutôt bas" if v <= 40 else "milieu de zone"
    return f"{fmt.num(v, 0)} [zone neutre, entre 30 et 70, {side} ; PAS suracheté ni survendu]"


def _gap_note(v: float | None, label: str) -> str:
    if v is None:
        return "n.d."
    pos = "au-dessus" if v > 0 else "en dessous"
    return f"{_p(v)} [le cours est {fmt.num(abs(v), 1)} % {pos} de sa {label}]"


def _vol_note(v: float | None) -> str:
    if v is None:
        return "n.d."
    lvl = "faible" if v < 20 else "modérée" if v < 35 else "élevée" if v < 60 else "très élevée"
    return f"{fmt.num(v, 1)} % [{lvl} pour une action]"


def _volume_note(v: float | None) -> str:
    if v is None:
        return "n.d."
    lvl = "inhabituellement fort" if v >= 2 else "au-dessus de la normale" if v >= 1.3 else "inférieur à la normale" if v < 0.7 else "normal"
    return f"{fmt.num(v, 2)}× la moyenne [{lvl}]"


def signal_text(sig: dict | None, currency: str = "") -> str:
    if not sig:
        return "Signal calculé : indisponible (historique trop court)."
    b = sig["backtest"]
    comps = " ; ".join(f"{c['label']} {fmt.num(c['value'], 2)}" for c in sig["components"])
    return (
        f"Signal calculé par des règles fixes (tendance, élan 3 mois, RSI) : {sig['label'].upper()} ({sig['strength']}), "
        f"score {fmt.num(sig['score'], 2)} sur une échelle de −1 à +1 (achat au-dessus de +{fmt.num(sig['threshold'], 2)}, vente en dessous de −{fmt.num(sig['threshold'], 2)}).\n"
        f"Détail des composantes (−1 défavorable, +1 favorable) : {comps}.\n"
        f"Bilan sur {fmt.num(b['years'], 1)} ans en suivant ce signal (investi seulement quand il dit achat, frais compris) : "
        f"{_p(b['strategy_return'])}, contre {_p(b['buyhold_return'])} en gardant simplement l'action. "
        f"Pire baisse : {_p(b['strategy_max_drawdown'])} contre {_p(b['buyhold_max_drawdown'])}. "
        f"Quand il disait achat, le cours a monté dans le mois suivant {_n(b['buy_hit_rate'], 0, ' %')} du temps."
    )


def technical_data(name: str, symbol: str, currency: str, ind: dict, sig: dict | None = None) -> str:
    if not ind.get("enough_data"):
        return f"{name} ({symbol}) : historique insuffisant pour l'analyse technique."
    c = currency
    return f"""Titre : {name} ({symbol})
Cours : {fmt.price(ind['price'], c)}
Tendance : {ind['trend']} [déduite de la position du cours par rapport à ses moyennes 50 et 200 jours, et de la MM50 par rapport à la MM200]
Écart à la moyenne 50 jours : {_gap_note(ind['dist_sma50'], 'moyenne 50 jours')}
Écart à la moyenne 200 jours : {_gap_note(ind['dist_sma200'], 'moyenne 200 jours')}
RSI 14 : {_rsi_note(ind['rsi14'])}
Volatilité annualisée 1 an : {_vol_note(ind['vol1y'])} · sur 20 jours : {_vol_note(ind['vol20'])}
Performance : 1 sem. {_p(ind['perf_1w'])} · 1 mois {_p(ind['perf_1m'])} · 3 mois {_p(ind['perf_3m'])} · depuis janvier {_p(ind['perf_ytd'])} · 1 an {_p(ind['perf_1y'])}
Plus haut / plus bas 52 sem. : {_n(ind['high_52w'])} / {_n(ind['low_52w'])} [le cours est {fmt.num(abs(ind['from_high_52w']), 1)} % sous son plus haut d'un an]
Plus bas / plus haut des 3 derniers mois : {_n(ind['low_3m'])} / {_n(ind['high_3m'])}
Pire baisse sur 1 an (drawdown maximal) : {_p(ind['max_drawdown_1y'])}
Volume du dernier jour : {_volume_note(ind['volume_ratio'])}
{signal_text(sig, c)}"""


RATINGS = {"strong_buy": "achat fort", "buy": "achat", "hold": "conserver", "underperform": "sous-performance",
           "sell": "vente", "none": "aucun"}


def fundamental_data(q: dict, ind: dict) -> str:
    c = q.get("currency", "")
    price, target = q.get("price"), q.get("target_mean")
    upside = f" [{_p((target / price - 1) * 100)} par rapport au cours]" if price and target else ""
    rating = RATINGS.get(q.get("analyst_rating") or "", q.get("analyst_rating") or "n.d.")
    return f"""Titre : {q.get('name')} ({q.get('symbol')}) · place : {q.get('exchange_name')} · devise : {c}
Secteur : {q.get('sector') or 'n.d.'} · activité : {q.get('industry') or 'n.d.'}
Cours : {_n(price)} {c}
Capitalisation : {fmt.num(q['market_cap'] / 1e9, 1) + ' milliards ' + c if q.get('market_cap') else 'n.d.'}
PER sur 12 mois glissants : {_n(q.get('pe'), 1)} · PER sur les bénéfices attendus : {_n(q.get('forward_pe'), 1)}
Cours / valeur comptable : {_n(q.get('price_to_book'), 1)}
Croissance du chiffre d'affaires (sur un an) : {_p(q.get('revenue_growth'))} · croissance des bénéfices : {_p(q.get('earnings_growth'))}
Marge nette : {_n(q.get('profit_margin'), 1, ' %')}
Dette / capitaux propres : {_n(q.get('debt_to_equity'), 0, ' %')}
Rendement du dividende : {_n(q.get('dividend_yield'), 2, ' %')}
Bêta (sensibilité au marché, 1 = comme le marché) : {_n(q.get('beta'), 2)}
Consensus des analystes ({_n(q.get('analyst_count'), 0)} avis) : {rating} · objectif moyen {_n(target)} {c}{upside}
Performance 1 an : {_p(ind.get('perf_1y'))}
Repères : [PER moins de 15 = plutôt bas, 15 à 25 = moyen, plus de 25 = élevé, à nuancer selon la croissance ; dette/capitaux propres au-dessus de 150 % = endettement élevé ; bêta au-dessus de 1,3 = plus volatil que le marché]
Le consensus et l'objectif sont l'avis d'analystes externes, à citer comme tel, pas à reprendre à ton compte."""


def news_data(name: str, symbol: str, news: list[dict]) -> str:
    if not news:
        return f"Aucun titre d'actualité récent disponible pour {name} ({symbol})."
    lines = [f"- [{n['date']}] {n['title']} ({n['source']})" for n in news[:10]]
    return f"Titres d'actualité récents sur {name} ({symbol}), du plus récent au plus ancien :\n" + "\n".join(lines)


def contrarian_data(reports: dict[str, str]) -> str:
    return "\n\n".join(f"### {ROLES[k]['label']}\n{v}" for k, v in reports.items())


def synthesis_data(name: str, symbol: str, currency: str, reports: dict[str, str], cone: dict | None, bt: dict | None,
                   sig: dict | None = None) -> str:
    parts = [f"Titre : {name} ({symbol})", contrarian_data(reports), "### Signal calculé\n" + signal_text(sig, currency)]
    if cone:
        h = cone["horizons"]["21"]
        parts.append(
            "### Cône de probabilité à 1 mois (si la volatilité d'un an se maintient, sans tendance)\n"
            f"Cours actuel {fmt.price(cone['price'], currency)} · bas (5 %) {fmt.price(h['p05'], currency)} · "
            f"bas probable (16 %) {fmt.price(h['p16'], currency)} · haut probable (84 %) {fmt.price(h['p84'], currency)} · "
            f"haut (95 %) {fmt.price(h['p95'], currency)}")
    if bt:
        lines = [f"- {m['label']} : prévoit actuellement « {m['prediction']} », "
                 f"taux de réussite historique {_n(m['hit_rate'], 0, ' %')}" for m in bt["models"].values()]
        parts.append(f"### Modèles de direction à {bt['horizon_days']} séances, testés sur {bt['years']} ans\n"
                     + "\n".join(lines)
                     + f"\n(Sur la période, le titre a monté {_n(bt['up_share'], 0, ' %')} du temps sur ce même horizon.)")
    return "\n\n".join(parts)


def fixed_sections(currency: str, cone: dict | None, sig: dict | None) -> str:
    """Parties chiffrées de la synthèse, rédigées par le code (un petit modèle les déformait)."""
    out = []
    if cone:
        h = cone["horizons"]["21"]
        out.append(
            "**Scénarios théoriques à 1 mois**\n"
            f"- Si la volatilité d'un an se maintient, le cours a environ 68 % de chances de finir entre "
            f"{fmt.price(h['p16'], currency)} et {fmt.price(h['p84'], currency)} "
            f"(cours actuel {fmt.price(cone['price'], currency)}).\n"
            f"- Et environ 90 % de chances entre {fmt.price(h['p05'], currency)} et {fmt.price(h['p95'], currency)}.\n"
            "- C'est une mesure du risque, pas une prévision de direction.")
    if sig:
        b = sig["backtest"]
        mots = {"achat": "ACHAT", "neutre": "NEUTRE", "vente": "VENTE"}
        motifs = sorted(sig["components"], key=lambda c: abs(c["value"] * c["weight"]), reverse=True)
        sens = lambda v: "favorable" if v > 0.05 else "défavorable" if v < -0.05 else "neutre"  # noqa: E731
        noms = {"trend": "tendance", "momentum": "élan sur 3 mois", "rsi": "RSI"}
        detail = ", ".join(f"{noms.get(c['key'], c['key'])} {sens(c['value'])}" for c in motifs)
        if b["strategy_return"] > b["buyhold_return"]:
            bilan = (f"suivre ce signal a rapporté {_p(b['strategy_return'])}, mieux que garder l'action "
                     f"({_p(b['buyhold_return'])})")
        else:
            bilan = (f"garder l'action a rapporté {_p(b['buyhold_return'])}, mieux que suivre ce signal "
                     f"({_p(b['strategy_return'])})")
        risque = ("avec une pire baisse plus limitée" if b["strategy_max_drawdown"] > b["buyhold_max_drawdown"]
                  else "sans limiter les baisses")
        out.append(
            "**Signal**\n"
            f"- Signal du jour : {mots[sig['label']]} ({sig['strength']}), score {fmt.num(sig['score'], 2)} sur une échelle de −1 à +1.\n"
            f"- Motifs : {detail}.\n"
            f"- Sur {fmt.num(b['years'], 1)} ans, {bilan}, {risque} pour le signal "
            f"({_p(b['strategy_max_drawdown'])} contre {_p(b['buyhold_max_drawdown'])}).")
    return "\n\n".join(out)
