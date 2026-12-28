# Status

**Milestones 0 to 5 are done, with Google sign-in, sharing, groups and a holding area. Online at
claritypath.us/candidatus since 2026-12-27. Projects and slates, the first part of milestone 6, are built but
not online yet. Next: the rest of milestone 6 (matching, follow-up tasks).**

Checked on 2026-12-26, all of it again on 2026-12-27 on PostgreSQL 15 (projects and slates not yet on 18, which Neon runs); commands are in `docs/TESTING.md`.

| Check | Result |
|---|---|
| Back-end tests | 262 passed |
| Front-end unit tests | 16 passed |
| Browser tests: first sign-in to erasing; resume to profile; ZIP, spreadsheet and merging; Google, sharing and search; groups, tags, transfers and leavers; projects and slates | 6 passed |
| Lint, types, migration check, image build | Clean |

Online, checked on 2026-12-27: the sign-in page loads, the API answers and refuses people who are not
signed in, sign-in leads to Google with the right return address, and the resume reader starts.

The Privacy Policy and Terms of Service are at `privacy.html` and `terms.html`. No lawyer has read them yet.

## Not built yet

The rest of milestone 6, milestone 7, and the owner's requests for Google Drive and an auto-approve switch
(`docs/IMPLEMENTATION_PLAN.md`).

## Known limits

- Slate notes and attached files are not searched. Files of any kind are accepted and not scanned for malware.
- The faster start on Modal has not been measured yet.
- A large batch has not been read by a real model yet. One resume took 33 to 72 seconds with the
  local model, so 500 would take 5 to 10 hours; cloud providers read four at a time.
- Every resume in a batch is checked by a person; there is no "approve all".
- The automated tests use a stand-in for Google. Signing in with the real one works on this machine.
- Search by meaning was tried on DeepInfra with 8 invented people: the right one came first in all 7
  searches. The cut-off (`embedder` in `config/ai.yml`) may need tuning with real profiles.
- DeepInfra has read one invented resume; no other cloud provider has been tried with a real key.
- With thousands of very similar company names, the list of names in Settings takes seconds to open.
- Duplicates are found by email, phone, LinkedIn, name and near-identical text. Nicknames (Bob and
  Robert) are not matched.
- OCR reads English only. Older Word files (.doc), .xls and RTF must be saved in a newer format first.
- Corrections in a review are lost if you leave before saving; the resume and its draft stay.
- Changing the search language in config needs every candidate's search text rebuilt.
- Online, nobody has yet finished signing in with Google or had a resume read.
- Backups run only when someone starts them.
