#!/usr/bin/env bash
# Crée ~/Downloads/StockWatch-windows.zip à copier sur le PC Windows (dossier conseillé : C:\StockWatch).
# Inclut une copie des données locales (watchlist, alertes, mot de passe) dans initial-data/,
# utilisée seulement à la première installation.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUT=$(mktemp -d)/StockWatch
mkdir -p "$OUT/backend" "$OUT/frontend" "$OUT/initial-data"
(cd "$ROOT/frontend" && npm run build >/dev/null)
cp -R "$ROOT/frontend/dist" "$OUT/frontend/dist"
cp -R "$ROOT/backend/app" "$ROOT/backend/pyproject.toml" "$ROOT/backend/uv.lock" "$ROOT/backend/.python-version" "$OUT/backend/" 2>/dev/null || true
find "$OUT/backend" -name __pycache__ -prune -exec rm -rf {} +
# Identifiant de version, visible sur /healthz : permet de vérifier que le PC exécute bien ce paquet.
echo "$(date +%Y%m%d-%H%M)-$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo local)" > "$OUT/backend/app/VERSION"
cp "$ROOT"/deploy/windows/{install.ps1,run.cmd,INSTALLER.cmd,update-stockwatch.ps1} "$OUT/"
if [ -f "$ROOT/backend/data/stockwatch.db" ]; then
  sqlite3 "$ROOT/backend/data/stockwatch.db" ".backup '$OUT/initial-data/stockwatch.db'"
  cp "$ROOT/backend/data/vapid_private.pem" "$OUT/initial-data/" 2>/dev/null || true
fi
[ -f "$ROOT/backend/.env" ] && grep -E '^SW_PASSWORD=' "$ROOT/backend/.env" > "$OUT/initial-data/.env" || true
rm -f ~/Downloads/StockWatch-windows.zip
(cd "$(dirname "$OUT")" && zip -qr ~/Downloads/StockWatch-windows.zip StockWatch)
echo "✓ ~/Downloads/StockWatch-windows.zip ($(du -h ~/Downloads/StockWatch-windows.zip | cut -f1))"
