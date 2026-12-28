# Testing

```zsh
cd backend  && uv run ruff check . && uv run ruff format --check . && uv run mypy && ../scripts/with-db.zsh uv run pytest
cd frontend && npm run check && npm test && npm run e2e
```

- `scripts/with-db.zsh` starts an empty PostgreSQL 18 in a container, runs a command with it, and deletes it.
  It needs Docker. `npm run e2e` calls it by itself.
- Back-end tests use its database `candidatus_test`; each parallel worker has its own schema.
- Resume tests use invented resumes (`tests/samples.py`) and a stand-in for the AI model.
- The browser tests build the pages, start the app, and follow a
  recruiter from the first sign-in to erasing a candidate, from a resume to a saved profile, and from a ZIP and a
  spreadsheet to merged profiles, from an invitation through Google to shared candidates and searches, and
  through groups, tags, transfers and someone leaving, and from a project to its slates. Screenshots go to
  `frontend/test-results/screens`.
- `npm run e2e` runs each file with its own server, ports (8022 and up) and empty schema, side by side, in
  about half a minute. `../scripts/with-db.zsh npx playwright test e2e/<file>` runs one.
- Another PostgreSQL version: set `POSTGRES_IMAGE`, such as `pgvector/pgvector:pg17`.

Search speed, measured on 2026-12-26 with 50,000 generated candidates, 150,000 jobs and 100,000
contacts on this machine: 17 to 396 ms per search (target: 2 seconds). Since milestone 5, with 2,000 generated
candidates and 10,000 passages: 11 to 63 ms, without the time the AI provider takes.
