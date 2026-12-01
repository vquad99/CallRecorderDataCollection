#!/usr/bin/env bash
# The weekly check of the stored files on the AWS server (D-132; OPERATIONS_RUNBOOK.md 3.2). As
# the ccp user:
#   deploy/aws/verify_assets.sh    every file the database knows is in the bucket with the right
#                                  size and SHA-256 label; DEEP (5) are downloaded and hashed again
# The ccp-verify timer runs it weekly. A problem writes "verify-assets: FAILED ..." to OPS_LOG
# (/var/log/ccp/operations.log), on which CloudWatch alarms; journalctl -u ccp-verify lists the
# files. It waits for a running deploy (a deploy would cut it off); before the first, it does
# nothing.
set -euo pipefail

AWS_DIR="$(cd "$(dirname "$0")" && pwd)"
compose() { bash "$AWS_DIR/compose.sh" "$@"; }
DEEP="${DEEP:-5}"

say() {
  echo "verify-assets: $*"
  if [ -n "${OPS_LOG:-}" ]; then echo "$(date -u +%FT%TZ) verify-assets: $*" >> "$OPS_LOG" || true; fi
}

[ -f "$AWS_DIR/.state/live" ] || { echo "verify-assets: nothing deployed yet"; exit 0; }
exec 9>"$AWS_DIR/.state/deploy.lock"
flock -w 3600 9 || { say "FAILED: a deploy, copy or restore held the lock for an hour"; exit 1; }
trap 'say "FAILED: stopped before the end (time limit or shutdown)"; exit 1' TERM INT

if out="$(compose exec -T api python -m app.cli verify-assets --deep "$DEEP" 2>&1)"; then
  status=0
else
  status=$?
fi
printf '%s\n' "$out"
summary="$(printf '%s\n' "$out" | sed -n 's/^verify-assets: //p' | tail -n 1)"
if [ "$status" != 0 ]; then
  say "FAILED (exit $status): ${summary:-no result}; journalctl -u ccp-verify has the details"
  exit 1
fi
say "${summary:-done}"
