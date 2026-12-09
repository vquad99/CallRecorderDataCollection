#!/usr/bin/env bash
# Docker Compose for the AWS server, with the right files (D-132). Always the base file, plus
#   docker-compose.localdb.yml  when DB_HOST is empty in .env (a stand-in database: CI and trials)
#   docker-compose.awslogs.yml  when AWS_LOG_GROUP is set in .env (container logs to CloudWatch)
# and IMAGE_TAG set to the images now live (deploy.sh passes its own), and Caddy's file. As the
# ccp user:
#   deploy/aws/compose.sh ps
#   deploy/aws/compose.sh logs -f --tail 100 api worker exports-worker
#   deploy/aws/compose.sh exec api python -m app.cli verify-assets
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
setting() { sed -n "s/^$1=//p" "$here/.env" 2>/dev/null | tail -n 1; }

files=(-f "$here/docker-compose.yml")
[ -n "$(setting DB_HOST)" ] || files+=(-f "$here/docker-compose.localdb.yml")
[ -z "$(setting AWS_LOG_GROUP)" ] || files+=(-f "$here/docker-compose.awslogs.yml")
if [ -z "${IMAGE_TAG:-}" ]; then
  IMAGE_TAG="$(cat "$here/.state/live" 2>/dev/null || echo latest)"
fi
export IMAGE_TAG

# Caddy's file (D-191): CADDYFILE in .env, Caddyfile unless it names Caddyfile.cloudflare. The
# fingerprint of that file and of certs/ goes on Caddy's container, so Compose starts Caddy again
# when either changes (Caddy reads them only when it starts).
CADDYFILE="$(setting CADDYFILE)"
CADDYFILE="${CADDYFILE:-Caddyfile}"
if [ ! -f "$here/$CADDYFILE" ]; then
  echo "compose.sh: CADDYFILE=$CADDYFILE in .env is not a file in deploy/aws" >&2
  exit 1
fi
CADDY_FILES_SHA="$({ cat "$here/$CADDYFILE"; cat "$here"/certs/* 2>/dev/null || true; } | sha256sum | cut -c1-16)"
export CADDYFILE CADDY_FILES_SHA
exec docker compose --project-directory "$here" "${files[@]}" "$@"
