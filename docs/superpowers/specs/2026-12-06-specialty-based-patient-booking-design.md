# Specialty Based Patient Booking — Design

## Intent

Support both staff-assisted and patient self-service registration and appointment booking. Patients select an area of care; the app recommends active clinicians with that specialty and lets the patient choose a clinician and an available time. This is a synthetic-data demo, not clinical triage or diagnosis.

## Goals

- Store each clinician's specialty and each patient's requested area of care.
- Let receptionist staff record a patient's requested specialty and book for that patient.
- Let patients create password-protected accounts, register themselves, and book appointments.
- Keep patient accounts isolated from staff accounts. A patient can access only their own profile and appointments; no patient directory, notes, or staff functions.
- Reuse the existing backend specialty matching and availability checks for both flows.
- Preserve existing records with a safe SQLite schema migration and sensible defaults.

## Non-goals and constraints

- Do not infer a specialty from symptoms or claim to diagnose, triage, or recommend treatment. The category is the patient's or receptionist's stated preference.
- Keep the app loopback-only and synthetic-data-only. No production healthcare use, public deployment, real patient data, or external identity integration.
- Patients cannot view clinical notes or another patient's information.
- Clinician recommendations do not bypass appointment availability validation or clinician authorization.

## Approaches considered

1. **Staff-assisted only:** smallest change, but does not meet the request for patient self-service.
2. **Patient self-service only:** supports direct choice, but removes the current receptionist workflow.
3. **Both flows on shared specialty and booking services (chosen):** adds a patient account and patient-only screens while retaining staff-assisted registration. It reuses the same specialty matching and slot checks, reducing behavior drift.

## Proposed design

- Use a fixed, extensible specialty catalog for this demo: Primary Care, Cardiology, Dermatology, Neurology, and Orthopedics. The seeded sample clinician is assigned Primary Care. Admins select a specialty when creating a clinician; non-clinician staff have no specialty.
- At staff-assisted registration, the receptionist records a requested area of care. At self-service registration, the patient creates an account with their profile and selects the same category.
- During booking, show clinicians matching the selected category first and restrict the selectable list to matching clinicians. If there are no active clinicians in that category, explain that and require a different category; do not silently recommend an unrelated clinician.
- The patient (or patient with receptionist assistance) selects one clinician and one slot. The backend rechecks the selected clinician's specialty and slot availability during booking.
- Add patient password hashes and a separate patient session flow. Never reuse staff sessions or permissions. Patient API routes return only the signed-in patient's own profile and appointments. Patient logout clears their own session.
- Keep patient data and audit logging rules already in force. Do not log credentials or profile data. For an existing staff-created patient record, allow portal linking only after verifying control of the record's email address; require configured SMTP for that verification and otherwise direct the patient to staff. Never attach an account based on name, date of birth, phone, or unverified email alone. Do not reveal whether a matching patient record exists to an unauthenticated user.
- For a new self-service patient with no possible match, create the patient and portal account together. If a possible match exists but email verification cannot safely link it, stop signup and direct the patient to staff rather than create a duplicate.
- Add a schema version/migration for specialty and patient account fields without deleting, merging, or rewriting profile data. Existing clinicians receive the demo default specialty.
- Add service, HTTP, migration, and UI-flow tests using synthetic records, temporary databases, and local loopback test servers.

## Calls left to implementation

- Use the existing Python standard-library stack and frontend patterns.
- Reuse the project's current password hashing and session token patterns, with patient identity kept separate from staff identity.
- Keep the specialty catalog in backend-owned configuration and expose it through an authenticated/self-service-safe JSON endpoint; do not duplicate business rules in browser code.
- Do not add a specialty for an unstaffed category as a recommendation. The catalog may be expanded when clinicians for it are configured.

## Approval

This design is a proposal. Implementation begins after the user approves it.

## Current implementation note

The active project now uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and report prompts in `prompts/`. The staff UI can show the LangGraph Mermaid workflow. Receptionist activity reports use a selected local date range; Triage and clinician reports are scoped to one visit. Reports are editable drafts saved to SQLite only after staff select Save report. This note describes the current implementation; the historical plan/spec above records earlier design context. Deployment remains a separate action requiring explicit authorization.
