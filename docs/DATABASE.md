# Database

PostgreSQL 15 or later (15 on this machine, 18 at Neon) with `vector` and `pg_trgm`. Tables are defined in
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
| `projects`, `project_shares` | Work to hire executives, and the groups that may open it |
| `slates`, `slate_candidates`, `slate_notes` | Positions in a project, who is considered with their stage, and notes that stay there |
| `attachments`, `attachment_files` | Files on a note, a logged contact, a slate or a slate's note |
| `app_settings` | Choices made in Settings |
| `candidate_search` | Search text, rebuilt by the app |
| `candidate_views` | Who opened whom last, for the dashboard |
| `audit_log` | Every change, with old and new values |
| `organizations`, `organization_names`, `different_organizations` | Companies and schools under all their names; pairs that are not the same |
| `candidate_passages` | Parts of profiles with their vectors, for search by meaning and for quotes |
| `saved_searches` | Each person's saved searches |
| `groups`, `group_members`, `candidate_shares` | Groups, who is in them, and what each may do with a candidate |
| `users`, `login_sessions`, `sign_in_links` | Accounts |

A merged record keeps its row, with `candidates.merged_into_id` set; every list must leave it out.
`candidates.owner_id`, `sharing` (everyone) and `candidate_shares` (groups) say who may open a record, and
`users.is_active` of the owner whether it is in the holding area; every query needs `Actor.sees()`. Projects
work the same way, with `project_shares` and `Actor.sees_project()`.

Facts carry `source` (`manual`, `resume` or `import`) and `verification`.

## Changing it

```zsh
cd backend
# edit models.py, then:
uv run python -c 'from alembic import command; from alembic.config import Config
c = Config(); c.set_main_option("script_location", "src/candidatus/migrations")
command.revision(c, "what changed", autogenerate=True, rev_id="0008")'
uv run candidatus migrate
```

Read the generated file before running it. The container migrates when it starts; Neon is migrated by
hand (`docs/DEPLOYMENT.md`).
