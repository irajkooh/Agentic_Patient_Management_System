# Local Ollama assistance plan

1. Add local-only Ollama client, readiness reporting, role-checked handlers, and non-content audit events.
2. Add authenticated API routes for staff assistance and patient portal FAQ chat, including patient-only access for the latter.
3. Add role-specific UI controls, ten selectable patient FAQ prompts, and clearly labeled outputs; keep generated text out of database writes and email delivery.
4. Document `OLLAMA_HOST`/`OLLAMA_MODEL`, model setup, synthetic-data restriction, medical-question handoff, and manual review behavior.
5. Review the code paths and report verification limits.

## Current implementation note

The active project now uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and report prompts in `prompts/`. The staff UI can show the LangGraph Mermaid workflow. Receptionist activity reports use a selected local date range; Triage and clinician reports are scoped to one visit. Reports are editable drafts saved to SQLite only after staff select Save report. This note describes the current implementation; the historical plan/spec above records earlier design context. Deployment remains a separate action requiring explicit authorization.
