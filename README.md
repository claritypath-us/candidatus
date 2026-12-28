# CANDIDATUS

A private candidate database for executive recruiters, by ClarityPath. Keep every person you have
met in one place, with their career, your notes and your contact history, and find them again years
later.

Upload a resume and the profile is filled in for you to check. The app also covers notes, history,
search and export. Old resumes come in by ZIP, people by spreadsheet, and duplicates can be merged.
People sign in with Google. Every candidate belongs to whoever added it and is private until they
share it with a group or with everyone. Candidates can be given to a colleague and carry any
number of tags. Projects hold a slate for each position to fill, with the candidates considered and their
notes and files. When someone leaves, theirs go to a holding area for administrators. Matching
candidates to positions comes next; see [STATUS.md](STATUS.md).

## Where it runs

| | Address | Data |
|---|---|---|
| Online | <https://claritypath.us/candidatus/> | Neon |
| This machine | <http://127.0.0.1:8020/candidatus/> | The shared Postgres container |

The two are separate: nothing added in one shows up in the other. How the online one is put together, and
how to update it, is in [Deployment](docs/DEPLOYMENT.md).

## Start it on this machine

You need Docker, `uv`, and the shared Postgres container.

```zsh
docker start shared-postgres
./scripts/init-db.zsh        # once: creates the login, the databases and secrets/db_password
docker compose up -d --build
docker compose exec app candidatus create-admin you@example.com "Your Name"
```

Use your Gmail or Google Workspace address. The last command prints a link that signs you in once,
within an hour, even before Google is set up. The app is at <http://127.0.0.1:8020/candidatus/>.

Nobody can sign in? `docker compose exec app candidatus sign-in-link you@example.com` prints a new link.

## Sign in with Google

Needs the key vault, as in "AI providers" below.

1. In the [Google Cloud console](https://console.cloud.google.com/auth/clients), pick or create a
   project and fill in the consent screen: audience "External", scopes `openid` and `email`. While it
   is in "Testing", add everyone as a test user, or publish it.
2. Create a client of type "Web application" with these authorized redirect URIs. They must match exactly;
   Google answers `redirect_uri_mismatch` otherwise, and `localhost` is not the same as `127.0.0.1`.
   `http://127.0.0.1:8020/candidatus/api/v1/auth/google/callback`
   `https://claritypath.us/candidatus/api/v1/auth/google/callback`
3. Add its id and secret as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` to
   `worker/secrets/candidatus.secrets.csv` in `~/codebox/claritypath/vault`, and publish with
   `npm run deploy`.
4. Reload the sign-in page after a minute. Invite others in Settings; only invited addresses get in.

For any other address, set `CANDIDATUS_PUBLIC_URL` and register the redirect URI for that address.

## AI providers

Resumes are read by DeepInfra (`google/gemma-3-4b-it`; `deepseek-ai/DeepSeek-V4-Flash-0731` is the
other pick) once the app can get a key, and
by llama.cpp on this machine until then. An administrator can choose another provider or model in
Settings. The upload page always says where resume text goes.

To turn on cloud providers:

1. In `~/codebox/claritypath/vault`, add `KEY_DEEPINFRA` to `worker/secrets/candidatus.secrets.csv`
   and publish it with `npm run deploy`. Other providers use the key names in `config/ai.yml`.
2. Give the app its own token there: `edgevault token add candidatus --contexts candidatus`, then
   publish `tokens.json` as the edgevault README describes.
3. Put the vault's address and that token in this repo's `.env` (see `.env.example`), and run
   `docker compose up -d`.

## Develop

```zsh
cd backend && uv run candidatus migrate && uv run candidatus serve   # API on :8021, docs at /docs
cd frontend && npm install && npm run dev                            # pages on :5174
```

Development uses the same `candidatus` database as the container. To keep them apart, set
`CANDIDATUS_DATABASE_URL`.

## Read more

[Architecture](docs/ARCHITECTURE.md) · [Database](docs/DATABASE.md) · [API](docs/API.md) ·
[Security](docs/SECURITY.md) · [AI](docs/AI_PIPELINE.md) · [Testing](docs/TESTING.md) ·
[Deployment and backup](docs/DEPLOYMENT.md) · [Plan](docs/IMPLEMENTATION_PLAN.md) ·
[Requirements](docs/PRD.md) · [Changes](docs/CHANGELOG.md)
