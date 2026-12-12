# Unique Patient Records — Design

## Intent

Keep one patient profile per normalized first name, last name, and date of birth, regardless of area of care. A specialty change updates the existing profile; it never creates another patient. Registration must not offer a way to override a duplicate warning.

## Scope and behavior

- Apply the rule to receptionist registration, patient self-signup, API calls, and direct service writes.
- Normalize names by case-folding and collapsing whitespace. Match the date of birth exactly. Specialty, email casing, phone formatting, and confirmation flags do not bypass the identity rule.
- Continue treating a matching email or phone as a possible duplicate and block new staff registration. Patient signup stays non-enumerating and never creates a second profile on a possible match.
- Add a SQLite uniqueness guard as a second line of protection.
- During migration, combine existing duplicate profiles into the record with the most linked history. Repoint appointments, visit notes, pending link verification, and patient audit references before removing redundant rows. Preserve the chosen profile's care specialty and all appointment/audit history.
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

The active project now uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and report prompts in `prompts/`. The staff UI can show the LangGraph Mermaid workflow. Receptionist activity reports use a selected local date range; Triage and clinician reports are scoped to one visit. Reports are editable drafts saved to SQLite only after staff select Save report. This note describes the current implementation; the historical plan/spec above records earlier design context. Deployment remains a separate action requiring explicit authorization.
