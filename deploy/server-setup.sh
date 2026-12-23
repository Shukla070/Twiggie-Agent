#!/bin/bash
# Prepares a new Ubuntu 24.04 server. Paste this into "User data" when you launch it on EC2.
set -euo pipefail

# Building the page and the packages needs more memory for a moment than a small server has.
if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo "/swapfile none swap sw 0 0" >> /etc/fstab
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y git docker.io docker-buildx docker-compose-v2
systemctl enable --now docker

[ -d /srv/twiggy ] || git clone https://github.com/Shukla070/Twiggie-Agent.git /srv/twiggy
