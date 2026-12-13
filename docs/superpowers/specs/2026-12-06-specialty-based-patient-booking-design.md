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
- Keep patient data and audit logging rules already in force. Do not log credentials or profile data. For an existing receptionist-created patient record, automatically link a portal signup only when first name, last name, date of birth, and email all match exactly one unique profile (names and email compare case-insensitively; names ignore surrounding and repeated whitespace). Never link on a partial or ambiguous match. Do not reveal whether a matching patient record exists to an unauthenticated user.
- For a new self-service patient with no possible match, create the patient and portal account together. If a possible match exists, link only when first name, last name, date of birth, and email match one unique profile; otherwise stop signup and direct the patient to staff rather than create a duplicate.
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

The current project uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and prompts in `prompts/`. Patient visit summaries show only the signed-in patient's diagnosis name and ICD-10 code, medication directions, pharmacy address, and clinician-entered test results; encounter notes and Triage measurements remain private. A receptionist-created profile links to a patient login automatically when first name, last name, date of birth, and email match one unique profile; partial or ambiguous matches are not linked. Medication Instructions are optional; the other medication fields are required when a medication is entered. The clinician's Close window button activates after saving the visit and completing required pharmacy fields; any entered medication orders must be sent before the window closes. The default database contains no patient, appointment, or visit rows; staff accounts are retained, and the seeded Primary Care clinician `jordan` is named Jordan Ellis. Booking calendars gray out weekends, observed U.S. federal holidays, and clinic closure dates, and the slot selector stays disabled for closed dates. This note describes current behavior; the plan/spec above preserves historical design context. Deployment still requires explicit authorization.
