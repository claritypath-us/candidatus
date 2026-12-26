# Status

**Milestones 0 to 4 are done; milestone 5 (smarter search) is next.**

Checked on 2026-12-26; commands are in `docs/TESTING.md`.

| Check | Result |
|---|---|
| Back-end tests | 160 passed |
| Front-end unit tests | 12 passed |
| Browser tests: first sign-in to erasing; resume to profile; ZIP, spreadsheet and merging | 3 passed |
| Lint, types, migration check, image build | Clean |

## Not built yet

Milestones 5 to 7, and the owner's requests for Google sign-in and Google Drive
(`docs/IMPLEMENTATION_PLAN.md`).

## Known limits

- A large batch has not been read by a real model yet. One resume took 33 to 72 seconds with the
  local model, so 500 would take 5 to 10 hours; cloud providers read four at a time.
- Every resume in a batch is checked by a person; there is no "approve all".
- DeepInfra and the other cloud providers have not been tried with a real key.
- Duplicates are found by email, phone, LinkedIn, name and near-identical text. Nicknames (Bob and
  Robert) are not matched.
- OCR reads English only. Older Word files (.doc), .xls and RTF must be saved in a newer format first.
- Corrections in a review are lost if you leave before saving; the resume and its draft stay.
- Changing the search language in config needs every candidate's search text rebuilt.
- Moving to Modal or Supabase is designed for but untested.
