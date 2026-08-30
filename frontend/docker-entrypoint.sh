#!/bin/sh
set -eu

# Render the nginx config, substituting ONLY our two proxy-target variables so
# nginx's own runtime variables ($host, $remote_addr, $http_upgrade, ...) are
# left untouched. Defaults keep Docker Compose (service-name) behavior working.
: "${BACKEND_URL:=http://backend:8000}"
: "${RUNTIME_URL:=http://runtime-api:8100}"
# Shared secret sent to the runtime VM (empty for local Compose, which has no
# Caddy gate in front of runtime-api).
: "${RUNTIME_SECRET:=}"

# Derive the upstream host (strip scheme + any path) for the proxy Host header.
BACKEND_HOST=$(printf '%s' "$BACKEND_URL" | sed -E 's#^[a-zA-Z]+://##; s#/.*$##')
RUNTIME_HOST=$(printf '%s' "$RUNTIME_URL" | sed -E 's#^[a-zA-Z]+://##; s#/.*$##')

export BACKEND_URL RUNTIME_URL RUNTIME_SECRET BACKEND_HOST RUNTIME_HOST

envsubst '${BACKEND_URL} ${RUNTIME_URL} ${RUNTIME_SECRET} ${BACKEND_HOST} ${RUNTIME_HOST}' \
  < /etc/nginx/nginx.conf.template \
  > /etc/nginx/conf.d/default.conf

exec nginx -g 'daemon off;'
