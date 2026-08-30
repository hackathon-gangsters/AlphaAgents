# ---------- build stage ----------
FROM node:22-alpine AS builder

WORKDIR /app

COPY package.json package-lock.json* ./
RUN npm ci

COPY . .

ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL

# Same-origin path to the agent runtime API (proxied by nginx to runtime-api).
ARG VITE_RUNTIME_API_URL="/runtime"
ENV VITE_RUNTIME_API_URL=$VITE_RUNTIME_API_URL

RUN npm run build

# ---------- runtime stage ----------
FROM nginx:alpine

# envsubst ships with nginx:alpine (gettext). Proxy targets are rendered at
# container start from BACKEND_URL / RUNTIME_URL (see docker-entrypoint.sh).
COPY nginx.conf.template /etc/nginx/nginx.conf.template
COPY docker-entrypoint.sh /docker-entrypoint-custom.sh
RUN chmod +x /docker-entrypoint-custom.sh
COPY --from=builder /app/dist /usr/share/nginx/html

# Compose defaults; Cloud Run overrides these with the backend/runtime URLs.
ENV BACKEND_URL=http://backend:8000
ENV RUNTIME_URL=http://runtime-api:8100

EXPOSE 80

ENTRYPOINT ["/docker-entrypoint-custom.sh"]
