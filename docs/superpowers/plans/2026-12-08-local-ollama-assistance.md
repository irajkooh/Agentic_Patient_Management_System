# Local Ollama assistance plan

1. Add local-only Ollama client, readiness reporting, role-checked handlers, and non-content audit events.
2. Add authenticated API routes for staff assistance and patient portal FAQ chat, including patient-only access for the latter.
3. Add role-specific UI controls, ten selectable patient FAQ prompts, and clearly labeled outputs; keep generated text out of database writes and email delivery.
4. Document `OLLAMA_HOST`/`OLLAMA_MODEL`, model setup, synthetic-data restriction, medical-question handoff, and manual review behavior.
5. Review the code paths and report verification limits.
