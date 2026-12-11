FROM node:22.23.4-alpine@sha256:0e1754758c2df4cfa3e68d59e2e1b7374bb7fd9ea6328eaaacf15cc934af8202 AS build
ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.31.0-alpine@sha256:2f07d83bf561b506400dc183b1b2003803e39efbd22451f848adaba14d28c7c7
# Origin(s) recordings may play from (Content-Security-Policy media-src); Wasabi by default.
ENV MEDIA_ORIGINS="https://*.wasabisys.com"
# Where the backend answers, host:port (the compose service by default; on Render the private
# service address, render.yaml).
ENV BACKEND_HOSTPORT="backend:8000"
# Who may tell nginx the visitor's address, and in which header (render.yaml sets both for Render).
ENV REAL_IP_FROM="127.0.0.1/32" REAL_IP_HEADER="X-Real-IP"
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /src/dist /usr/share/nginx/html
# nginx runs as the nginx user from the start, never as root (D-202): it listens on 8080, the
# start-up scripts write the filled-in config to conf.d, and nginx keeps its temp files in
# /var/cache/nginx and its pid file in /tmp. No `user` line: that is only for a root master.
RUN chown -R nginx:nginx /var/cache/nginx /etc/nginx/conf.d \
 && sed -i -e '/^user /d' -e 's#^pid .*#pid /tmp/nginx.pid;#' /etc/nginx/nginx.conf \
 && grep -q '^pid /tmp/nginx.pid;' /etc/nginx/nginx.conf
USER nginx
EXPOSE 8080
