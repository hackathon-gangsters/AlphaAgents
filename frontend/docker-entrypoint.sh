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

export BACKEND_URL RUNTIME_URL RUNTIME_SECRET

envsubst '${BACKEND_URL} ${RUNTIME_URL} ${RUNTIME_SECRET}' \
  < /etc/nginx/nginx.conf.template \
  > /etc/nginx/conf.d/default.conf

exec nginx -g 'daemon off;'
