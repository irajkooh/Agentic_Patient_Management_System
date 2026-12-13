# Specialty Based Patient Booking Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver specialty-aware clinician selection for staff-assisted and patient self-service registration and booking.

**Architecture:** Extend the existing SQLite service and JSON API with a specialty catalog, patient accounts, and separate patient sessions. Keep booking availability and authorization in the backend; make both browser flows call the same specialty and scheduling rules.

**Tech Stack:** Python 3.11+ standard library, SQLite, loopback HTTP server, vanilla JavaScript and HTML, unittest, existing SMTP mailer interface.

**Spec:** `docs/superpowers/specs/2026-12-06-specialty-based-patient-booking-design.md`

## Global Constraints

- Synthetic data only; never use real patient data.
- Loopback only; no public deployment or external database.
- Backend owns specialty matching, authorization, and slot validation.
- Patient sessions must not grant staff access; patients can access only their own profile and appointments.
- Store only password hashes and hashed session/verification tokens; never log credentials or patient details.
- Use parameterized SQL and fake mailers in tests.
- Preserve existing records through additive SQLite migrations; do not merge or rewrite profile data.
- Appointment availability must be revalidated in the same transaction as booking.
- Confirmation emails remain minimal and contain no clinical details.

## Review Focus

- A logged-in patient requests another patient's ID: test that the service ignores/rejects it and only books for the session owner (Task 3).
- A patient tries another specialty's clinician or a clinician becomes inactive after loading the UI: test backend rejection (Task 3).
- Existing database has no specialty/account columns: test migration and default clinician specialty without losing rows (Task 1).
- Signup has an ambiguous or partial profile match: verify no account link and no duplicate profile (Task 2).
- Patient endpoints are called with staff, unauthenticated, or another patient's session: test correct role denial and no profile disclosure (Tasks 2–3).

---

### Task 1: Specialty catalog and additive migration

**Files:**
- Modify: `service.py`
- Modify: `tests/test_service.py`
- Modify: `Frontend/index.html` (clinician specialty field)
- Modify: `Frontend/app.js` (clinician specialty submission)

**Interfaces:**
- Backend-owned catalog: Primary Care, Cardiology, Dermatology, Neurology, Orthopedics.
- Add nullable `staff.specialty` and `patients.care_specialty`; existing clinicians default to Primary Care.
- `list_specialties(actor)` returns the catalog; `list_clinicians(actor, specialty=None)` returns active clinicians with specialty.

- [x] Add failing tests for additive migration, defaulted existing clinicians, clinician specialty validation, and specialty-filtered clinician listing.
- [x] Run those tests and confirm they fail on current behavior.
- [x] Implement idempotent column migration and specialty validation for clinician creation; non-clinician staff must have no specialty.
- [x] Pass selected care specialty through patient registration and expose the specialty catalog in the API.
- [x] Run focused service tests and confirm existing records remain readable.

### Task 2: Separate patient accounts and verified profile linking

**Files:**
- Modify: `service.py`
- Modify: `server.py`
- Modify: `mailer.py`
- Modify: `tests/test_service.py`
- Modify: `tests/test_http.py`
- Modify: `tests/test_mailer.py`

**Interfaces:**
- Patient accounts and patient sessions use separate tables and tokens from staff accounts/sessions.
- Add patient sign-up start/complete, patient login/logout, patient session identity, and patient self-profile endpoints.
- Signup links to an existing receptionist-created patient only when first name, last name, date of birth, and email all match one unique profile. Never link a partial or ambiguous match; keep responses non-enumerating.
- A new unmatched patient and portal account are created atomically.

- [x] Verify password hashing, patient session expiry/logout, own-profile-only access, exact four-field profile linking, rejection of partial and ambiguous matches, and generic signup responses.
- [x] Run focused tests and confirm they fail on current behavior.
- [x] Implement patient account storage, session lifecycle, and secure verification through the existing mailer interface.
- [x] Add same-origin HTTP routes and explicit authorization for patient-only endpoints.
- [x] Run service, HTTP, and mailer tests with synthetic fixtures and fake email delivery.

### Task 3: Specialty recommendations and secure patient booking

**Files:**
- Modify: `service.py`
- Modify: `server.py`
- Modify: `tests/test_service.py`
- Modify: `tests/test_http.py`

**Interfaces:**
- Availability and clinician endpoints accept a requested specialty and return active clinicians in that specialty.
- Add patient appointment listing and patient booking methods; booking uses the patient session's patient ID, never a caller-supplied ID.
- Booking requires the selected clinician specialty to match the patient's selected care specialty and rechecks clinician status and slot inside the booking transaction.
- Staff booking uses the registered patient's care specialty and the same backend matching checks.

- [x] Add failing tests for specialty recommendations, wrong-specialty selection, inactive clinicians, patient ID spoofing, appointment privacy, and slot races.
- [x] Run focused tests and confirm they fail on current behavior.
- [x] Implement shared specialty matching and patient-scoped appointment services with transactional revalidation.
- [x] Add authenticated patient booking and availability routes; return no directory, notes, or unrelated appointments to patient sessions.
- [x] Run focused service/API tests.

### Task 4: Staff-assisted and patient self-service screens

**Files:**
- Modify: `Frontend/index.html`
- Modify: `Frontend/app.js`
- Modify: `Frontend/styles.css`
- Modify: `README.md`
- Modify: `tests/test_http.py`

**Interfaces:**
- Staff patient registration includes requested area of care; staff booking displays only matching doctors and lets the patient choose.
- Patient self-service supports account creation/sign-in, specialty selection, recommended doctor choice, available slot selection, and the patient's own appointment view.
- Empty specialty results explain the next step without offering an unrelated clinician.

- [x] Add failing HTTP checks for both registration screens and specialty options being served.
- [x] Implement accessible staff/patient flow switching and field validation without moving business rules into JavaScript.
- [x] Document account access, SMTP requirements for linking existing records, supported specialties, and demo limitations.
- [x] Run the documented full unittest suite, `node --check Frontend/app.js`, and Python compile checks.
- [x] Inspect the final changes for migration safety, privacy leakage, duplicate controls, and consistency with the approved spec.

## Current implementation note

The current project uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and prompts in `prompts/`. Patient visit summaries show only the signed-in patient's diagnosis name and ICD-10 code, medication directions, pharmacy address, and clinician-entered test results; encounter notes and Triage measurements remain private. A receptionist-created profile links to a patient login automatically when first name, last name, date of birth, and email match one unique profile; partial or ambiguous matches are not linked. Medication Instructions are optional; the other medication fields are required when a medication is entered. The clinician's Close window button activates after saving the visit and completing required pharmacy fields; any entered medication orders must be sent before the window closes. The default database contains no patient, appointment, or visit rows; staff accounts are retained, and the seeded Primary Care clinician `jordan` is named Jordan Ellis. Booking calendars gray out weekends, observed U.S. federal holidays, and clinic closure dates, and the slot selector stays disabled for closed dates. This note describes current behavior; the plan/spec above preserves historical design context. Deployment still requires explicit authorization.
