#!/usr/bin/env zsh
# Runs the browser tests side by side, each file with its own server, ports and empty schema.
set -uo pipefail
[[ -n ${CANDIDATUS_TEST_DATABASE_URL:-} ]] || exec ${0:A:h:h:h}/scripts/with-db.zsh ${0:A}
cd ${0:A:h:h}
npm run build || exit 1
export CANDIDATUS_E2E_BUILT=1
typeset -a jobs_
port=8022
for file in e2e/*.spec.ts; do
  (
    export CANDIDATUS_E2E_PORT=$port CANDIDATUS_E2E_FAKES_PORT=$((port + 1)) CANDIDATUS_E2E_SCHEMA=e2e_$port
    exec npx playwright test ${file}
  ) > test-results-$port.log 2>&1 &
  jobs_+=("$! $port ${file:t}")
  port=$((port + 10))
done
failed=0
for job in $jobs_; do
  parts=(${=job})
  if wait $parts[1]; then print "ok      $parts[3]"; else print "FAILED  $parts[3]"; grep -v WebServer test-results-$parts[2].log; failed=1; fi
  rm -f test-results-$parts[2].log
done
exit $failed
