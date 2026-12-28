# Changes

## Online only (2026-12-27)

- The installation on this machine is gone: Docker files, its settings and its backup scripts.
- Tests and trials use a temporary PostgreSQL 18 that is deleted afterwards (`scripts/with-db.zsh`).

## 0.6.0 (2026-12-27)

- Projects, for hiring one or more executives, with optional start and finish dates. Private until shared;
  they can be closed, given to a colleague or deleted.
- Slates in a project, one per position: job title, role, job description, notes and files. Candidates
  on a slate have a stage, and notes and files that belong to that slate only.
- A number after a candidate's name says how many (other) slates they are on, and lists them.
- A private candidate on a shared slate is left out for others; the owner is told and can share them.
- Files of any kind on notes, phone calls, references and case studies, with a button for each.
- Simpler screens: rarely used filters are under "More filters", and archive, merge and delete are together.
- The first visit after a quiet time says that the server is waking up. Modal starts the API from a
  snapshot of its memory.
- Privacy Policy and Terms of Service, linked from the sign-in page, which now also says what the app is.

## Online (2026-12-27)

- Version 0.5.0 runs at claritypath.us/candidatus, with the pages on GitHub Pages, the API on Modal and
  the data in Neon. It started empty.

## 0.5.0 (2026-12-26)

- Groups: administrators choose who is in one, and owners share candidates with the groups they are in,
  to look or to edit. A common pool is a group.
- When someone's access is turned off, everything they own goes to a holding area that only
  administrators can open, and give to others in whole or in part.
- Select many candidates, or all that a search finds, to tag, share or give them to a colleague.
- Any number of tags. Choosing one shows how many candidates have it, such as python (1,134), and tags
  can be changed right on the profile.
- Ready to run with the pages on GitHub Pages, the API on Modal and the data in Neon.

## 0.4.0 (2026-12-26)

- Sign in with Google, for invited addresses only. Passwords are gone.
- Every candidate has an owner and starts private. Owners can let everyone look, or look and edit, and
  can give candidates to someone else. Candidates that existed before keep their owner, or go to an
  administrator.
- Ask a question in plain words, search by meaning, use brackets, AND, OR, NOT and prefix*, see the
  lines that matched, and save searches that count new candidates.
- Join different names of one company or school, so that a search finds both.

## 0.3.0 (2026-12-26)

- Import many resumes at once: a ZIP, a folder or several files, with progress, pause, cancel, retry
  and a summary. Checking goes from one resume to the next.
- Import people from CSV or Excel, choosing where each column goes. Anyone who may already be here
  waits for a decision.
- Possible duplicates: a list of profiles that look like one person, and a warning when two waiting
  resumes do. Merging two profiles, which can be undone.
- Cloud AI providers read four resumes at a time.

## 0.2.0 (2026-12-26)

- Resumes are now the main way to add candidates: upload, OCR, AI-filled profile, review beside the
  original, same-person check, and resumes kept on the profile and searchable.
- Choice of AI provider and model, with DeepInfra first once a key is set.
- The app's own logo and icons; ClarityPath logo top right on every screen.

## 0.1.0 (2026-12-26)

- Milestones 0 and 1: accounts and roles, candidate records, career history, education, categories,
  skills, tags, notes, contact log, change history, search with filters, archive, erase, CSV and
  Excel export, dashboard and settings.
