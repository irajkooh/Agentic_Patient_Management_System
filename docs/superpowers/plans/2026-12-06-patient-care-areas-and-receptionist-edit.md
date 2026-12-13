# Patient Care Areas and Receptionist Editing Plan

> **For agentic workers:** Execute in the current session. Steps use checkbox syntax for tracking.

**Goal:** Let one patient have multiple selectable care areas and let reception staff correct patient details without creating duplicate profiles.

**Architecture:** Add a normalized patient-specialty relation, expose it through the receptionist directory API, render patient-area pairs in the booking picker, and add a receptionist-only update endpoint and dialog. Backend transactions remain authoritative.

**Tech Stack:** Existing Python standard-library service/API, SQLite, vanilla JavaScript/HTML/CSS, unittest.

**Spec:** `docs/superpowers/specs/2026-12-06-patient-care-areas-and-receptionist-edit-design.md`

## Global Constraints

- One normalized patient identity remains one `patients` row, independent of specialty.
- Registration of an existing identity adds a missing area, while repeating an existing area is a no-op.
- The booking picker displays patient-area pairs and filters clinicians by the selected pair.
- Only receptionists can edit patient identity/contact details or area associations.
- Reject identity/contact collisions and preserve existing appointment and note references.

## Review Focus

- Existing identity with another area: add association, no new patient.
- Existing identity with the same area: no-op, no prompt, no new patient.
- Booking with an added area: persist it only if booking succeeds.
- Edit changes name or DOB to another patient's identity: reject without modifying either profile.
- Edit removes the current default area or all areas: reject without partial updates.

### Task 1: Association storage and service behavior

**Files:** `service.py`, `tests/test_service.py`

- [x] Add failing tests for area association creation/no-op, booking picker data, migration of existing areas, and validated patient edits.
- [x] Run focused tests and confirm expected failures.
- [x] Add `patient_care_specialties` and backfill existing profiles; merge legacy associations with duplicate profiles.
- [x] Make duplicate registration associate an area on the existing patient and return `created`/`specialty_added` metadata.
- [x] Make booking add an association transactionally; implement receptionist-only patient update validation and persistence.
- [x] Run focused service/migration tests.

### Task 2: Booking picker, registration feedback, and edit dialog

**Files:** `server.py`, `Frontend/index.html`, `Frontend/app.js`, `Frontend/styles.css`, `tests/test_http.py`

- [x] Add failing API tests for area association responses, patient updates, role checks, and collision rejection.
- [x] Return patient area associations in staff directory responses and route authenticated receptionist profile updates.
- [x] Render one patient-area option in Book a visit and select the area when the option changes.
- [x] Replace duplicate blocking on a new area with an automatic area association; keep same-area registration a no-op.
- [x] Add an accessible receptionist edit dialog for profile fields, associated areas, and default area.
- [x] Run focused HTTP tests and syntax checks.

### Task 3: Database migration and final verification

**Files:** `README.md`, project database through service migration

- [x] Preserve duplicate patient's prior areas as associations when they can be inferred from the existing duplicate rows.
- [x] Verify the live database still has unique patient identities and the association options are available.
- [x] Run the documented unittest suite, JavaScript syntax check, and Python compile check.

## Current implementation note

The current project uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and prompts in `prompts/`. Patient visit summaries show only the signed-in patient's diagnosis name and ICD-10 code, medication directions, pharmacy address, and clinician-entered test results; encounter notes and Triage measurements remain private. A receptionist-created profile links to a patient login automatically when first name, last name, date of birth, and email match one unique profile; partial or ambiguous matches are not linked. Medication Instructions are optional; the other medication fields are required when a medication is entered. The clinician's Close window button activates after saving the visit and completing required pharmacy fields; any entered medication orders must be sent before the window closes. The default database contains no patient, appointment, or visit rows; staff accounts are retained, and the seeded Primary Care clinician `jordan` is named Jordan Ellis. Booking calendars gray out weekends, observed U.S. federal holidays, and clinic closure dates, and the slot selector stays disabled for closed dates. This note describes current behavior; the plan/spec above preserves historical design context. Deployment still requires explicit authorization.
