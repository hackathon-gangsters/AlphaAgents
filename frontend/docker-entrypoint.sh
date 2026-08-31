#!/bin/sh
set -eu

# Render the nginx config, substituting ONLY our runtime proxy variables so
# nginx's own runtime variables ($host, $remote_addr, $http_upgrade, ...) are
# left untouched. Defaults keep Docker Compose (service-name) behavior working.
: "${RUNTIME_URL:=http://runtime-api:8100}"
# Shared secret sent to the runtime VM (empty for local Compose, which has no
# Caddy gate in front of runtime-api).
: "${RUNTIME_SECRET:=}"

# Derive the upstream host (strip scheme + any path) for the proxy Host header.
RUNTIME_HOST=$(printf '%s' "$RUNTIME_URL" | sed -E 's#^[a-zA-Z]+://##; s#/.*$##')

export RUNTIME_URL RUNTIME_SECRET RUNTIME_HOST

envsubst '${RUNTIME_URL} ${RUNTIME_SECRET} ${RUNTIME_HOST}' \
  < /etc/nginx/nginx.conf.template \
  > /etc/nginx/conf.d/default.conf

exec nginx -g 'daemon off;'
