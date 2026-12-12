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

The active project now uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and report prompts in `prompts/`. The staff UI can show the LangGraph Mermaid workflow. Receptionist activity reports use a selected local date range; Triage and clinician reports are scoped to one visit. Reports are editable drafts saved to SQLite only after staff select Save report. This note describes the current implementation; the historical plan/spec above records earlier design context. Deployment remains a separate action requiring explicit authorization.
