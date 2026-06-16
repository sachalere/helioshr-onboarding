#!/usr/bin/env sh
# Build (only if the image is missing) and run the HeliosHR onboarding stack.
# Cross-platform companion to run.ps1 (Windows).
#
# Usage: ./run.sh [up|down|rebuild|logs|status|demo]
#   up       (default) ensure .env + image, start, wait for health
#   rebuild  force a clean rebuild and recreate
#   down     stop and remove containers
#   logs     follow API logs
#   status   show container status
#   demo     run a sample onboarding via the in-container CLI
set -eu

IMAGE="helios-onboarding:latest"
SERVICE="api"

# Resolve repo dir (this script's location) so it works from anywhere.
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"

# Pick Docker Compose v2 ("docker compose") or legacy ("docker-compose").
if docker compose version >/dev/null 2>&1; then
  DC="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
  DC="docker-compose"
else
  echo "ERROR: Docker Compose not found. Install Docker Desktop / Docker Engine." >&2
  exit 1
fi

ensure_env() {
  if [ ! -f .env ]; then
    echo "==> Creating .env from .env.example (dry-run defaults; no real creds needed)"
    cp .env.example .env
  fi
}

ensure_image() {
  if docker image inspect "$IMAGE" >/dev/null 2>&1; then
    echo "==> Image $IMAGE found - skipping build."
  else
    echo "==> Image $IMAGE not found - building..."
    $DC build
  fi
}

wait_healthy() {
  cid="$($DC ps -q "$SERVICE" 2>/dev/null || true)"
  if [ -z "$cid" ]; then
    echo "ERROR: $SERVICE container is not running." >&2
    return 1
  fi
  printf "==> Waiting for API health"
  i=0
  while [ "$i" -lt 40 ]; do
    st="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$cid" 2>/dev/null || echo none)"
    if [ "$st" = "healthy" ]; then echo " - healthy"; return 0; fi
    if [ "$st" = "none" ]; then echo " - (no healthcheck defined) assuming started"; return 0; fi
    printf "."
    sleep 1
    i=$((i + 1))
  done
  echo " - timed out. Check logs: $DC logs $SERVICE" >&2
  return 1
}

info() {
  cat <<EOF

HeliosHR onboarding API is up:  http://localhost:8080
  health:  curl http://localhost:8080/healthz
  demo:    ./run.sh demo
  logs:    ./run.sh logs
  stop:    ./run.sh down
EOF
}

cmd="${1:-up}"
case "$cmd" in
  up)      ensure_env; ensure_image; $DC up -d; wait_healthy; info ;;
  rebuild) ensure_env; $DC build --no-cache; $DC up -d --force-recreate; wait_healthy; info ;;
  down)    $DC down ;;
  logs)    $DC logs -f "$SERVICE" ;;
  status)  $DC ps ;;
  demo)    echo "==> Running sample onboarding (in-container CLI)"
           $DC exec -T "$SERVICE" python -m onboarding.cli run examples/workday_event.json ;;
  *)       echo "Usage: $0 [up|down|rebuild|logs|status|demo]" >&2; exit 1 ;;
esac
