#!/usr/bin/env bash
# Redeploy the latest main. Run from anywhere: bash deploy/update.sh
set -euo pipefail
cd "$(dirname "$0")/.."

git pull --ff-only
docker compose up -d --build
docker image prune -f
docker compose ps