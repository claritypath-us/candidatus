# Security and privacy

- **Signing in**: Google only (OpenID Connect with PKCE, state and nonce), and only for invited Gmail or
  Google Workspace addresses. The app stores no passwords. The first sign-in ties the invitation to
  that Google account, so a reused address does not get in.
- **Sign-in links** are the way in without Google. Only the command line makes them; they work once,
  for an hour, and only a hash is stored.
- **Sessions**: random cookie, HttpOnly and SameSite=Strict; only its hash is stored. Ends after 12
  idle hours or 7 days, and when access is turned off.
- **Ownership**: a candidate belongs to whoever added it, and only they can open it until they share
  it with a group or with everyone, to look or to edit. Administrators are no exception: they see how
  many private candidates someone has, not who. Sharing covers the whole profile, with notes, contact
  details and resumes.
- **Groups**: only administrators make groups and choose members, and only members see what is shared
  with one. An administrator could make themselves a member; the change log records it.
- **Projects** are private and shared like candidates, slates, notes and files included. Sharing one never
  opens the candidates on it: those someone may not open are left out of the slate and its counts, and only
  the candidate's owner is told. Slates of a project someone may not open are not mentioned on the profile,
  and a candidate's history never mentions slates.
- **Files** on notes, calls and slates can be of any kind and are not scanned. Only PDFs and pictures open in
  the browser; the rest is downloaded. A file is as visible as the note it is on; its name is never logged.
- **People who leave**: turning someone's access off moves everything they own, unchecked resumes
  included, to the holding area, where only administrators can open it, even if it was shared. They can
  give it to someone, all or in part. Every candidate's history records it. Turning access on again
  before that gives it back.
- **Tags** show how many candidates have them, counting only those the person may open.
- **Duplicates with a private record of someone else** are not mentioned to anyone.
- **Changes from other websites** are refused by checking the Origin header.
- **Pages** load nothing from other sites. The service worker never stores candidate data.
- **Request logs** leave out query strings, because searches hold names.
- **Exports** are logged, and cells that could run as formulas are made harmless.
- **Resumes** are checked by content, not name; stored in the database; and served only to signed-in
  people who may open the candidate. Ones not yet approved are visible only to whoever uploaded them.
- **AI**: resume text and search questions go only to the chosen provider, and the page names it. While
  that is a cloud provider, profiles without notes and contact details, and the words of searches by
  meaning, also go to DeepInfra. File names and resume text are never logged.
- **ZIP and Excel files** are unpacked with limits on size and number of files; locked and damaged
  entries are refused.
- **Spreadsheet rows** are deleted from the import once they are saved or left out.
- **Erasing** a candidate removes the record, everything merged into it, their resumes and every logged value; the log keeps only that it
  happened. Backups made earlier still hold the person until they are deleted.


What a role may do, with own candidates and those shared for it:

| Role | Edit, add resumes | Restricted notes | Archive, export, lists | People, groups, holding area, AI, erase shared ones |
|---|---|---|---|---|
| Administrator | ✓ | ✓ | ✓ | ✓ |
| Recruiter | ✓ | ✓ | ✓ | |
| Researcher | ✓ | | | |
| Read only | | | | |

Owners can always erase their own candidates. Two-step sign-in is up to each Google account.

The public promises are in `frontend/legal/privacy.md` and `terms.md`. Change them, and their date, before
the app starts to collect, send or keep anything they do not mention.

Not built yet: retention rules, malware scanning of uploads.

**On the internet** (<https://claritypath.us/candidatus/>): candidate data is kept at Neon and passes
through Cloudflare and Modal. `config/modal.yml` uses secure cookies, turns off `/docs` and accepts changes only
from pages on `CANDIDATUS_PUBLIC_URL`. The pages' content policy also blocks the scripts that Cloudflare
adds to every page. The code is public; secrets are only in edgevault and in Modal's secret `candidatus`.

Every app under claritypath.us shares one address, so a hole in any
of them could act for someone who is signed in here. A subdomain of its own would prevent that; the owner chose the
shared address on 2026-12-26.
