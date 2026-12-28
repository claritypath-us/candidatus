# Requirements

The requirements are in a specification that is kept outside this repository. Its
technology choices do not apply, except PostgreSQL and pgvector. This page lists where the app
differs on purpose.

| Spec | Here | Why |
|---|---|---|
| React, component library | Svelte 5, Tailwind | Matches the other ClarityPath apps. |
| Email, phone, links stored on the candidate and in `candidate_identifiers` | Only in `candidate_contacts`; the first of a kind is the main one | One place to edit and to match duplicates. |
| "Archived" is a relationship status | Separate `archived_at` | Archiving keeps the status the person had. |
| Full start and end dates | `YYYY` or `YYYY-MM` | Resumes rarely say more; a made-up day would be false precision. |
| Separate skill, industry and function tables | One `terms` list and `candidate_terms` | Same behaviour, one screen to manage them. |
| Email and password | Google sign-in for invited addresses; links from the command line as a fallback | Owner's decision; no passwords to keep. |
| Everyone sees every candidate | Private to the owner until shared with a group or everyone; a leaver's go to a holding area for administrators | Owner's decision. |
| Search assignment with one position | A project with a slate per position | Owner's decision: one project can hire several executives. |
| Document types | Resumes are read; any other file hangs on a note, call or slate | Its kind is that of the note, such as reference or case study. |
| Redis job queue | The `documents` table is the queue | Nothing extra to run, and it works the same on Modal. |
| Files in a storage folder or S3 | In PostgreSQL (`document_files`) | One backup holds everything, and erasing a person erases their files. Revisit above about 10,000 resumes. |
| PyMuPDF, OCRmyPDF | PDFium, Tesseract | PyMuPDF's AGPL licence; no system packages needed. |
| Confidence score per field | "Not in the resume" marks and a list of unused lines | A model's own score is not a real probability. |
| `candidate_field_sources` table | Kept in the resume's stored draft | Shown while reviewing; the profile links to the resume. |
| `/documents/bulk-upload` | `/imports/{id}/files`, one file or ZIP per request | Progress is real, and one bad file cannot fail the rest. |

Decisions by the owner: online with GitHub Pages, Modal and Neon at claritypath.us/candidatus,
and in Docker on this machine; only administrators make groups; a resume is
the default way to add a candidate, typing is the exception; AI uses DeepInfra once a key is set and
this machine otherwise, with a list of providers and models to choose from.
