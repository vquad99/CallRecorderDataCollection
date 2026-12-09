FROM node:26.14.0-alpine@sha256:454d0b047f8c94058fee4e5c4c05c6ff84eb61989321c334cbb6f343f295a9eb AS build
ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.28.3-alpine@sha256:a8b39bd9cf0f83869a2162827a0caf6137ddf759d50a171451b335cecc87d236
# Origin(s) recordings may play from (Content-Security-Policy media-src); Wasabi by default.
ENV MEDIA_ORIGINS="https://*.wasabisys.com"
# Where the backend answers, host:port (the compose service by default; on Render the private
# service address, render.yaml).
ENV BACKEND_HOSTPORT="backend:8000"
# Who may tell nginx the visitor's address, and in which header (render.yaml sets both for Render).
ENV REAL_IP_FROM="127.0.0.1/32" REAL_IP_HEADER="X-Real-IP"
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /src/dist /usr/share/nginx/html
EXPOSE 8080
