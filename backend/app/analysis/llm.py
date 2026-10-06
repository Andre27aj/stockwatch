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

    async def chat(self, model: str, system: str, user: str) -> tuple[str, float]:
        t0 = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as c:
                r = await c.post(f"{self.url}/api/chat", json={
                    "model": model,
                    "stream": False,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    "options": {"temperature": 0.3, "num_ctx": 4096},
                })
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
- Aucune recommandation d'achat, de vente ou de conservation, aucun objectif de cours : tu informes, tu ne conseilles pas.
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
                  "Structure exactement en 4 parties avec ces titres en gras : **Consensus**, **Divergences**, "
                  "**Risques**, **Scénarios théoriques à 1 mois**. Pour les scénarios, reprends uniquement les "
                  "fourchettes du cône de probabilité fourni (bas, central, haut) et rappelle le taux de "
                  "réussite réel des modèles. 200 mots maximum.\n" + RULES.replace("en 4 à 6 puces courtes, 120 mots maximum, sans titre ni introduction", "de façon concise"),
    },
}
ANALYST_ORDER = ("technical", "fundamental", "news", "contrarian", "synthesis")


def _n(v: float | None, d: int = 2, suffix: str = "") -> str:
    return "n.d." if v is None else f"{fmt.num(v, d)}{suffix}"


def _p(v: float | None) -> str:
    return "n.d." if v is None else fmt.signed_pct(v)


def technical_data(name: str, symbol: str, currency: str, ind: dict) -> str:
    if not ind.get("enough_data"):
        return f"{name} ({symbol}) : historique insuffisant pour l'analyse technique."
    c = currency
    return f"""Titre : {name} ({symbol})
Cours : {fmt.price(ind['price'], c)}
Tendance (cours vs moyennes 50 et 200 jours) : {ind['trend']}
Moyenne mobile 20 j : {_n(ind['sma20'])} · 50 j : {_n(ind['sma50'])} ({_p(ind['dist_sma50'])} d'écart) · 200 j : {_n(ind['sma200'])} ({_p(ind['dist_sma200'])} d'écart)
RSI 14 : {_n(ind['rsi14'], 1)} (au-dessus de 70 = suracheté, en dessous de 30 = survendu)
Volatilité annualisée : 20 j {_n(ind['vol20'], 1, ' %')} · 1 an {_n(ind['vol1y'], 1, ' %')}
Performance : 1 sem. {_p(ind['perf_1w'])} · 1 mois {_p(ind['perf_1m'])} · 3 mois {_p(ind['perf_3m'])} · depuis janvier {_p(ind['perf_ytd'])} · 1 an {_p(ind['perf_1y'])}
Plus haut / plus bas 52 sem. : {_n(ind['high_52w'])} / {_n(ind['low_52w'])} (cours à {_p(ind['from_high_52w'])} du plus haut)
Plus bas / plus haut 3 mois : {_n(ind['low_3m'])} / {_n(ind['high_3m'])}
Pire baisse sur 1 an (drawdown max) : {_p(ind['max_drawdown_1y'])}
Volume du dernier jour / moyenne 20 j : {_n(ind['volume_ratio'], 2, '×')}"""


def fundamental_data(q: dict, ind: dict) -> str:
    c = q.get("currency", "")
    return f"""Titre : {q.get('name')} ({q.get('symbol')}) · place : {q.get('exchange_name')} · devise : {c}
Cours : {_n(q.get('price'))} {c}
Capitalisation : {fmt.num(q['market_cap'] / 1e9, 1) + ' milliards ' + c if q.get('market_cap') else 'n.d.'}
PER (sur 12 mois glissants) : {_n(q.get('pe'), 1)}
Rendement du dividende : {_n(q.get('dividend_yield'), 2, ' %')}
Plus haut / plus bas 52 sem. : {_n(q.get('high_52w'))} / {_n(q.get('low_52w'))}
Performance 1 an : {_p(ind.get('perf_1y'))}
Non disponibles : chiffre d'affaires, marges, dette, croissance des bénéfices, comparaison sectorielle."""


def news_data(name: str, symbol: str, news: list[dict]) -> str:
    if not news:
        return f"Aucun titre d'actualité récent disponible pour {name} ({symbol})."
    lines = [f"- [{n['date']}] {n['title']} ({n['source']})" for n in news[:10]]
    return f"Titres d'actualité récents sur {name} ({symbol}), du plus récent au plus ancien :\n" + "\n".join(lines)


def contrarian_data(reports: dict[str, str]) -> str:
    return "\n\n".join(f"### {ROLES[k]['label']}\n{v}" for k, v in reports.items())


def synthesis_data(name: str, symbol: str, currency: str, reports: dict[str, str], cone: dict | None, bt: dict | None) -> str:
    parts = [f"Titre : {name} ({symbol})", contrarian_data(reports)]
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
