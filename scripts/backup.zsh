#!/usr/bin/env zsh
# Saves the candidatus database to backups/. The files hold personal data: keep them private.
set -euo pipefail
root=${0:A:h:h}
mkdir -p $root/backups && chmod 700 $root/backups
file=$root/backups/candidatus-$(date +%Y%m%d-%H%M%S).dump
umask 077
docker exec ${POSTGRES_CONTAINER:-shared-postgres} \
  sh -c 'pg_dump -U "$POSTGRES_USER" -Fc candidatus' > $file.partial
mv $file.partial $file
print "Saved $file"
