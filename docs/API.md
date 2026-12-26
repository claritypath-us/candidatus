# API

Base path `/candidatus/api/v1`. The full reference is generated: open `/docs` or `/redoc` on the
running app.

- Sign in with `POST /auth/sign-in`; the session is an HttpOnly cookie.
- Errors are always `{"detail": "words for a person", "fields": {"name": "message"}}`.
- `PATCH /candidates/{id}` changes only the fields that are sent. Lists such as `contacts` and
  `tags` are replaced whole.
- `GET /candidates` takes search words and filters; unknown filter names are refused. Repeat a name
  for several values: `status=new&status=active`.
- `POST /reports/search-results` takes the same filters and returns CSV or Excel.
- Jobs and education return the updated candidate.

- `POST /documents` uploads a resume; poll `GET /documents/{id}` until `status` is `review`, then send
  the corrected details to `POST /documents/{id}/approve`.

Merge, bulk imports, assignments and dossiers from the spec arrive with their milestones.
