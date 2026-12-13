# Unique Patient Records Implementation Plan

> **For agentic workers:** Use the approved design in `docs/superpowers/specs/2026-12-06-unique-patient-records-design.md`. Tasks use checkbox syntax for tracking.

**Goal:** Remove existing duplicate patient profiles and prevent duplicate records from being saved through any registration path.

**Architecture:** Centralize normalized identity matching in the service, reject duplicate writes regardless of client flags, remove the browser's “add anyway” path, consolidate legacy duplicates transactionally, and create a deterministic SQLite unique index on normalized name plus date of birth.

**Tech Stack:** Python standard library, SQLite, vanilla JavaScript, unittest.

**Spec:** `docs/superpowers/specs/2026-12-06-unique-patient-records-design.md`

## Global Constraints

- Normalize names by case-folding and collapsing whitespace; date of birth is exact; specialty is excluded from identity.
- Block patient duplicates through UI, API, service, self-signup, and the database.
- Preserve appointment, note, verification, and audit references when consolidating.
- Refuse unsafe automatic account consolidation before changing data.
- Never print patient names, contact data, or birth dates in diagnostics.

## Review Focus

- A client sends `allow_duplicate=true`: test the service still rejects a duplicate.
- Names differ only by case or repeated whitespace: test the same identity key blocks the insert.
- Specialty differs for the same patient: test it cannot create a second profile.
- Legacy duplicates have appointments and audit history: test migration preserves references.
- A legacy group has multiple portal accounts: test migration refuses before mutating rows.

### Task 1: Service and database uniqueness

**Files:** `service.py`, `tests/test_service.py`

- [x] Change the explicit-duplicate test to expect HTTP-independent service rejection even with the old override flag.
- [x] Add tests for name normalization, specialty-independent uniqueness, direct SQL protection, and account-conflict migration refusal.
- [x] Run focused tests and confirm the expected failures.
- [x] Add a deterministic SQLite name-normalization function and unique index on normalized first name, normalized last name, and date of birth.
- [x] Remove the service override and add transactional legacy consolidation that preserves references and refuses multiple linked accounts.
- [x] Run focused service and migration tests.

### Task 2: Registration UI and API

**Files:** `Frontend/app.js`, `tests/test_http.py`

- [x] Add an HTTP regression test proving an override flag cannot create a second patient.
- [x] Replace the “register anyway” confirmation with a blocking notice that directs staff to use the existing profile.
- [x] Keep portal signup generic and ensure it cannot create a profile when any possible match exists.
- [x] Run focused HTTP tests.

### Task 3: Existing demo database cleanup and verification

**Files:** `Data/demo.sqlite3`, `README.md`

- [x] Initialize the service once to consolidate existing duplicates transactionally.
- [x] Confirm one profile remains for each normalized name/date-of-birth identity and linked history is intact.
- [x] Document that specialty changes use the existing patient profile.
- [x] Run the complete documented unittest suite and syntax checks.

## Current implementation note

The current project uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and prompts in `prompts/`. Patient visit summaries show only the signed-in patient's diagnosis name and ICD-10 code, medication directions, pharmacy address, and clinician-entered test results; encounter notes and Triage measurements remain private. A receptionist-created profile links to a patient login automatically when first name, last name, date of birth, and email match one unique profile; partial or ambiguous matches are not linked. Medication Instructions are optional; the other medication fields are required when a medication is entered. The clinician's Close window button activates after saving the visit and completing required pharmacy fields; any entered medication orders must be sent before the window closes. The default database contains no patient, appointment, or visit rows; staff accounts are retained, and the seeded Primary Care clinician `jordan` is named Jordan Ellis. Booking calendars gray out weekends, observed U.S. federal holidays, and clinic closure dates, and the slot selector stays disabled for closed dates. This note describes current behavior; the plan/spec above preserves historical design context. Deployment still requires explicit authorization.
