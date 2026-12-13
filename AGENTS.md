# Patient management demo instructions

- This is a local demonstration with synthetic data only. Never enter, commit, or test with real patient data.
- Keep the frontend, HTTP/API layer, and service/data layer separate. The browser must use the documented JSON API; do not import backend implementation into frontend code.
- Enforce role authorization in the service layer, not only by hiding UI controls.
- Patient portal responses may show only the signed-in patient's own diagnosis name and ICD-10 code, medication directions, pharmacy address, and clinician-entered test results. Never expose clinician encounter notes, Triage measurements, or another patient's records through patient APIs.
- Automatically link patient self-signup to a receptionist-created profile only when first name, last name, date of birth, and email all match one unique profile (names are case-folded and whitespace-normalized; email is case-insensitive). Never link on a partial match or when multiple profiles match. Create a new patient profile only when there are no possible matches. Do not expose match details to unauthenticated users.
- Require all structured medication fields except `instructions`; instructions may be null. Keep the clinician Close window action dependent on a saved visit and complete pharmacy details, and prevent closing while named medication orders remain unsaved.
- Bind the demo server to loopback by default. Allow local-network binding only through an explicit HOST=0.0.0.0 opt-in for trusted Wi-Fi testing; do not add public-internet access, router port forwarding, or external database setup to this demo. Keep deployment manual and do not publish without explicit authorization. Keep the UI warning that local-network HTTP is unencrypted and use synthetic data only.
- Do not log request bodies, passwords, session tokens, or patient details.
- Use parameterized SQL. Keep password hashes and hashed session tokens; never store plaintext passwords or session tokens.
- Enforce validation and authorization in the application services and API handlers. Do not rely on UI-only checks.
- Patient identity is case-folded, whitespace-normalized first name + last name + date of birth; specialty never creates a second patient identity. Block matching email/phone records too, and never offer an “add anyway” duplicate override in the UI, API, or service.
- Reuse and update the existing patient profile when identity/contact details change. Keep duplicate validation in the service and the SQLite unique identity index so every registration path enforces it.
- Store multiple areas of care as patient-specialty associations; the booking picker may show patient-area pairs but must submit the same patient ID. Require receptionist authorization for patient profile edits and preserve appointment/history references.
- Keep the SQLite demo database and environment files ignored by Git.
- Keep each workflow's validation in its corresponding backend module so it applies to every API request.
- LangGraph process agents and report generation are explicitly required. Use the local Ollama client only; do not add hosted model providers or autonomous writes to appointments or clinical records.
- Availability must be computed by the backend and revalidated in the same write transaction that creates or reschedules an appointment.
- Gray out weekends, observed U.S. federal holidays, and configured clinic closure dates in appointment calendars. Keep the slot selector disabled and explain the closure on unavailable dates; enforce closure rules on the server too.
- Keep clinic hours and appointment length configurable; use the clinic's configured local time consistently.
- Send confirmation messages only through the mailer interface. Keep SMTP settings in process environment or a secret manager; never store credentials in the database or source.
- Confirmation emails must remain minimal and must not contain visit reasons, clinical notes, or other clinical details.
- The command-line demo should open the local browser by default; retain an environment switch for headless runs.
- Before binding the configured port, stop only an existing process identified as this demo server; leave unrelated listeners running and report the conflict.

## Agent and report architecture

- Keep one LangGraph agent module in `Agents/` for each workflow process: availability, Triage, clinician visit, plan/follow-up, and checkout. Keep shared graph utilities in `Helpers/` and model instructions in `prompts/`.
- Keep `Frontend/workflow.mmd` synchronized with the graph from `Agents/workflow_graph.py`; regenerate it whenever workflow nodes or edges change. Serve the Mermaid source and renderer locally under the existing same-origin content security policy so the public toggle works before sign-in without an API session.
- Generate receptionist activity reports for a local date range; generate Medical Assistant Triage and clinician diagnosis/medication reports per visit. Enforce each role and clinician assignment in backend services.
- Present generated reports as readable, formatted sections with editable fields; never show the underlying JSON in the UI. Identify each report by ID, creator, and local date/time. Persist only after an explicit Save report action. Each newly generated report is a distinct saved record, even when its scope matches another report. Saving a loaded report updates only that report by ID. Each account may list, load, edit, and delete only reports it created; enforce this in backend queries and mutations for Receptionist, Triage, and Clinician reports, and clear report drafts on sign-out. Store structured report data, author, type, scope, and timestamps in SQLite.
- Use only facts from stored synthetic records. Do not infer diagnoses, medications, or treatment. Preserve the database's existing record validation and audit behavior.
- Update README, `_process_steps.txt`, and relevant Markdown/text documentation when workflow agents, prompts, reports, or deployment target changes. Never deploy to GitHub or Hugging Face unless explicitly requested.
