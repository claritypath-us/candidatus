# Deployment

## This machine

See the README. The app listens on `127.0.0.1:8020` only. After an update:
`docker compose up -d --build`; it migrates the database as it starts.

## Backup and restore

```zsh
./scripts/backup.zsh                      # this machine: backups/candidatus-<time>.dump
./scripts/backup-neon.zsh                 # online: backups/candidatus-neon-<time>.dump
./scripts/restore.zsh backups/<file>      # replaces the current data; asks first
```

`restore.zsh` works on this machine only. An online backup needs PostgreSQL 18 to restore; restoring one
into an empty server was tested on 2026-12-27. Nothing runs these by itself.

Backups hold personal data and are not encrypted. Copy them somewhere private, off this machine.

## Hosted: GitHub Pages, Modal and Neon

Online at <https://claritypath.us/candidatus/> since 2026-12-27.

| Part | Where |
|---|---|
| Pages | GitHub Pages, by `.github/workflows/pages.yml` when a push to `main` changes `frontend/` |
| API, and a reader that runs only while resumes wait | Modal, `deploy/modal_app.py` |
| Database | Neon, PostgreSQL 18 with `vector` and `pg_trgm` |
| One address for all of it | The worker in `../cloudflare/routes` |

Everything must be on one address, because sign-in cookies do not cross to another. So the app works at
`claritypath.us/candidatus/`, not at `claritypath-us.github.io/candidatus/`, which has no API.

How it was set up:

1. **Database**: copy the *direct* connection address from Neon (not the one with `-pooler`).
   It is kept in edgevault as `NEON_DATABASE_URL`.
2. **Secrets**: make a Modal secret named `candidatus` with `CANDIDATUS_DATABASE_URL`,
   `CANDIDATUS_VAULT_URL` and `CANDIDATUS_VAULT_TOKEN`. Google's id and secret, and the AI keys, are read
   from edgevault.
3. **API**: `modal deploy deploy/modal_app.py`, then
   `modal run deploy/modal_app.py::manage --words "migrate"`.
4. **First administrator**: the same with `--words "create-admin <address> '<name>'"`, which prints a link.
5. **Pages**: set Pages to deploy from GitHub Actions, then run the workflow.
6. **Address**: two entries in `../cloudflare/routes/routes.json`, `/candidatus` for the pages and
   `/candidatus/api` for the address that Modal prints, plus `/candidatus/api`. The second has
   `"pass_404": true`, so that the API's own messages get through. Then `wrangler deploy` in that folder;
   it serves every claritypath.us app, so check the others afterwards.
7. **Google**: add `https://claritypath.us/candidatus/api/v1/auth/google/callback` to the client.
   On the Branding page, use `https://claritypath.us/candidatus/` as the home page, with `privacy.html`
   and `terms.html` after it for the two policies, and `claritypath.us` as the authorized domain.

The app sleeps after five quiet minutes, so the first visit after that was measured at 6 seconds on
2026-12-27; later requests took 0.15 to 0.5. With memory snapshots it is about 4 to 4.5
seconds; the first few starts after each deployment are slower, up to 9, while Modal takes them.
Keeping one copy awake (`min_containers=1`) would cost about $10 a month at list prices, against $30 of
free monthly credit. Moving to Cloudflare was looked at and left: Containers need the $5 plan and also sleep,
Workers cannot run this app as it is, and Cloudflare does not host PostgreSQL.

Neon's free plan stops accepting data at 1 GB, and files are kept there. After that, pay for what is used or
move files to Cloudflare R2, which has 10 GB free.

The database here and the one in Neon are separate. Only the administrator's account was copied.

Uploads are held in `/tmp` while they arrive. In Docker that is memory, so a 500 MB ZIP needs that much
free. Cloudflare's free plan refuses requests over 100 MB: split larger ZIP files there.

### After an update

1. If there is a new migration: `modal run deploy/modal_app.py::manage --words "migrate"`.
2. `modal deploy deploy/modal_app.py` for the API.
3. Publish to the public repo for the pages, as below.

When the vault's address, this app's token or the Neon address changes, replace the Modal secret
`candidatus` and deploy again.

If something is wrong: `modal app logs candidatus`; `modal app rollback candidatus` for the API;
`wrangler rollback` in `../cloudflare/routes` for the address. None of them undoes a migration.

### Public repo

`claritypath-us/candidatus` is public, because free Pages needs that. It is a cleaned copy of this
repo's history, made with `git filter-repo`: without `requirements/`, which someone else wrote, and with
GitHub's no-reply address on the commits, and with the two mentions of `requirements/initial_specs.md` (at
the top of `AGENTS.md` and `docs/PRD.md`) replaced by "kept outside this repository". Before pushing, check
that the published commit is an ancestor of the cleaned one. This repo has no remote on purpose. Never push it directly and
never force a push; clean a fresh clone in the same way, and its commits follow on from the published ones.
