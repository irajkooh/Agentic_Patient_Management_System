# SDD ledger — plan: docs/superpowers/plans/2026-12-06-specialty-based-patient-booking.md

Pre-flight: Tasks 1→2 share patient.specialty persistence, catalog interfaces, and the SQLite migration; Task 2→3 share patient principal identity/session resolution; Task 3→4 share specialty-filtered clinician and availability APIs.
Ruling: The project directory has no `.git`, so a Git worktree, task-start/task-done scripts, commits, and isolated branch are unavailable. The user approved implementing in this project folder; proceed there and preserve the current workspace contents.

## Completion

- Implemented specialties, additive SQLite migration, patient accounts and separate sessions, verified linking for pre-existing patient records, patient-scoped doctor discovery/availability/booking, and staff-assisted specialty selection.
- Updated the browser screens, SMTP verification message, and project README. No real patient data was introduced.
- Final verification: `PYTHONPATH=backend python3 -m unittest discover -s tests -v` — 70 tests passed; `node --check Frontend/app.js` passed; `python3 -m compileall -q backend/appointments` passed; HTML structure check passed (80 unique IDs, 9 forms).
- Self-review caught and corrected an expired-session predicate regression; the full suite passed after the correction.
- Git-based independent review and branch isolation were unavailable because this folder is not a Git repository. No branch/merge/commit was created; the cost is lack of isolated rollback and reviewer diff tooling. Changes were reviewed directly against the approved spec and tests.
- The running app must be restarted to load the new backend routes and frontend screens.

