#!/usr/bin/env zsh
# Creates the `candidatus` login and databases inside the shared Postgres container.
# Safe to run again: it keeps existing data and an existing password.
set -euo pipefail

root=${0:A:h:h}
container=${POSTGRES_CONTAINER:-shared-postgres}
secret=$root/secrets/db_password

if [[ ! -s $secret ]]; then
  mkdir -p ${secret:h} && chmod 700 ${secret:h}
  (umask 077 && openssl rand -hex 24 | tr -d '\n' > $secret)
fi

# Runs SQL from stdin as the server's own admin, over the container's local socket.
admin_psql() {
  docker exec -i $container sh -c 'psql -qAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1"' sh $1
}

admin_psql postgres <<SQL
SELECT 'CREATE ROLE candidatus LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'candidatus') \gexec
ALTER ROLE candidatus PASSWORD '$(<$secret)';
SELECT format('CREATE DATABASE %I OWNER candidatus', name)
FROM unnest(ARRAY['candidatus', 'candidatus_test']) AS name
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = name) \gexec
REVOKE ALL ON DATABASE candidatus, candidatus_test FROM PUBLIC;
SQL

# vector needs an admin to install; the app's own login is not one.
for db in candidatus candidatus_test; do
  print 'SET client_min_messages = warning; CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pg_trgm;' | admin_psql $db
done
print "Databases candidatus and candidatus_test are ready in $container."
