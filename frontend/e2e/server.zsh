#!/usr/bin/env zsh
# Starts the app for browser tests with an empty schema in the test database.
set -euo pipefail
cd ${0:A:h:h:h}/backend
export CANDIDATUS_ENV=test
# Nothing listens here until resumes.spec.ts starts its stand-in for llama.cpp.
export CANDIDATUS_LOCAL_AI_URL=http://127.0.0.1:8023/v1
uv run python -c '
from sqlalchemy import text
from candidatus.db import get_engine
engine = get_engine()
assert engine.url.database.endswith("_test")
with engine.begin() as connection:
    connection.execute(text("DROP SCHEMA IF EXISTS e2e CASCADE"))
    connection.execute(text("CREATE SCHEMA e2e"))
'
uv run candidatus migrate
exec uv run candidatus serve
