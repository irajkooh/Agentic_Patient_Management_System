# Unique Patient Records — Design

## Intent

Keep one patient profile per normalized first name, last name, and date of birth, regardless of area of care. A specialty change updates the existing profile; it never creates another patient. Registration must not offer a way to override a duplicate warning.

## Scope and behavior

- Apply the rule to receptionist registration, patient self-signup, API calls, and direct service writes.
- Normalize names by case-folding and collapsing whitespace. Match the date of birth exactly. Specialty, email casing, phone formatting, and confirmation flags do not bypass the identity rule.
- Continue treating a matching email or phone as a possible duplicate and block new staff registration. Patient signup stays non-enumerating and never creates a second profile on a possible match.
- Add a SQLite uniqueness guard as a second line of protection.
- During migration, combine existing duplicate profiles into the record with the most linked history. Repoint appointments, visit notes, patient sessions, portal accounts, and patient audit references before removing redundant rows. Preserve the chosen profile's care specialty and all appointment/audit history.
- Never merge profiles with conflicting linked patient accounts automatically; stop migration before any changes and surface a clear error for manual resolution.

## Approaches

1. **Ask staff whether to create another record:** rejected because it still permits duplicates.
2. **Block duplicates in the form only:** rejected because API and service calls could bypass it.
3. **Block in shared service logic and enforce a database uniqueness index (chosen):** covers every registration path and prevents race or bypass inserts.

## Constraints

- Synthetic data only; never print patient details in migration diagnostics.
- Perform existing-record consolidation in one transaction and preserve appointment and audit references.
- Use the current Python standard-library, SQLite, vanilla JavaScript, and unittest stack.
- Existing exact name/date-of-birth matches are the deduplication key; specialty is not part of patient identity.

## Current implementation note

The current project uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and prompts in `prompts/`. Patient visit summaries show only the signed-in patient's diagnosis name and ICD-10 code, medication directions, pharmacy address, and clinician-entered test results; encounter notes and Triage measurements remain private. A receptionist-created profile links to a patient login automatically when first name, last name, date of birth, and email match one unique profile; partial or ambiguous matches are not linked. Medication Instructions are optional; the other medication fields are required when a medication is entered. The clinician's Close window button activates after saving the visit and completing required pharmacy fields; any entered medication orders must be sent before the window closes. The default database contains no patient, appointment, or visit rows; staff accounts are retained, and the seeded Primary Care clinician `jordan` is named Jordan Ellis. Booking calendars gray out weekends, observed U.S. federal holidays, and clinic closure dates, and the slot selector stays disabled for closed dates. This note describes current behavior; the plan/spec above preserves historical design context. Deployment still requires explicit authorization.
