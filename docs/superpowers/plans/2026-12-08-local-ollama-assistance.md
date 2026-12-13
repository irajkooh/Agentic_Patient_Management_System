# Local Ollama assistance plan

1. Add local-only Ollama client, readiness reporting, role-checked handlers, and non-content audit events.
2. Add authenticated API routes for staff assistance and patient portal FAQ chat, including patient-only access for the latter.
3. Add role-specific UI controls, ten selectable patient FAQ prompts, and clearly labeled outputs; keep generated text out of database writes and email delivery.
4. Document `OLLAMA_HOST`/`OLLAMA_MODEL`, model setup, synthetic-data restriction, medical-question handoff, and manual review behavior.
5. Review the code paths and report verification limits.

## Current implementation note

The current project uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and prompts in `prompts/`. Patient visit summaries show only the signed-in patient's diagnosis name and ICD-10 code, medication directions, pharmacy address, and clinician-entered test results; encounter notes and Triage measurements remain private. A receptionist-created profile links to a patient login automatically when first name, last name, date of birth, and email match one unique profile; partial or ambiguous matches are not linked. Medication Instructions are optional; the other medication fields are required when a medication is entered. The clinician's Close window button activates after saving the visit and completing required pharmacy fields; any entered medication orders must be sent before the window closes. The default database contains no patient, appointment, or visit rows; staff accounts are retained, and the seeded Primary Care clinician `jordan` is named Jordan Ellis. Booking calendars gray out weekends, observed U.S. federal holidays, and clinic closure dates, and the slot selector stays disabled for closed dates. This note describes current behavior; the plan/spec above preserves historical design context. Deployment still requires explicit authorization.
