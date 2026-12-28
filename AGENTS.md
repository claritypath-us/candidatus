# CANDIDATUS

Private candidate database for executive recruiters. Svelte 5 + FastAPI + PostgreSQL/pgvector.
Spec: kept outside this repository. Where this repo differs from it: `docs/PRD.md`.
Progress: `STATUS.md`; update it with every milestone.

## Exceptions to the defaults

- Svelte, not React (matches TAXFLOW and DOWHEN).
- Runs online only; there is no local installation. GitHub Pages holds only the pages, Modal runs the API
  (`deploy/modal_app.py`, `docs/DEPLOYMENT.md`), Neon holds the data. Browsers must see both on one address.

## Rules for changes

- The GitHub repo is public and is a cleaned copy. Never push this history to it; see "Public repo" in
  `docs/DEPLOYMENT.md`.
- Environment variables start with `CANDIDATUS_`. The shell exports a `DATABASE_URL` that belongs
  to another project; never read it.
- Candidate data never leaves the server without a person asking: no third-party scripts, fonts or
  analytics, and no API responses in the service worker cache.
- Every change to a candidate goes through `services/`, which must record it (`audit.record`) and
  call `reindex`. Never put note text in the audit log.
- Adding a candidate starts with a resume; typing by hand is the fallback. AI output is a draft: only
  `documents.approve` may save it, after a person has checked it. Never log resume text or file names.
- Never join or drop records that look alike: flag them and let a person decide. Every candidate list
  must leave out records with `merged_into_id`.
- Header on every screen: app logo (`brand/`) top left, ClarityPath logo top right, linking to
  claritypath.us.
- Candidates are private to their owner unless shared, for administrators too. Every query that lists,
  counts or matches candidates needs `actor.sees()`; single records go through `actor.allow`. Never hint
  that a private record exists; counts, such as those on tags, include only what the person may open.
- Projects work the same way: queries need `actor.sees_project()`, single ones go through
  `projects.find`. A slate shows only candidates that `actor.sees()`, and nothing about slates goes into a
  candidate's history, search text or export.
- What people without access own is "held": only administrators may open it. This is worked out from
  `users.is_active` in `access.py`, never stored. Ordinary lists use `sees(held=False)`.
- Restricted notes must stay hidden from roles without `restricted_notes` in every path: lists,
  history, search, dashboard, export, and later AI prompts.
- Check permissions in services or endpoints with `actor.require`, never only in the page.
- After changing `schemas.py` or endpoints, run `npm run types` in `frontend/`.
- After changing `models.py`, add a migration; `alembic check` must find no differences.
- No button without a working action. No example data in app code.
- Tests and local trials use a temporary database from `scripts/with-db.zsh`, never Neon. Lint, types, unit and browser tests must pass (`docs/TESTING.md`).
