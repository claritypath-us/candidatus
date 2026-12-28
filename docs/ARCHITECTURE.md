# Architecture

A FastAPI app serves the API; the pages are built Svelte. PostgreSQL holds everything. The app keeps no
state of its own, so it can restart or move.

```
browser ── /candidatus/          pages (frontend/dist)
        └─ /candidatus/api/v1/   routers → services → PostgreSQL
```

| | Online | Development |
|---|---|---|
| Pages | GitHub Pages | Vite |
| API | Modal, up to two copies, none when nobody visits (`hosted.py`) | One process |
| Resume reader | Its own Modal function, one at a time, started when resumes wait | Threads inside the app |
| Database | Neon | A temporary container (`scripts/with-db.zsh`) |
| Address | claritypath.us; a Cloudflare worker joins pages and API | `127.0.0.1` |

Only one reader may run: on starting, it puts resumes that were being read back in line.

| Path | What it holds |
|---|---|
| `config/*.yml` | One file per environment, chosen by `CANDIDATUS_ENV`. `taxonomy.yml` is the starting lists. |
| `backend/src/candidatus/routers` | Endpoints: validate, check the session, call a service |
| `backend/src/candidatus/services` | Rules and queries; no HTTP |
| `backend/src/candidatus/schemas.py` | API contracts; the front end's types are generated from them |
| `deploy/modal_app.py` | The Modal functions |
| `frontend/src/lib/views`, `parts` | Screens and shared pieces |

## Decisions

- **One transaction per request.** It is saved before the response is sent, so a success message is
  always true.
- **Search text is rebuilt with every change**, in the same transaction, in `candidate_search`. It
  has two versions, with and without restricted notes. Accents are removed and `M&A` becomes one word
  on both sides.
- **Words by full-text search, meaning by pgvector.** Filters and visibility apply to both. A thread
  fills in vectors after each change, so saving never waits for the AI.
- **A question becomes filters that a person can see and change.** Filters the question does not state
  are dropped in code (`services/questions.py`), because every filter must match.
- **Who may open what is decided in one place**, `Actor` in `access.py`: owners, groups, everyone, and
  administrators for the holding area. "Held" is worked out from the owner's access, never stored.
- **The address holds the search**, so Back, reload and bookmarks work.
- **Resumes are read in the background** (`worker.py`), with the line in PostgreSQL. No
  database connection is held while the AI works.
- **Batches use the same line as single resumes**, which go first. One thread per resume that the
  chosen AI may read at once (`parallel` in `config/ai.yml`); only the first adds spreadsheet rows, so
  the same person is never added twice.
- **Duplicates are found by shared keys** (`services/identity.py`), rebuilt with the search text. Near
  copies share a MinHash fingerprint. The app only flags them; a person decides.
- **A merge copies details and moves notes, contact and resumes.** The other record stays unchanged
  and hidden, so nothing is lost and the merge can be undone.
- **A slate shows a candidate only to people who may open both** the project and the candidate
  (`services/slates.py`). A merge moves places on slates, and undoing it gives them back.
- **PostgreSQL, not SQLite.** Modal keeps no disk between visits, and two copies of the API and the reader
  write at the same time; SQLite is one file with one writer. Search, the line of resumes and the handling
  of duplicates also use PostgreSQL's own features (full text, `pg_trgm`, pgvector, row locks). It costs
  nothing at this size.
