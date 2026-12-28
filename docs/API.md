# API

Base path `/candidatus/api/v1`. The full reference is generated: open `/docs` or `/redoc` on the
app in development ("Develop" in the README); they are off online.

- Sign in by opening `GET /auth/google` in a browser, or with `POST /auth/link` and a link's token; the
  session is an HttpOnly cookie.
- Errors are always `{"detail": "words for a person", "fields": {"name": "message"}}`.
- `PATCH /candidates/{id}` changes only the fields that are sent. Lists such as `contacts` and
  `tags` are replaced whole.
- `GET /candidates` takes search words and filters; unknown filter names are refused. Repeat a name
  for several values: `status=new&status=active`.
- `POST /reports/search-results` takes the same filters and returns CSV or Excel.
- Jobs and education return the updated candidate.

- `POST /documents` uploads a resume; poll `GET /documents/{id}` until `status` is `review`, then send
  the corrected details to `POST /documents/{id}/approve`.

- `POST /imports` starts a batch; send resumes or ZIP files to `/imports/{id}/files`, then poll
  `GET /imports/{id}`. `/imports/lists/preview` and `/imports/lists` do the same for spreadsheets.
- `POST /candidates/{id}/merge` merges another record into this one; `POST /merges/{id}/undo`
  separates them. The old id keeps working for reading and returns the record that was kept.

- `PUT /candidates/{id}/sharing` sets `private`, `view` or `edit` for everyone, or for `group_id`; `PUT /candidates/{id}/owner` gives the
  candidate away. A private candidate of someone else answers 404, as if it did not exist.
- `POST /candidates/transfer`, `/candidates/share` and `/candidates/tags` do the same for many: send
  `candidate_ids`, or `filters` for everything of yours that a search finds.
- `/groups` manages groups. `GET /holding` lists what people who left own, `scope=held` finds those
  candidates, and `POST /users/{id}/hand-over` gives everything to someone.
- `GET /tags` says how many candidates you may open have each tag.
- `q` understands AND, OR, NOT, brackets, "phrases" and prefix*; `about` searches by meaning.
  `POST /search/understand` turns a question into filters without searching. `/searches` keeps them.
- `/organizations` lists company and school names; `join`, `different` and `separate` clean them up.

- `/projects` and `/slates` manage projects, their slates and `/slates/{id}/candidates`. `PATCH
  /slate-candidates/{id}` sets the stage. `POST /slate-candidates/{id}/share` lets the people a project is
  shared with look at that candidate.
- `POST /attachments` keeps a file: send `parent` (`note_id`, `interaction_id`, `slate_id` or
  `slate_note_id`) and `parent_id`.

Matching and dossiers from the spec arrive with their milestones.
