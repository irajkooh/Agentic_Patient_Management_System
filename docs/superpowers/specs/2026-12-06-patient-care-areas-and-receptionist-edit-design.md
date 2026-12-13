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

The current project uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and prompts in `prompts/`. Patient visit summaries show only the signed-in patient's diagnosis name and ICD-10 code, medication directions, pharmacy address, and clinician-entered test results; encounter notes and Triage measurements remain private. A receptionist-created profile links to a patient login automatically when first name, last name, date of birth, and email match one unique profile; partial or ambiguous matches are not linked. Medication Instructions are optional; the other medication fields are required when a medication is entered. The clinician's Close window button activates after saving the visit and completing required pharmacy fields; any entered medication orders must be sent before the window closes. The default database contains no patient, appointment, or visit rows; staff accounts are retained, and the seeded Primary Care clinician `jordan` is named Jordan Ellis. Booking calendars gray out weekends, observed U.S. federal holidays, and clinic closure dates, and the slot selector stays disabled for closed dates. This note describes current behavior; the plan/spec above preserves historical design context. Deployment still requires explicit authorization.
