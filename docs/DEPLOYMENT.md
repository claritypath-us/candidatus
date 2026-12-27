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

## Moving to Modal or Supabase later

Not done or tested yet. What is ready: the app keeps no state, and everything that differs is a
variable in `.env.example`.

1. Create the database (Supabase has `vector` and `pg_trgm`), then restore a backup into it.
2. Set `CANDIDATUS_DATABASE_URL`, and `CANDIDATUS_DATABASE_PREPARED_STATEMENTS=false` on Supabase's
   transaction pooler. Keep the values in edgevault.
3. Run the same image, or serve `candidatus.main:create_app` as a Modal ASGI app.
4. Set `CANDIDATUS_PUBLIC_URL`, and register the new redirect URI with Google (see the README).
5. Follow "Before putting it on the internet" in [SECURITY.md](SECURITY.md).

Uploads are held in `/tmp` while they arrive. In Docker that is memory, so a 500 MB ZIP needs that much
free. Cloudflare's free plan refuses requests over 100 MB: split larger ZIP files there.
