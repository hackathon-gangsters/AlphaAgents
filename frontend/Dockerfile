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

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
