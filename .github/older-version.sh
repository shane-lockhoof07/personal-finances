#!/usr/bin/env bash
#
# The previous release must run on a database that this one has changed: that
# is how a failed update goes back.
#
#   older-version.sh NAME=OLD_IMAGE... -- NAME=NEW_IMAGE...
#
# The old version makes a database with the demo household, the new one takes
# it over, then the old one has to start on it again, sign someone in, open the
# pages' data and save a change. (The report job uses the same database through
# the API's own code.)
set -euo pipefail

old="" new="" side=old
for arg in "$@"; do
    case "$arg" in
        --) side=new ;;
        finances-api=*) printf -v "$side" %s "${arg#*=}" ;;
    esac
done
[[ -n "$old" && -n "$new" ]] || { echo "usage: older-version.sh finances-api=OLD -- finances-api=NEW" >&2; exit 1; }
id="finances-older-version-$$"
port="${PORT:-18099}"
url="http://127.0.0.1:$port"
jar="$(mktemp)"
trap 'docker rm -f "$id" "$id-db" >/dev/null 2>&1; docker network rm "$id" >/dev/null 2>&1; rm -f "$jar"' EXIT
docker network create "$id" >/dev/null
docker run -d --name "$id-db" --network "$id" -e POSTGRES_USER=finances -e POSTGRES_PASSWORD=check \
    "${POSTGRES_IMAGE:-postgres:17-alpine}" >/dev/null

fail() { echo "::error::$1" >&2; docker logs "$id" 2>&1 | tail -n 60 >&2; return 1; }

call() { curl -fsS -b "$jar" -H "X-Requested-With: fetch" -H "Content-Type: application/json" "$@"; }

# try IMAGE DEMO: run it on the database and use it. Demo mode makes the sample
# data afresh, so only the first run has it on.
try() {
    local path month key="check $RANDOM"
    month="$(date -u +%B/%Y)"
    docker rm -f "$id" >/dev/null 2>&1 || true
    docker run -d --name "$id" --network "$id" -p "127.0.0.1:$port:8000" --tmpfs /data \
        -e DATABASE_URL="postgresql://finances:check@$id-db:5432/finances" \
        -e DEMO="$2" -e DEMO_PASSWORD=try-the-demo -e COOKIE_SECURE=false -e HOME=/tmp \
        -e IMPORTS_DIR=/tmp/imports -e BACKUP_DIR=/tmp/backups "$1" >/dev/null
    curl -fsS --retry 60 --retry-delay 1 --retry-all-errors "$url/health" >/dev/null 2>&1 ||
        { fail "$1 doesn't start on this database"; return 1; }
    call -o /dev/null -c "$jar" -d '{"username":"jordan","password":"try-the-demo"}' "$url/auth/login" ||
        { fail "$1 can't sign in with this database"; return 1; }
    for path in admin/users admin/audit admin/ai ai/usage admin/simplefin backup/list settings \
        transactions transactions/uncategorized categories budget income investments balance-sheet \
        moneyschedule moneyschedule/recurring moneytransfers rent networth networth/accounts \
        networth/stockvesting networth/forecast spending/thismonth spending/yeartodate \
        spending/yeartodate/fiftythirtytwenty "reports/monthly/$month"; do
        call -o /dev/null "$url/$path" || { fail "$1 fails on $path with this database"; return 1; }
    done
    [[ "$(call -d "{\"key\":\"$key\",\"value\":5,\"item_type\":\"Wants\"}" "$url/budget/add")" == *"${key^}"* ]] ||
        { fail "$1 can't save with this database"; return 1; }
    echo "ok: $1"
}
try "$old" true
try "$new" false
try "$old" false
