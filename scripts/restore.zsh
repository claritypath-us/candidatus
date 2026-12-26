#!/usr/bin/env zsh
# Replaces the contents of a candidatus database with a backup.
# Usage: scripts/restore.zsh <file> [database]   (database defaults to candidatus)
set -euo pipefail
file=${1:?Give the backup file to restore.}
db=${2:-candidatus}
[[ $db == candidatus* ]] || { print -u2 "Only candidatus databases can be restored."; exit 1 }
[[ -s $file ]] || { print -u2 "$file is missing or empty."; exit 1 }
print -n "Everything now in the database '$db' will be replaced. Type its name to go on: "
read -r answer
[[ $answer == $db ]] || { print "Nothing was changed."; exit 1 }
# One transaction: if anything fails, the current data stays as it was.
docker exec -i ${POSTGRES_CONTAINER:-shared-postgres} \
  sh -c 'pg_restore -U "$POSTGRES_USER" -d "$1" --clean --if-exists --single-transaction' sh $db < $file
print "Restored $file into $db."
