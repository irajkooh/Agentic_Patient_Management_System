# Medical Assistant Triage Implementation Plan

> **For agentic workers:** Use the native in-session implementation workflow. Implement one task at a time and review the changed files before moving on.

**Goal:** Add a Medical Assistant staff role that alone can use the Triage workflow, with no appointment-time window; provide role-specific login selectors and account password management; restore the clean synthetic database defaults.

**Architecture:** Expand the SQLite staff-role constraint through a migration that preserves staff IDs and existing foreign-key relationships. Add a role-specific Triage queue and enforce the role in backend services; Receptionists retain scheduling and checkout, and Clinicians retain encounter documentation.

**Tech Stack:** Python standard library and SQLite; existing HTTP API; vanilla JavaScript and HTML.

**Spec:** `docs/superpowers/specs/2026-12-08-medical-assistant-triage-design.md`

## Global Constraints

- Only `medical_assistant` may view and submit Triage.
- Triage has no before/after appointment-time restriction.
- Only active visits without clinician documentation or checkout are eligible.
- Saving Triage confirms the patient and appointment and marks the visit checked in.
- Preserve existing staff IDs, sessions, audit events, appointments, and foreign-key relationships.
- Keep the workflow synthetic-data-only.
- Patient forgot-password requests do not reveal whether an email has an account; reset codes are single-use and expire after 30 minutes.
- Remove the tracked SQLite database and let normal startup regenerate the default synthetic data.
- Both Receptionists share appointment access; add an Activity view that shows each recorded action, staff member, and local timestamp.

## Review Focus

- Existing SQLite databases retain linked staff records after the role migration; check foreign-key integrity as part of migration.
- Receptionists cannot submit Triage through the API, even if they construct the request directly.
- Cancelled, checked-out, and clinician-documented visits cannot be triaged.
- Medical Assistants can triage active appointments before, during, or after their scheduled time.
- Clinicians still see the saved reason and vitals in visit history.

---

### Task 1: Backend role, migration, and Triage access

**Files:**
- Modify: `Backend/service.py`
- Modify: `Backend/rooming.py`
- Modify: `Backend/server.py`
- Modify: `Backend/mailer.py`

**Interfaces:**
- Add `medical_assistant` to the staff roles accepted by staff creation and persisted by SQLite.
- Add a role-checked `list_triage_appointments(actor)` service method returning only appointment and patient fields needed for Triage.
- Add a GET endpoint for the Triage queue. Keep the existing rooming POST path internally, but require `medical_assistant` in the service.
- Remove the rooming time-window check and its constants. Retain checks for appointment state, existing documentation, checkout, and patient/appointment confirmation.

- [ ] Rebuild the staff table constraint in a migration while preserving IDs and linked records; restore foreign-key enforcement and verify `PRAGMA foreign_key_check` is empty.
- [ ] Add Medical Assistant as an accepted role in `create_staff`; keep clinician specialty validation limited to clinicians.
- [ ] Add the narrow, role-checked Triage queue service query and HTTP route.
- [ ] Restrict `record_rooming` to Medical Assistants and remove the scheduled-time window restriction.
- [ ] Manually confirm receptionists receive 403 for Triage submission and Medical Assistants can triage an active visit at a time outside the old window.

### Task 2: Role-specific screens

**Files:**
- Modify: `Frontend/index.html`
- Modify: `Frontend/app.js`
- Modify: `Frontend/styles.css` only if the new view needs existing layout styles

**Interfaces:**
- Use the Triage queue endpoint from Task 1.
- Add a Medical Assistant role view with a Triage action and form.
- Render no Triage action or form for Receptionist, Clinician, Administrator, or Patient accounts.

- [ ] Add Medical Assistant to the Admin role selector and show the dedicated Triage workspace when that role signs in.
- [ ] Load the Triage queue for Medical Assistants without loading the receptionist patient directory or scheduling workspace.
- [ ] Show Triage only for eligible visits; keep it available regardless of scheduled time.
- [ ] Update visible workflow labels from “Rooming” to “Triage.”
- [ ] Manually verify that Receptionist and Clinician views retain their existing scheduling, checkout, and documentation actions and do not expose Triage.

### Task 3: Role-specific sign-in, passwords, and database reset

**Files:**
- Modify: `Backend/service.py`
- Modify: `Backend/server.py`
- Modify: `Backend/mailer.py`
- Modify: `Frontend/index.html`
- Modify: `Frontend/app.js`
- Modify: `README.md`
- Delete: `Data/demo.sqlite3`

- [ ] Add separate account dropdowns for Receptionists, Medical Assistants, Clinicians, and Administrators on the Welcome back page; retain patient portal sign-in separately.
- [ ] Seed a second receptionist and one Medical Assistant account for the synthetic demo.
- [ ] Add signed-in password changes for staff and patients, requiring the current password and a new password of at least 12 characters.
- [ ] Add patient email-code recovery with one-time 30-minute tokens, session invalidation on success, and a non-enumerating request response.
- [ ] Delete the tracked SQLite database so app startup recreates the clean default records.
- [ ] Let administrators set a temporary password for another active staff account; staff then change it after signing in.

### Task 4: Process guide and deployment notes

**Files:**
- Modify: `_process_steps.txt`
- Modify: `README.md`

- [ ] Describe Medical Assistant Triage: confirm identity and appointment, record the visit reason and measurements, then save check-in.
- [ ] Assign appointment booking/rescheduling and checkout to Receptionists; retain encounter documentation and follow-up planning under Clinician.
- [ ] Remove any Triage time-window notes.
- [ ] Document role-specific sign-in, password change, patient password recovery, and the staff forgotten-password contact path.
- [ ] Review the final role labels and process steps against the UI and backend permissions.

## Current implementation note

The current project uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and prompts in `prompts/`. Patient visit summaries show only the signed-in patient's diagnosis name and ICD-10 code, medication directions, pharmacy address, and clinician-entered test results; encounter notes and Triage measurements remain private. A receptionist-created profile links to a patient login automatically when first name, last name, date of birth, and email match one unique profile; partial or ambiguous matches are not linked. Medication Instructions are optional; the other medication fields are required when a medication is entered. The clinician's Close window button activates after saving the visit and completing required pharmacy fields; any entered medication orders must be sent before the window closes. The default database contains no patient, appointment, or visit rows; staff accounts are retained, and the seeded Primary Care clinician `jordan` is named Jordan Ellis. Booking calendars gray out weekends, observed U.S. federal holidays, and clinic closure dates, and the slot selector stays disabled for closed dates. This note describes current behavior; the plan/spec above preserves historical design context. Deployment still requires explicit authorization.
