# Clinical Visit Workflow — Design

## Intent
Extend the synthetic-data clinic demo beyond appointment check-in with rooming, clinician documentation, follow-up planning, and checkout. Staff should move an encounter through these steps while existing patient and appointment records remain the source of identity.

## Goals
- Rooming explicitly confirms the displayed patient and appointment, records the visit reason, and captures vitals.
- The assigned clinician sees prior notes, appointments, and rooming vitals, records that history was reviewed, and documents an assessment and encounter note.
- The clinician records optional follow-up actions and referrals.
- Reception staff records checkout instructions and completes the visit.

## Non-goals
- No real patient or production clinical use.
- No prescribing, lab orders, external referral transmission, clinical decision support, billing, or integrations.
- No notification behavior changes.

## Approach
Keep the existing Frontend/API/service separation. Add four focused backend modules: `rooming.py`, `clinician_visit.py`, `plan_followup.py`, and `checkout.py`. Each provides operations composed into the existing `ClinicService`, which remains responsible for SQLite connections, transactions, role checks, and audit events. Add persistent tables for each stage and preserve patient and appointment IDs.

Alternative: backend-only modules without API/UI integration were rejected because staff could not use the workflows in the demo. A single workflow file was rejected because the request calls for separate subsystem files.

## Workflow and roles
- Receptionist rooms the patient and checks them in. Separate patient-confirmed and appointment-confirmed checks are saved with the rooming record.
- Assigned clinician reviews prior notes, appointment history, and rooming vitals; the system records an explicit history-reviewed confirmation before saving assessment and note.
- Assigned clinician records zero or more follow-up/referral actions.
- Receptionist records checkout instructions and completes the encounter.
- A visit may be completed without a follow-up item. Rooming and clinician documentation are prerequisites for checkout.
- Completed state is recorded without breaking the existing SQLite appointment status constraint; appointment listings expose checked-out visits as completed.

## Constraints
Synthetic records only; enforce role authorization in the service layer; parameterized SQL; preserve existing patient, appointment, and note history; maintain the documented JSON API and vanilla JavaScript UI; no new dependencies.

## Current implementation note

The current project uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and prompts in `prompts/`. Patient visit summaries show only the signed-in patient's diagnosis name and ICD-10 code, medication directions, pharmacy address, and clinician-entered test results; encounter notes and Triage measurements remain private. A receptionist-created profile links to a patient login automatically when first name, last name, date of birth, and email match one unique profile; partial or ambiguous matches are not linked. Medication Instructions are optional; the other medication fields are required when a medication is entered. The clinician's Close window button activates after saving the visit and completing required pharmacy fields; any entered medication orders must be sent before the window closes. The default database contains no patient, appointment, or visit rows; staff accounts are retained, and the seeded Primary Care clinician `jordan` is named Jordan Ellis. Booking calendars gray out weekends, observed U.S. federal holidays, and clinic closure dates, and the slot selector stays disabled for closed dates. This note describes current behavior; the plan/spec above preserves historical design context. Deployment still requires explicit authorization.
