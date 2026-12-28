#!/usr/bin/env zsh
# Starts the app for browser tests with an empty schema in the test database.
set -euo pipefail
cd ${0:A:h:h:h}/backend
export CANDIDATUS_ENV=test
# Nothing listens here until resumes.spec.ts starts its stand-in for llama.cpp.
export CANDIDATUS_LOCAL_AI_URL=http://127.0.0.1:${CANDIDATUS_E2E_FAKES_PORT:-8023}/v1
export CANDIDATUS_E2E_SCHEMA=${CANDIDATUS_E2E_SCHEMA:-e2e}
uv run python -c '
import os
from sqlalchemy import text
from candidatus.db import get_engine
engine = get_engine()
schema = os.environ["CANDIDATUS_E2E_SCHEMA"]
assert schema.startswith("e2e") and schema.isidentifier()
assert engine.url.database.endswith("_test")
with engine.begin() as connection:
    connection.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
    connection.execute(text(f"CREATE SCHEMA {schema}"))
'
uv run candidatus migrate
exec uv run candidatus serve
