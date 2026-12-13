# Medical Assistant Triage Role — Design

## Intent
Give Medical Assistants their own staff role and make the patient intake workflow visible as **Triage**. This separates vital measurement and check-in from reception scheduling and clinician documentation. Triage has no appointment-time window.

## Approaches
- **Distinct role and workspace (recommended):** Add `medical_assistant`; show a dedicated Triage queue; enforce Triage permissions in the backend. This makes responsibility clear in login, the interface, and audit records.
- **Receptionist role with a Triage permission:** Less schema work, but leaves the role ambiguous and does not satisfy the requested separate persona.

Use the distinct role because the user explicitly requested a Medical Assistant persona and Triage available only there.

## Design
- Add `medical_assistant` to staff roles and migrate existing SQLite staff tables without changing existing accounts or records.
- Restrict saving Triage/check-in to Medical Assistants in the backend. Receptionists cannot save Triage, including by calling the API directly.
- Give Medical Assistants a dedicated appointment queue and Triage form. Show the Triage action only to this role, with no before/after appointment-time restriction. Only active, not-yet-documented, not-yet-checked-out visits are eligible.
- Triage confirms the patient and appointment, records the visit reason and available vitals, and marks the appointment checked in.
- Receptionists retain patient registration, booking, rescheduling, and checkout. Clinicians retain assigned-visit history review and encounter documentation.
- Label user-facing screens and the process guide **Triage**. Keep existing internal module and API names to avoid needless technical churn.
- Keep all existing roles and appointments working after migration.
- Show a **Welcome back** login page with a separate account dropdown for each staff role and keep the patient portal sign-in separate. Seed at least two receptionists and a Medical Assistant account for the synthetic demo.
- Let signed-in staff and patient portal users change their own password by verifying the current password and requiring a new password of at least 12 characters.
- Add a patient **Forgot my password** flow using an emailed, single-use reset code that expires after 30 minutes. Return the same request response whether or not an account exists. Patient recovery requires configured SMTP; staff who forget their password can ask an administrator to set a temporary password.
- Remove the tracked SQLite data file so the application restores its clean synthetic seed records on first startup.
- Let both Receptionists manage the same shared appointments and expose the appointment activity history with actor, action, and timestamp.

## Out of scope
No clinical advice, diagnosis, or automated interpretation of measurements. No changes to checkout and clinician workflows.

## Current implementation note

The current project uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and prompts in `prompts/`. Patient visit summaries show only the signed-in patient's diagnosis name and ICD-10 code, medication directions, pharmacy address, and clinician-entered test results; encounter notes and Triage measurements remain private. A receptionist-created profile links to a patient login automatically when first name, last name, date of birth, and email match one unique profile; partial or ambiguous matches are not linked. Medication Instructions are optional; the other medication fields are required when a medication is entered. The clinician's Close window button activates after saving the visit and completing required pharmacy fields; any entered medication orders must be sent before the window closes. The default database contains no patient, appointment, or visit rows; staff accounts are retained, and the seeded Primary Care clinician `jordan` is named Jordan Ellis. Booking calendars gray out weekends, observed U.S. federal holidays, and clinic closure dates, and the slot selector stays disabled for closed dates. This note describes current behavior; the plan/spec above preserves historical design context. Deployment still requires explicit authorization.
