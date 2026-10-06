# StockWatch

Suivi boursier en temps réel : watchlist, graphiques en direct, alertes configurables et notifications (Push navigateur, ntfy, Discord). Implémente la V1 de `STOCKWATCH_SPEC.md` avec le design system de `STOCKWATCH_DESIGN.md`.

## Lancer en local

```bash
# Backend (FastAPI) — http://127.0.0.1:8000
cd backend
uv run uvicorn app.main:app --port 8000

# Front (React + Vite) — http://localhost:5173 (proxifie /api et /ws vers :8000)
cd frontend
npm install
npm run dev
```

Hors séance ou hors ligne : `SW_PROVIDER=demo uv run uvicorn app.main:app` (marché simulé).

Tests : `cd backend && uv run pytest`.

## Configuration (variables `SW_*`, ou `backend/.env`)

| Variable | Défaut | Rôle |
|---|---|---|
| `SW_PASSWORD` | vide | Mot de passe unique. **À définir dès que le serveur est exposé.** Vide = pas d'auth. |
| `SW_PROVIDER` | `yahoo` | `yahoo` (temps réel gratuit) ou `demo` |
| `SW_DATA_DIR` | `data` | SQLite + clés VAPID (générées au 1er lancement) |
| `SW_PUBLIC_URL` | `http://localhost:5173` | URL du front, pour les liens dans les notifs |
| `SW_CORS_ORIGINS` | localhost:5173 | Origines autorisées si le front est hébergé ailleurs (JSON : `["https://…"]`) |
| `SW_VAPID_SUBJECT` | `mailto:…` | Contact VAPID pour le Web Push |

## Déploiement (VM Oracle Cloud Always Free, ou n'importe quel serveur Ubuntu)

```bash
./deploy/deploy.sh <IP> ~/.ssh/stockwatch_oracle
```

Ce script compile le front, envoie le code, installe Docker et lance l'app derrière Caddy, qui fournit le HTTPS automatique sur `https://<ip-avec-tirets>.sslip.io`. Au premier déploiement, il copie aussi la configuration et tes données locales. Pour mettre à jour l'app, relance la même commande.
Côté Oracle, les ports 80 et 443 doivent être ouverts dans la Security List du VCN.

### Autres options

- **Tout-en-un** : `cd frontend && npm run build`, puis le backend sert `frontend/dist`. Expose le port 8000 via Tailscale Funnel ou Cloudflare Tunnel (HTTPS obligatoire pour le push et la PWA).
- **Front sur Cloudflare Pages** : build avec `VITE_API_URL=https://ton-tunnel…`, puis ajoute l'origine Pages à `SW_CORS_ORIGINS`.

## Architecture

```
backend/app/
  market/   yahoo.py (flux WebSocket Yahoo + yfinance), demo.py, hours.py (horaires et jours fériés), service.py (cotations en mémoire)
  alerts/   engine.py (règles pures + anti-spam), service.py (évaluation à chaque tick, historique, envoi), messages.py
  notify/   channels.py (Web Push VAPID, ntfy, Discord)
  api/      routes.py (REST), ws.py (WebSocket /ws : cotations par lots de 500 ms + alertes)
frontend/src/
  lib/        api, live (WebSocket + store), format (fr-FR), push
  components/ PriceChart (Lightweight Charts, seuils déplaçables), AlertEditor (formulaire en phrase), WatchlistRow…
  pages/      Dashboard, Watchlist, Stock, Alerts, Notifications, Settings, Onboarding, Login
```

**Anti-spam** : une alerte de seuil ne se déclenche qu'au franchissement, puis reste désarmée jusqu'à ce que le cours repasse le seuil (avec 0,1 % de marge). Les paliers sont notifiés une fois par jour et par sens. Viennent ensuite la fréquence (une fois, délai minimum ou une fois par jour), la plage « pendant le marché » et le « ne pas déranger ».

## Limites connues (V1)

- Séance régulière uniquement : les prix du pré-marché et de l'après-clôture sont ignorés.
- Données Yahoo non officielles, sans garantie. Le badge « Différé » est déduit de l'âge des ticks.
- Une seule watchlist, un seul utilisateur. Pas d'e-mail, pas d'indicateurs ni d'alertes RSI/MM/volume (prévus en V2).
- Pas de logos de sociétés : les initiales servent de repli.
