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

At <https://claritypath.us/candidatus/>, and nowhere else: the pages on GitHub Pages, the API on Modal, the
data in Neon (PostgreSQL). How it is put together, updated and backed up is in
[Deployment](docs/DEPLOYMENT.md).

Nobody can sign in? This prints a link that works once, within an hour:
`modal run deploy/modal_app.py::manage --words "sign-in-link you@example.com"`

## Sign in with Google

Needs the key vault, as in "AI providers" below.

1. In the [Google Cloud console](https://console.cloud.google.com/auth/clients), pick or create a
   project and fill in the consent screen: audience "External", scopes `openid` and `email`. While it
   is in "Testing", add everyone as a test user, or publish it.
2. Create a client of type "Web application" with this authorized redirect URI. It must match exactly;
   Google answers `redirect_uri_mismatch` otherwise.
   `https://claritypath.us/candidatus/api/v1/auth/google/callback`
3. Add its id and secret as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` to
   `worker/secrets/candidatus.secrets.csv` in `~/codebox/claritypath/vault`, and publish with
   `npm run deploy`.
4. Reload the sign-in page after a minute. Invite others in Settings; only invited addresses get in.

For any other address, set `CANDIDATUS_PUBLIC_URL` and register the redirect URI for that address.

## AI providers

Resumes are read by DeepInfra (`google/gemma-3-4b-it`; `deepseek-ai/DeepSeek-V4-Flash-0731` is the
other pick) once the app can get a key, and
by llama.cpp on the machine that runs the app until then, which works only in development. An administrator can choose another provider or model in
Settings. The upload page always says where resume text goes.

To turn on cloud providers:

1. In `~/codebox/claritypath/vault`, add `KEY_DEEPINFRA` to `worker/secrets/candidatus.secrets.csv`
   and publish it with `npm run deploy`. Other providers use the key names in `config/ai.yml`.
2. Give the app its own token there: `edgevault token add candidatus --contexts candidatus`, then
   publish `tokens.json` as the edgevault README describes.
3. Put the vault's address and that token in the Modal secret `candidatus`; see
   [Deployment](docs/DEPLOYMENT.md).

## Develop

You need Docker, `uv` and Node. The database is temporary: leaving the shell deletes it and all it holds.

```zsh
./scripts/with-db.zsh                         # opens a shell with an empty database; in it:
cd backend && uv run candidatus migrate
uv run candidatus create-admin you@example.com "Your Name" --url http://127.0.0.1:5174/candidatus
uv run candidatus serve                       # API on :8021, docs at /docs
```

In another terminal, `cd frontend && npm install && npm run dev` serves the pages on :5174. The link that
`create-admin` printed signs you in. For cloud AI, set `CANDIDATUS_VAULT_URL` and `CANDIDATUS_VAULT_TOKEN`
first. Use invented people only.

## Read more

[Architecture](docs/ARCHITECTURE.md) · [Database](docs/DATABASE.md) · [API](docs/API.md) ·
[Security](docs/SECURITY.md) · [AI](docs/AI_PIPELINE.md) · [Testing](docs/TESTING.md) ·
[Deployment and backup](docs/DEPLOYMENT.md) · [Plan](docs/IMPLEMENTATION_PLAN.md) ·
[Requirements](docs/PRD.md) · [Changes](docs/CHANGELOG.md)
