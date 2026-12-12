#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "$APP_DIR"

podman network exists pi-otlp-net || podman network create pi-otlp-net

ENV_ARGS=()
if [ -n "${PI_OTLP_ENV_FILE:-}" ]; then
    ENV_ARGS=(--env-file "$PI_OTLP_ENV_FILE")
elif [ ! -f .env ]; then
    ENV_ARGS=(--env-file profiles/big_pi.env)
fi

if podman compose version &>/dev/null; then
    COMPOSE=(podman compose)
elif command -v podman-compose &>/dev/null; then
    COMPOSE=(podman-compose)
else
    echo "ERROR: neither 'podman compose' nor 'podman-compose' is available." >&2
    exit 1
fi

"${COMPOSE[@]}" "${ENV_ARGS[@]}" --profile full pull || true
"${COMPOSE[@]}" "${ENV_ARGS[@]}" --profile full build
"${COMPOSE[@]}" "${ENV_ARGS[@]}" --profile full down --remove-orphans || true
"${COMPOSE[@]}" "${ENV_ARGS[@]}" --profile full up -d --remove-orphans
