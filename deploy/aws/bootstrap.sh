#!/usr/bin/env bash
# One-time (idempotent) host setup for the WebAgent server on Ubuntu 24.04/26.04.
# Run on the EC2 host as the default sudo user: bash bootstrap.sh
set -euo pipefail

sudo apt-get update -y
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y ca-certificates curl git ufw unattended-upgrades

# Docker Engine + compose plugin: Docker's apt repo when it supports this release, else Ubuntu's packages.
if ! command -v docker >/dev/null 2>&1; then
  . /etc/os-release
  if curl -fsS "https://download.docker.com/linux/ubuntu/dists/${VERSION_CODENAME}/Release" >/dev/null 2>&1; then
    sudo install -m 0755 -d /etc/apt/keyrings
    sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
      | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
    sudo apt-get update -y
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  else
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io docker-compose-v2 docker-buildx || \
      sudo DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io docker-compose-plugin
  fi
fi
sudo usermod -aG docker "$USER" || true
sudo systemctl enable --now docker

# 2 GB swap: the image build (pip + ONNX model) and Postgres share 4 GB RAM.
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  grep -q /swapfile /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

# Host firewall mirrors the security group: SSH + HTTP + HTTPS only.
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable

# Block containers from the instance metadata service (defence in depth on top of IMDSv2 hop limit 1).
sudo iptables -C DOCKER-USER -d 169.254.169.254/32 -j REJECT 2>/dev/null || \
  sudo iptables -I DOCKER-USER -d 169.254.169.254/32 -j REJECT 2>/dev/null || true

sudo dpkg-reconfigure -f noninteractive unattended-upgrades || true
echo "bootstrap done: $(docker --version 2>/dev/null) / $(docker compose version 2>/dev/null)"
