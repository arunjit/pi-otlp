#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "$APP_DIR"

podman network exists pi-otlp-net || podman network create pi-otlp-net

if podman compose version &>/dev/null; then
    podman compose --profile full up -d --remove-orphans
elif command -v podman-compose &>/dev/null; then
    podman-compose --profile full up -d --remove-orphans
else
    echo "ERROR: neither 'podman compose' nor 'podman-compose' is available." >&2
    exit 1
fi
