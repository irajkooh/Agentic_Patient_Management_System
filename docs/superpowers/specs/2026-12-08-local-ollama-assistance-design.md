# Local Ollama assistance design

## Intent
Add the six previously discussed AI uses to the local Patient Management System: patient-message drafts, patient-friendly visit summaries, clinician-note structuring, referral-letter drafts, aggregate operational summaries, and app-workflow help search. The signed-in patient portal also includes an Ollama FAQ chat with ten selectable appointment and portal questions.

## Constraints and safety
- Use the local Ollama HTTP API only; host and model are configurable. No hosted model, agent actions, automatic writes, or automatic message delivery.
- Keep the existing synthetic-data-only demo warning and rule. Never enter real patient information.
- Enforce role and appointment ownership in backend routes. Audit AI feature use without logging prompts or generated text.
- Every clinical result is an editable draft; clinicians review it. No diagnosis/treatment recommendations. Operational AI sees aggregate counts only. Workflow search answers from `_process_steps.txt`, not medical guidance.
- Patient chat is available only to authenticated portal users. It receives only the current question and fixed portal FAQs, never patient records or prior chat history. It declines medical and emergency advice and warns users not to submit identifying or health information.

## Approaches considered
- Use one local Ollama adapter with task-specific, role-checked handlers and existing UI dialogs. Chosen because all features share one local runtime and the app already has a single JSON API.
- Call Ollama directly from browser code. Rejected because it exposes the model endpoint and bypasses backend role checks.
- Add hosted AI or an agent workflow. Rejected because the user specifically requested Ollama and the project is local-only.

## Design
Add `Backend/ollama_ai.py` for the local REST client and task handlers. Configure with `OLLAMA_HOST` and `OLLAMA_MODEL`; report service/model readiness in UI. Add authenticated API operations for the six tasks. Add role-specific forms/buttons and display outputs as drafts that require explicit human action. Keep existing clinical save/checkout and mail-sending paths unchanged.

## Acceptance
The staff tasks and patient FAQ chat are reachable from appropriate authenticated screens, require local Ollama, enforce staff roles and clinician appointment ownership, avoid persisting AI output, and return a clear offline/model-not-ready message. Patient chat is limited to portal help and the approved FAQ content.

## Current implementation note

The current project uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and prompts in `prompts/`. Patient visit summaries show only the signed-in patient's diagnosis name and ICD-10 code, medication directions, pharmacy address, and clinician-entered test results; encounter notes and Triage measurements remain private. A receptionist-created profile links to a patient login automatically when first name, last name, date of birth, and email match one unique profile; partial or ambiguous matches are not linked. Medication Instructions are optional; the other medication fields are required when a medication is entered. The clinician's Close window button activates after saving the visit and completing required pharmacy fields; any entered medication orders must be sent before the window closes. The default database contains no patient, appointment, or visit rows; staff accounts are retained, and the seeded Primary Care clinician `jordan` is named Jordan Ellis. Booking calendars gray out weekends, observed U.S. federal holidays, and clinic closure dates, and the slot selector stays disabled for closed dates. This note describes current behavior; the plan/spec above preserves historical design context. Deployment still requires explicit authorization.
