#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
root="$(pwd)"
if [[ -n "${PAO_PG_BIN:-}" ]]; then
  pgbin="$PAO_PG_BIN"
elif command -v pg_config >/dev/null; then
  pgbin="$(pg_config --bindir)"
else
  pgbin="$(brew --prefix postgresql@17)/bin"
fi
dir="$root/.local/postgres"
socket="$root/.local"
port=55439
mkdir -p "$socket"
chmod 700 "$socket"
case "${1:-start}" in
 start)
  if [[ ! -f "$dir/PG_VERSION" ]]; then "$pgbin/initdb" --no-locale --encoding=UTF8 -A trust -D "$dir" >/dev/null; fi
  if ! "$pgbin/pg_ctl" -D "$dir" status >/dev/null; then
    "$pgbin/pg_ctl" -D "$dir" -l "$socket/postgres.log" -o "-c listen_addresses='' -p $port -k '$socket'" -w start
  fi
  if ! "$pgbin/psql" -h "$socket" -p "$port" -d postgres -Atqc 'select datname from pg_database' | grep -qx pao; then "$pgbin/createdb" -h "$socket" -p "$port" pao; fi
  ;;
 reset)
  "$root/scripts/db.sh" start
  "$pgbin/dropdb" -h "$socket" -p "$port" pao
  "$pgbin/createdb" -h "$socket" -p "$port" pao
  ;;
 stop) "$pgbin/pg_ctl" -D "$dir" -m fast -w stop ;;
 url) echo "postgresql:///pao?host=$socket&port=$port" ;;
 *) exit 2 ;;
esac
