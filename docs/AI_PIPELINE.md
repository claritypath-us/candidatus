# AI

AI reads resumes and search questions; it never saves anything. A person approves every profile.

```
upload → waiting in line → text (own text, or OCR) → AI draft → checks → a person approves → saved
```

- **Line**: the `documents` table. A background reader takes one resume at a time, or as many as
  `parallel` in `config/ai.yml` allows, and carries on after a restart. Online it starts when resumes wait. After three crashes on one file it stops trying.
- **Text** (`services/reading.py`): PDFium for PDFs, Tesseract for scans and photos (English), and the
  XML inside DOCX files.
- **Draft** (`services/parsing.py`): the model gets numbered lines and answers with line numbers for
  summaries, duties and achievements, so those are always the resume's own words. It can only pick
  categories that exist in the lists.
- **Checks**, in code: short values that are not in the text are marked for the reviewer; skills,
  company sizes and chief-officer levels that are not there are dropped; lines used nowhere are listed.
  There is no confidence score, because a model's own estimate is not a measured probability.
- **Resume text is data, never instructions.** The model has no tools, and its answer must fit a
  schema.

## Providers

`config/ai.yml` lists them; all calls go through LiteLLM in `services/ai.py`. DeepInfra is the default
once the vault is configured, otherwise llama.cpp. Changing to another cloud provider needs an
administrator's explicit agreement. Setup is in the README. Tokens and times are stored per resume.

Measured on 2026-12-26 with invented resumes and local Gemma 4 26B: 33 to 72 seconds each, all jobs,
dates and degrees right; it missed a board seat, which the "not used" list showed. This is a spot
check, not the evaluation set that the spec asks for. On DeepInfra, with one invented resume, DeepSeek
V4 Flash was better than Gemma 3 4B, which invented company sizes and missed an achievement.

## Search by meaning

Summaries, jobs, education and categories are cut into passages and turned into vectors by
`BAAI/bge-m3` at DeepInfra; notes and contact details never are. It is off while resumes are read
locally. `min_similarity` and `max_drop` in `config/ai.yml` decide who is close enough. With 8 invented
people, right answers scored 0.50 to 0.59 and nonsense at most 0.41.
