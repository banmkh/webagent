#!/usr/bin/env bash
# Build and (re)start the stack on the server. Run from the repo checkout on the EC2 host:
#   bash deploy/aws/deploy.sh          # build + up + health check
#   bash deploy/aws/deploy.sh --init   # first run: create .env.prod with random secrets
#   sudo NO_BUILD=1 bash deploy/aws/deploy.sh  # image already loaded by push_image.sh (recommended)
#   (pass NO_BUILD as a sudo argument: `NO_BUILD=1 sudo -E` drops it on Ubuntu and the 4 GB host builds)
set -euo pipefail
cd "$(dirname "$0")"
ENV=.env.prod

rand() { openssl rand -base64 48 | tr -dc 'A-Za-z0-9' | head -c "${1:-40}"; }
setkey() {  # setkey KEY VALUE — only when KEY is empty/missing
  if ! grep -q "^$1=." "$ENV" 2>/dev/null; then
    if grep -q "^$1=" "$ENV" 2>/dev/null; then sed -i "s|^$1=.*|$1=$2|" "$ENV"; else echo "$1=$2" >> "$ENV"; fi
  fi
}

if [ "${1:-}" = "--init" ] || [ ! -f "$ENV" ]; then
  [ -f "$ENV" ] || cp .env.prod.example "$ENV"
  chmod 600 "$ENV"
  setkey POSTGRES_PASSWORD "$(rand 32)"
  setkey COPILOT_SERVICE_TOKEN "$(rand 48)"
  setkey DEV_VERIFY_CODE "$(rand 12)"
  setkey COPILOT_VERIFY_PEPPER "$(rand 48)"
  echo "initialised $ENV (secrets generated; OPENROUTER_API_KEY must be set separately)"
fi

grep -q '^OPENROUTER_API_KEY=.' "$ENV" || { echo "OPENROUTER_API_KEY missing in $ENV" >&2; exit 1; }
set -a; . "./$ENV"; set +a

if [ "${NO_BUILD:-0}" != "1" ]; then
  docker compose -f docker-compose.prod.yml --env-file "$ENV" build
fi
docker compose -f docker-compose.prod.yml --env-file "$ENV" up -d --no-build
# SITE_HOST is a bare host (Caddy gets HTTPS for it) or, for a trial on one computer, http://localhost.
case "$SITE_HOST" in http://*|https://*) BASE="$SITE_HOST" ;; *) BASE="https://$SITE_HOST" ;; esac
for i in $(seq 1 90); do
  if curl -fsS -m 5 "$BASE/healthz" >/dev/null 2>&1; then
    echo "healthy: $BASE/healthz"; exit 0
  fi
  sleep 5
done
echo "health check failed" >&2
docker compose -f docker-compose.prod.yml --env-file "$ENV" ps
docker compose -f docker-compose.prod.yml --env-file "$ENV" logs --tail 50 copilot caddy
exit 1
