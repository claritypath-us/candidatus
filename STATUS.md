# Status

**Milestones 0 to 3 are done; milestone 4 (bulk import and merge) is next.**

Checked on 2026-12-26; commands are in `docs/TESTING.md`.

| Check | Result |
|---|---|
| Back-end tests | 122 passed |
| Front-end unit tests | 9 passed |
| Browser tests: first sign-in to erasing; resume to profile | Passed |
| Scanned resume read inside the container with the local model | Correct, 33 seconds |
| Lint, types | Clean |

## Not built yet

Milestones 4 to 7 (`docs/IMPLEMENTATION_PLAN.md`). Several files can be uploaded at once now, but
there is no ZIP or spreadsheet import, pausing, or merging of two profiles.

## Known limits

- DeepInfra and the other cloud providers have not been tried with a real key.
- OCR reads English only. Older Word files (.doc) and RTF must be saved as DOCX or PDF first.
- Corrections in a review are lost if you leave before saving; the resume and its draft stay.
- Changing the search language in config needs every candidate's search text rebuilt.
- Moving to Modal or Supabase is designed for but untested.
