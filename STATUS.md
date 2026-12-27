# Status

**Milestones 0 to 5 are done, with Google sign-in, sharing, groups and a holding area. Next: hosting on
GitHub Pages, Modal and Neon (ready, not deployed), then milestone 6 (search assignments).**

Checked on 2026-12-26; commands are in `docs/TESTING.md`.

| Check | Result |
|---|---|
| Back-end tests | 247 passed |
| Front-end unit tests | 16 passed |
| Browser tests: first sign-in to erasing; resume to profile; ZIP, spreadsheet and merging; Google, sharing and search; groups, tags, transfers and leavers | 5 passed |
| Lint, types, migration check, image build | Clean |

## Not built yet

Milestones 6 and 7, and the owner's requests for Google Drive and an auto-approve switch
(`docs/IMPLEMENTATION_PLAN.md`).

## Known limits

- A large batch has not been read by a real model yet. One resume took 33 to 72 seconds with the
  local model, so 500 would take 5 to 10 hours; cloud providers read four at a time.
- Every resume in a batch is checked by a person; there is no "approve all".
- Google sign-in has been tested only against a stand-in for Google.
- Search by meaning was tried on DeepInfra with 8 invented people: the right one came first in all 7
  searches. The cut-off (`embedder` in `config/ai.yml`) may need tuning with real profiles.
- DeepInfra has read one invented resume; no other cloud provider has been tried with a real key.
- With thousands of very similar company names, the list of names in Settings takes seconds to open.
- Duplicates are found by email, phone, LinkedIn, name and near-identical text. Nicknames (Bob and
  Robert) are not matched.
- OCR reads English only. Older Word files (.doc), .xls and RTF must be saved in a newer format first.
- Corrections in a review are lost if you leave before saving; the resume and its draft stay.
- Changing the search language in config needs every candidate's search text rebuilt.
- The hosted setup is tested here only in parts: requests behind claritypath.us and the reader that
  starts on demand. Nothing has run on Modal or Neon yet.
