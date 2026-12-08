#!/bin/sh
set -eu
export PORT="${PORT:-80}"
BACKEND_URL="${BACKEND_URL:-http://backend:8000}"
export BACKEND_URL="${BACKEND_URL%/}"
export NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
exec /docker-entrypoint.sh "$@"
