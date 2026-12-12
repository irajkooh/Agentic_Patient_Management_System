# Patient Care Areas and Receptionist Editing — Design

## Intent

Keep one patient profile while allowing several care areas to be selected for appointments. Reception staff can also correct a patient's profile and care-area choices when self-entered information is wrong.

## Behavior

- Store care areas in a patient-to-specialty association table; keep `patients.care_specialty` as the current/default area.
- Registering an existing identity with a new area adds that association and returns the existing patient. Registering the same identity and area again is a no-op. Neither action creates a second patient or asks whether to override a duplicate.
- A receptionist's Book a visit patient picker shows one option per patient-area association, such as `Alex Example · Cardiology`. Selecting an option selects the patient and area together; doctor recommendations filter to that area.
- A receptionist may add or remove associated areas from a patient edit dialog, set the default area, and correct name, birth date, phone, or email. Updates preserve the patient ID, appointments, notes, and audit history.
- Reject an edit that collides with another patient's normalized identity or conflicts with another profile's email/phone. Require at least one area, and require the default to be one of the selected areas.
- Existing booking in an unlinked area adds the area association as part of the successful transaction. Failed bookings do not add the association.

## Approaches

1. **Duplicate a patient per area:** rejected; violates the user's unique-patient requirement.
2. **Keep one profile and a temporary booking-only selector:** rejected; an area requested during registration would not persist as a selectable patient-area option.
3. **One patient plus normalized patient-area associations (chosen):** preserves unique identity, makes area options visible in the booking picker, and gives the receptionist a single place to correct them.

## Constraints

- Keep the application synthetic-data-only and loopback-only.
- Validate and authorize edits in the backend service; do not rely on UI hiding.
- Keep appointment and history foreign keys attached to the same patient ID.
- Use transaction-safe service methods, parameterized SQL, and temporary-database tests.

## Current implementation note

The active project now uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and report prompts in `prompts/`. The staff UI can show the LangGraph Mermaid workflow. Receptionist activity reports use a selected local date range; Triage and clinician reports are scoped to one visit. Reports are editable drafts saved to SQLite only after staff select Save report. This note describes the current implementation; the historical plan/spec above records earlier design context. Deployment remains a separate action requiring explicit authorization.
