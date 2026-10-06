#!/usr/bin/env bash
# Déploie StockWatch sur la VM : ./deploy/deploy.sh <IP> [clé_ssh] [utilisateur]
# Premier déploiement : crée deploy/.env sur le serveur (mot de passe repris de backend/.env)
# et copie les données locales (watchlist, alertes). Les suivants ne touchent pas aux données.
set -euo pipefail
IP=${1:?Usage: deploy.sh <IP> [clé_ssh] [utilisateur]}
KEY=${2:-$HOME/.ssh/id_ed25519}
USER_=${3:-ubuntu}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
DOMAIN="$(echo "$IP" | tr . -).sslip.io"
SSH="ssh -i $KEY -o StrictHostKeyChecking=accept-new $USER_@$IP"
REMOTE=stockwatch

echo "→ Build du front"
(cd "$ROOT/frontend" && npm ci --silent && npm run build >/dev/null)

echo "→ Envoi du code vers $IP"
$SSH "mkdir -p $REMOTE/deploy/data"
rsync -az --delete -e "ssh -i $KEY" \
  --exclude node_modules --exclude .venv --exclude __pycache__ --exclude 'backend/data' --exclude 'backend/.env' \
  --exclude 'deploy/.env' --exclude 'deploy/data' --exclude .git \
  "$ROOT/" "$USER_@$IP:$REMOTE/"

if ! $SSH "test -f $REMOTE/deploy/.env"; then
  echo "→ Premier déploiement : configuration et données"
  PW=$(grep '^SW_PASSWORD=' "$ROOT/backend/.env" 2>/dev/null | cut -d= -f2-)
  [ -n "$PW" ] || PW=$(python3 -c "import secrets;print(secrets.token_urlsafe(9))")
  $SSH "umask 077 && cat > $REMOTE/deploy/.env" <<ENV
DOMAIN=$DOMAIN
SW_PASSWORD=$PW
SW_PUBLIC_URL=https://$DOMAIN
SW_CORS_ORIGINS=["https://$DOMAIN"]
ENV
  if [ -d "$ROOT/backend/data" ]; then
    sqlite3 "$ROOT/backend/data/stockwatch.db" ".backup '/tmp/sw-backup.db'" 2>/dev/null && \
      rsync -az -e "ssh -i $KEY" /tmp/sw-backup.db "$USER_@$IP:$REMOTE/deploy/data/stockwatch.db" && rm -f /tmp/sw-backup.db
    rsync -az -e "ssh -i $KEY" "$ROOT/backend/data/vapid_private.pem" "$USER_@$IP:$REMOTE/deploy/data/" 2>/dev/null || true
  fi
fi

echo "→ Installation et démarrage sur le serveur"
$SSH "bash $REMOTE/deploy/server-setup.sh"
$SSH "cd $REMOTE/deploy && sudo docker compose up -d --build --remove-orphans && sudo docker image prune -f >/dev/null"

echo "→ Vérification"
for i in $(seq 1 30); do
  if curl -fsS "https://$DOMAIN/healthz" >/dev/null 2>&1; then
    echo "✓ StockWatch en ligne : https://$DOMAIN"
    exit 0
  fi
  sleep 4
done
echo "✗ Pas de réponse sur https://$DOMAIN — vérifie les règles d'entrée 80/443 dans Oracle (Security List)."
echo "  Logs : $SSH 'cd $REMOTE/deploy && sudo docker compose logs --tail 50'"
exit 1
