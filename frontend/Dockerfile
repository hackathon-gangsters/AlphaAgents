# ---------- build stage ----------
FROM node:22-alpine AS builder

WORKDIR /app

COPY package.json package-lock.json* ./
RUN npm ci

COPY . .

# The legacy alpha_agents API is gone. Keep the prototype workspace on its
# mock adapter while the admin/product runtime pages use VITE_RUNTIME_API_URL.
ARG VITE_USE_MOCK_API="true"
ENV VITE_USE_MOCK_API=$VITE_USE_MOCK_API

# Same-origin path to the agent runtime API (proxied by nginx to runtime-api).
ARG VITE_RUNTIME_API_URL="/runtime"
ENV VITE_RUNTIME_API_URL=$VITE_RUNTIME_API_URL

RUN npm run build

# ---------- runtime stage ----------
FROM nginx:alpine

# envsubst ships with nginx:alpine (gettext). The runtime proxy target is
# rendered at container start from RUNTIME_URL (see docker-entrypoint.sh).
COPY nginx.conf.template /etc/nginx/nginx.conf.template
COPY docker-entrypoint.sh /docker-entrypoint-custom.sh
RUN chmod +x /docker-entrypoint-custom.sh
COPY --from=builder /app/dist /usr/share/nginx/html

# Compose default; Cloud Run overrides this with the runtime VM URL.
ENV RUNTIME_URL=http://runtime-api:8100

EXPOSE 80

ENTRYPOINT ["/docker-entrypoint-custom.sh"]
