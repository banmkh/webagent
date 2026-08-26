#!/usr/bin/env bash
# set_llm_endpoint.sh — repoint the copilot container's LLM backend in one shot.
#
# Rewrites COPILOT_LLM_BASE_URL (and optionally COPILOT_MODEL) in .env — the single
# source of truth; docker-compose.yml interpolates them — then recreates the copilot
# container and verifies the new value landed. Made for ephemeral endpoints (trycloudflare tunnels rotate
# their hostname on every restart).
#
# Usage:
#   scripts/set_llm_endpoint.sh <base-url> [model]
#   scripts/set_llm_endpoint.sh --show                # print current values
#
# <base-url> may omit the /v1 suffix — it is appended automatically.
# Pass --force before the URL to skip the reachability probe.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$REPO_ROOT/.env"

current() { grep -E '^COPILOT_(LLM_BASE_URL|MODEL)=' "$ENV_FILE"; }

if [ "${1:-}" = "--show" ]; then
  current
  docker exec helpdesk-copilot-1 printenv COPILOT_LLM_BASE_URL 2>/dev/null \
    | sed 's/^/container: /' || echo "container: not running"
  exit 0
fi

FORCE=0
if [ "${1:-}" = "--force" ]; then FORCE=1; shift; fi
URL="${1:?usage: set_llm_endpoint.sh [--force] <base-url> [model] | --show}"
MODEL="${2:-}"

# Normalize: strip trailing slashes, ensure a single /v1 suffix.
while [ "${URL%/}" != "$URL" ]; do URL="${URL%/}"; done
case "$URL" in */v1) ;; *) URL="$URL/v1" ;; esac

echo "old:"; current | sed 's/^/  /'

if [ "$FORCE" -ne 1 ]; then
  if ! curl -sS -m 10 -o /dev/null -w '' "$URL/models"; then
    echo "ERROR: $URL/models unreachable — endpoint not changed (use --force to override)." >&2
    exit 1
  fi
  echo "probe: $URL/models OK"
fi

python3 - "$ENV_FILE" "$URL" "$MODEL" <<'PY'
import re, sys
path, url, model = sys.argv[1], sys.argv[2], sys.argv[3]
text = open(path, encoding="utf-8").read()
# Exactly one active (uncommented) KEY=... line per key; commented examples are left alone.
text, n = re.subn(r'^COPILOT_LLM_BASE_URL=.*$', f'COPILOT_LLM_BASE_URL={url}',
                  text, count=1, flags=re.M)
if n != 1:
    sys.exit("COPILOT_LLM_BASE_URL= line not found in .env")
if model:
    text, n = re.subn(r'^COPILOT_MODEL=.*$', f'COPILOT_MODEL={model}',
                      text, count=1, flags=re.M)
    if n != 1:
        sys.exit("COPILOT_MODEL= line not found in .env")
open(path, "w", encoding="utf-8").write(text)
PY

( cd "$REPO_ROOT" && docker compose up -d copilot ) || exit 1

for _ in $(seq 1 15); do
  LIVE=$(docker exec helpdesk-copilot-1 printenv COPILOT_LLM_BASE_URL 2>/dev/null) && break
  sleep 1
done
echo "new:"; current | sed 's/^/  /'
if [ "${LIVE:-}" = "$URL" ]; then
  echo "container picked up: $LIVE"
else
  echo "WARN: container env is '${LIVE:-<unreadable>}' — expected '$URL'" >&2
  exit 1
fi
