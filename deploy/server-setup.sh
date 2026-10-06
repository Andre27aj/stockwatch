#!/usr/bin/env bash
# Exécuté sur la VM (Ubuntu) par deploy.sh : installe Docker et ouvre les ports 80/443.
set -euo pipefail
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
fi
# Les images Ubuntu d'Oracle bloquent tout sauf SSH dans iptables : on autorise HTTP/HTTPS.
for port in 80 443; do
  if ! sudo iptables -C INPUT -p tcp --dport $port -j ACCEPT 2>/dev/null; then
    sudo iptables -I INPUT 1 -p tcp --dport $port -j ACCEPT
  fi
done
if command -v netfilter-persistent >/dev/null; then sudo netfilter-persistent save; fi
# Petite VM (1 Go de RAM) : un peu de swap évite les plantages au build.
if [ ! -f /swapfile ] && [ "$(free -m | awk '/Mem:/{print $2}')" -lt 2000 ]; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi
