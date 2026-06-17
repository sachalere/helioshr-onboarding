#!/usr/bin/env sh
# Start the HeliosHR onboarding stack. Builds the image first if it doesn't exist yet.
# Companion: stop.sh (and start.ps1 / stop.ps1 for Windows).
set -eu

IMAGE="helios-onboarding:latest"
SERVICE="api"

cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"

if docker compose version >/dev/null 2>&1; then
  DC="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
  DC="docker-compose"
else
  echo "ERROR: Docker Compose not found. Install Docker Desktop / Docker Engine." >&2
  exit 1
fi

if [ ! -f .env ]; then
  echo "==> Creating .env from .env.example (dry-run defaults; no real creds needed)"
  cp .env.example .env
fi

if docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "==> Image $IMAGE found - skipping build."
else
  echo "==> Image $IMAGE not found - building..."
  $DC build
fi

echo "==> Starting stack..."
$DC up -d

cid="$($DC ps -q "$SERVICE" 2>/dev/null || true)"
if [ -z "$cid" ]; then
  echo "ERROR: $SERVICE container failed to start." >&2
  exit 1
fi

printf "==> Waiting for API health"
i=0
while [ "$i" -lt 40 ]; do
  st="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$cid" 2>/dev/null || echo none)"
  if [ "$st" = "healthy" ]; then echo " - healthy"; break; fi
  if [ "$st" = "none" ]; then echo " - (no healthcheck defined) assuming started"; break; fi
  printf "."
  sleep 1
  i=$((i + 1))
  if [ "$i" -eq 40 ]; then echo " - timed out. Check: $DC logs $SERVICE" >&2; fi
done

cat <<EOF

HeliosHR onboarding API is up:
  Dashboard:  http://localhost:8080/
  Health:     curl http://localhost:8080/healthz
  Stop with:  ./stop.sh
EOF
