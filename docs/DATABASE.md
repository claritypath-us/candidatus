# Database

PostgreSQL 15 or later with `vector` and `pg_trgm`. Tables are defined in
`backend/src/candidatus/models.py`; ids are UUIDs and times are UTC.

| Table | Holds |
|---|---|
| `candidates` | One row per person, with a permanent id |
| `candidate_contacts` | Emails, phones, links, other names, with a normalized value for matching |
| `candidate_positions`, `candidate_education` | Career and qualifications |
| `terms`, `candidate_terms` | Industries, functions, levels, leadership, skills, ownership |
| `tags`, `candidate_tags` | Free labels |
| `candidate_notes`, `candidate_interactions` | Notes and logged contact |
| `documents`, `document_files` | Resumes: progress, text, AI draft; and the original files |
| `imports`, `import_items` | Batches, and each file or spreadsheet row in them |
| `identity_keys` | Emails, phones, names and text fingerprints that show two records are one person |
| `candidate_merges`, `different_people` | Merges, with what undoing needs; pairs that are not duplicates |
| `app_settings` | Choices made in Settings |
| `candidate_search` | Search text, rebuilt by the app |
| `candidate_views` | Who opened whom last, for the dashboard |
| `audit_log` | Every change, with old and new values |
| `users`, `login_sessions`, `password_links`, `failed_logins` | Accounts |

A merged record keeps its row, with `candidates.merged_into_id` set; every list must leave it out.

Facts carry `source` (`manual`, `resume` or `import`) and `verification`.

## Changing it

```zsh
cd backend
# edit models.py, then:
uv run python -c 'from alembic import command; from alembic.config import Config
c = Config(); c.set_main_option("script_location", "src/candidatus/migrations")
command.revision(c, "what changed", autogenerate=True, rev_id="0004")'
uv run candidatus migrate
```

Read the generated file before running it. The container migrates when it starts.
