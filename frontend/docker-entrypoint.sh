#!/bin/sh
set -eu
export PORT="${PORT:-80}"
export BACKEND_URL="${BACKEND_URL:-http://backend:8000}"
exec /docker-entrypoint.sh "$@"
