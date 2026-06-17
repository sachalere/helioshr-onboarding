#!/usr/bin/env sh
# Stop the HeliosHR onboarding stack (containers + network). Volumes/data are kept.
# Companion: start.sh.
set -eu

cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"

if docker compose version >/dev/null 2>&1; then
  DC="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
  DC="docker-compose"
else
  echo "ERROR: Docker Compose not found." >&2
  exit 1
fi

echo "==> Stopping stack..."
$DC down
echo "==> Stopped. (state/audit under ./data are preserved; rerun ./start.sh to resume)"
