# Security and privacy

- **Passwords**: Argon2id. Eight wrong tries lock that email for 15 minutes.
- **Sessions**: random cookie, HttpOnly and SameSite=Strict; only its hash is stored. Ends after 12
  idle hours or 7 days, and when the password, or access, changes.
- **Password links**: work once, for 48 hours; only a hash is stored.
- **Changes from other websites** are refused by checking the Origin header.
- **Pages** load nothing from other sites. The service worker never stores candidate data.
- **Request logs** leave out query strings, because searches hold names.
- **Exports** are logged, and cells that could run as formulas are made harmless.
- **Resumes** are checked by content, not name; stored in the database; and served only to signed-in
  people. Ones not yet approved are visible only to people who can edit.
- **AI**: resume text goes only to the chosen provider, and the upload page names it. File names and
  resume text are never logged.
- **ZIP and Excel files** are unpacked with limits on size and number of files; locked and damaged
  entries are refused.
- **Spreadsheet rows** are deleted from the import once they are saved or left out.
- **Erasing** a candidate removes the record, everything merged into it, their resumes and every logged value; the log keeps only that it
  happened. Backups made earlier still hold the person until they are deleted.

| Role | Edit, add resumes | Restricted notes | Archive, export, lists | People, AI, erase |
|---|---|---|---|---|
| Administrator | ✓ | ✓ | ✓ | ✓ |
| Recruiter | ✓ | ✓ | ✓ | |
| Researcher | ✓ | | | |
| Read only | | | | |

Not built yet: two-step sign-in, retention rules, malware scanning of uploads.

**Before putting it on the internet**: serve it over HTTPS, set `CANDIDATUS_COOKIE_SECURE=true`,
turn off or protect `/docs`, and add two-step sign-in or an access gateway.
