#!/usr/bin/env zsh
# Saves the online (Neon) database to backups/. The files hold personal data: keep them private.
# Reads the address from the vault's own file; it is never shown or put on a command line.
set -euo pipefail
root=${0:A:h:h}
vault=${CLARITYPATH_VAULT_DIR:-$root/../vault}
mkdir -p $root/backups && chmod 700 $root/backups
file=$root/backups/candidatus-neon-$(date +%Y%m%d-%H%M%S).dump
umask 077
export NEON=$(python3 -c '
import csv, sys
rows = csv.reader(open(sys.argv[1]))
print(next(max((c for c in r if c != "NEON_DATABASE_URL"), key=len).strip() for r in rows if "NEON_DATABASE_URL" in r))
' $vault/worker/secrets/candidatus.secrets.csv)
# pg_dump must be at least as new as the server. Neon's own additions exist nowhere else, so a backup
# that held them could not be restored on another server.
docker run --rm -e NEON ${POSTGRES_IMAGE:-pgvector/pgvector:pg18} \
  sh -c 'pg_dump --no-owner --no-privileges \
    --exclude-extension=pg_session_jwt --exclude-schema=auth --exclude-schema=pgrst -Fc "$NEON"' > $file.partial
mv $file.partial $file
print "Saved $file"
