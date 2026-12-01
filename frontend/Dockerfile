# Static SPA build served by nginx. The proxy config (api, /ws) is mounted
# by the compose file of whichever backend runs it; this image carries only
# the built files.
FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
