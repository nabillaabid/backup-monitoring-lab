#!/bin/bash
# Base setup for all VPS — Rocky Linux 9
# Run once after provisioning, then use the role-specific script.

set -euo pipefail

echo "=== VPS Base Setup ==="

echo "[1/5] Updating system..."
dnf update -y
dnf install -y epel-release

echo "[2/5] Installing tools..."
dnf install -y \
    vim curl wget git htop tmux \
    firewalld python3 python3-pip \
    tar unzip

echo "[3/5] Installing Docker..."
dnf config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo
dnf install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
systemctl enable --now docker

echo "[4/5] Configuring firewall..."
systemctl enable --now firewalld
firewall-cmd --permanent --add-service=ssh

echo "[5/5] Hardening SSH..."
sed -i 's/^#\?PermitRootLogin.*/PermitRootLogin prohibit-password/' /etc/ssh/sshd_config
systemctl restart sshd

echo "=== Base setup done. Run the role-specific script next. ==="
