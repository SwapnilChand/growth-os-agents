#!/usr/bin/env bash
# Local Postgres for the take-home, no docker or sudo. ./db.sh start | stop | psql
set -e
DIR="$(cd "$(dirname "$0")" && pwd)/.pgdata"; PORT=5433
case "$1" in
  start)
    [ -d "$DIR" ] || initdb -D "$DIR" -U growth --auth=trust >/dev/null
    pg_ctl -D "$DIR" -o "-p $PORT -k /tmp" -l "$DIR/log" start
    sleep 1; createdb -h /tmp -p $PORT -U growth growth 2>/dev/null || true ;;
  stop) pg_ctl -D "$DIR" stop ;;
  psql) psql -h /tmp -p $PORT -U growth growth ;;
  *) echo "usage: ./db.sh start|stop|psql" ;;
esac
