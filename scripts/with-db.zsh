#!/usr/bin/env zsh
# Runs a command with an empty PostgreSQL 18, as at Neon, that is deleted afterwards with all it holds.
# Usage: scripts/with-db.zsh <command...>   (without a command: a shell)
set -euo pipefail
name=candidatus-temp-$$
trap 'docker stop --time 1 $name >/dev/null 2>&1 || true' EXIT
trap 'exit 130' INT TERM HUP
# No password: it listens on this machine only, on a free port, and holds only invented people.
docker run -d --rm --name $name -p 127.0.0.1::5432 \
  -e POSTGRES_USER=candidatus -e POSTGRES_HOST_AUTH_METHOD=trust \
  ${POSTGRES_IMAGE:-pgvector/pgvector:pg18} -c fsync=off -c max_connections=200 >/dev/null
sql() { docker exec $name psql -qAt -v ON_ERROR_STOP=1 -h 127.0.0.1 -U candidatus -d $1 -c $2 }
tries=0
until sql candidatus 'SELECT 1' >/dev/null 2>&1; do
  (( ++tries < 60 )) || { print -u2 "PostgreSQL did not start:"; docker logs $name >&2; exit 1 }
  sleep 0.5
done
sql candidatus 'CREATE DATABASE candidatus_test'
server=postgresql+psycopg://candidatus@$(docker port $name 5432/tcp)
export CANDIDATUS_DATABASE_URL=$server/candidatus
export CANDIDATUS_TEST_DATABASE_URL=$server/candidatus_test
# Every test schema shares these, so they are here before the tests start side by side.
sql candidatus_test 'CREATE EXTENSION vector; CREATE EXTENSION pg_trgm'
(( $# )) || { set -- ${SHELL:-zsh}; print -u2 "A temporary database is ready. Leaving this shell deletes it." }
code=0
"$@" || code=$?
exit $code
