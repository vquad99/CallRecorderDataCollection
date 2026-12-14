#!/usr/bin/env bash
# Emails the server's own failures (D-204). The ccp-alerts timer runs it every 5 minutes as ccp.
# Every new line of OPS_LOG (/var/log/ccp/operations.log) that says FAILED (a deploy, the daily
# backup, the weekly file check, the monthly restore test) or that a push was not deployed because
# CI failed goes to ALERT_EMAIL in one message, through the app (python -m app.cli alert-send).
# The live server has no CloudWatch agent, so before this such a line reached nobody.
#
# Each line is sent once: the position reached is kept in .state/alerts-offset and moves on only
# after the message went out, so a send that failed is tried again 5 minutes later. The first run
# starts at the end of the log (nothing old is sent). A shorter log (rotated) is read from the top.
set -euo pipefail

AWS_DIR="$(cd "$(dirname "$0")" && pwd)"
STATE="$AWS_DIR/.state"
LOG="${OPS_LOG:?set OPS_LOG to the operations log}"
compose() { bash "$AWS_DIR/compose.sh" "$@"; }

# The app in the running api container; if that is down, in a container of its own.
send() {
  printf '%s\n' "$2" | compose exec -T api python -m app.cli alert-send --subject "$1" \
    || printf '%s\n' "$2" | compose run --rm --no-deps -T api python -m app.cli alert-send --subject "$1"
}

mkdir -p "$STATE"
[ -f "$LOG" ] || exit 0
size="$(stat -c %s "$LOG")"
if [ ! -f "$STATE/alerts-offset" ]; then
  echo "$size" > "$STATE/alerts-offset"
  echo "alerts: watching $LOG from now on"
  exit 0
fi
offset="$(cat "$STATE/alerts-offset")"
case "$offset" in '' | *[!0-9]*) offset=0 ;; esac
[ "$size" -ge "$offset" ] || offset=0
[ "$size" -gt "$offset" ] || exit 0

lines="$(tail -c +"$((offset + 1))" "$LOG" | head -c "$((size - offset))" \
  | grep -E 'FAILED|not deployed: CI failed' || true)"
if [ -n "$lines" ]; then
  count="$(printf '%s\n' "$lines" | wc -l)"
  if [ "$count" = 1 ]; then subject="The server reported a problem"; else subject="The server reported $count problems"; fi
  if ! send "$subject" "$lines"; then
    echo "alerts: the email could not be sent; trying again at the next run" >&2
    exit 1
  fi
  echo "alerts: emailed $count line(s)"
fi
echo "$size" > "$STATE/alerts-offset"
