# CANDIDATUS

A private candidate database for executive recruiters, by ClarityPath. Keep every person you have
met in one place, with their career, your notes and your contact history, and find them again years
later.

Upload a resume and the profile is filled in for you to check. The app also covers notes, history,
search and export. Old resumes come in by ZIP, people by spreadsheet, and duplicates can be merged.
Meaning-based search and search assignments come next; see
[STATUS.md](STATUS.md).

## Start it

You need Docker, `uv`, and the shared Postgres container.

```zsh
docker start shared-postgres
./scripts/init-db.zsh        # once: creates the login, the databases and secrets/db_password
docker compose up -d --build
docker compose exec app candidatus create-admin you@example.com "Your Name"
```

The last command prints a one-time link for choosing your password. After that, open
<http://127.0.0.1:8020/candidatus/>. Add other people in Settings.

Forgot the only administrator's password? `docker compose exec app candidatus reset-link you@example.com`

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
