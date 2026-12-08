# SDD ledger — plan: docs/superpowers/plans/2026-12-06-unique-patient-records.md

Ruling: Treat normalized first name + last name + date of birth as one patient identity, independent of specialty, per the user's instruction to prohibit duplicate records. Existing duplicate profiles were exact identity/contact matches; the record with the most linked appointment history was retained.

## Completion

- Removed the staff-side “register anyway” override. The UI blocks on a possible match; service/API writes reject duplicates even if a client sends the old override flag.
- Patient self-signup remains non-enumerating and does not create a new profile on any possible match.
- Added a deterministic SQLite unique index for normalized name and date of birth. Specialty does not affect identity.
- Added transactional legacy consolidation preserving appointments, visit notes, link verification, and audit references. Migrations stop before changes if duplicate profiles have conflicting portal accounts.
- Consolidated the local demo database from six patient profiles to three. One duplicate group was consolidated; all seven appointments and patient audit history remained. No duplicate normalized name/date-of-birth groups remain.
- Verification: all 74 unittest tests passed; `node --check Frontend/app.js` and `python3 -m compileall -q backend/appointments` passed; the live demo database reports schema version 2 and the unique index is present.
- The demo server was not running during the change; restart it to load the new behavior.
