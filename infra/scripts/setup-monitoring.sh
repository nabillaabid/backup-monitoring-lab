#!/bin/bash
# VPS 1 — Monitoring stack deployment
# Run after setup-vps.sh

set -euo pipefail

echo "=== VPS 1: Monitoring Stack ==="

echo "[1/3] Opening firewall ports..."
firewall-cmd --permanent --add-port=3000/tcp   # Grafana
firewall-cmd --permanent --add-port=9090/tcp   # Prometheus
firewall-cmd --permanent --add-port=9560/tcp   # Veeam Exporter
firewall-cmd --permanent --add-port=9561/tcp   # DD Exporter
firewall-cmd --permanent --add-port=5000/tcp   # Report Service
firewall-cmd --reload

echo "[2/3] Cloning repo..."
cd /opt
if [ ! -d "backup-monitoring-lab" ]; then
    git clone https://github.com/<your-user>/backup-monitoring-lab.git
fi
cd backup-monitoring-lab

echo "[3/3] Deploying..."
if [ ! -f .env ]; then
    cp .env.example .env
    echo ">>> Edit /opt/backup-monitoring-lab/.env then run: docker compose up -d"
else
    docker compose up -d
fi

echo "=== Done ==="
