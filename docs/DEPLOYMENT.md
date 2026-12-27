# Deployment

## This machine

See the README. The app listens on `127.0.0.1:8020` only. After an update:
`docker compose up -d --build`; it migrates the database as it starts.

## Backup and restore

```zsh
./scripts/backup.zsh                      # writes backups/candidatus-<time>.dump
./scripts/restore.zsh backups/<file>      # replaces the current data; asks first
```

Backups hold personal data and are not encrypted. Copy them somewhere private, off this machine.

## Hosted: GitHub Pages, Modal and Neon

Written and tested in parts, not deployed yet.

| Part | Where |
|---|---|
| Pages | GitHub Pages, by `.github/workflows/pages.yml` on every push to `main` |
| API, and a reader that runs only while resumes wait | Modal, `deploy/modal_app.py` |
| Database | Neon; it has `vector` and `pg_trgm` |
| One address for all of it | The worker in `../cloudflare/routes` |

Everything must be on one address, because sign-in cookies do not cross to another. So the app works at
`claritypath.us/candidatus/`, not at `claritypath-us.github.io/candidatus/`, which has no API.

1. **Database**: copy the *direct* connection address from Neon (not the one with `-pooler`).
2. **Secrets**: make a Modal secret named `candidatus` with `CANDIDATUS_DATABASE_URL`,
   `CANDIDATUS_VAULT_URL` and `CANDIDATUS_VAULT_TOKEN`. Google's id and secret, and the AI keys, are read
   from edgevault.
3. **API**: `modal deploy deploy/modal_app.py`, then
   `modal run deploy/modal_app.py::manage --words "migrate"`.
4. **First administrator**: the same with `--words "create-admin <address> '<name>'"`, which prints a link.
5. **Pages**: push to `main`, with Pages set to deploy from GitHub Actions.
6. **Address**: add two routes, `/candidatus` to the pages and `/candidatus/api` to the address that Modal
   prints, plus `/candidatus/api`. The worker replaces every 404 with its own text; it must pass on
   those of the API, which explain what is missing.
7. **Google**: add `https://claritypath.us/candidatus/api/v1/auth/google/callback` to the client.

After an update, push, deploy, and run `migrate`. The app sleeps after five quiet minutes, so the first
visit after that takes some seconds longer.

To take existing data along, restore a backup into Neon before step 4.

Uploads are held in `/tmp` while they arrive. In Docker that is memory, so a 500 MB ZIP needs that much
free. Cloudflare's free plan refuses requests over 100 MB: split larger ZIP files there.
