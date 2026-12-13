# Clinical Visit Workflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add rooming, clinician visit, plan/follow-up, and checkout workflows to the synthetic-data clinic demo.

**Architecture:** Four focused backend mixins expose operations to `ClinicService`; the service remains the owner of SQLite connections, authorization, transactions, and audit events. API routes and role-specific UI connect the modules to receptionist and clinician workspaces. Checkout state is stored separately and reflected in appointment responses to preserve the existing appointment status constraint.

**Tech Stack:** Python standard library, SQLite, existing HTTP JSON API, vanilla JavaScript and CSS.

**Spec:** `docs/superpowers/specs/2026-12-06-clinical-visit-workflow-design.md`

## Global Constraints

- Synthetic data only; never enter or commit real patient information.
- Keep frontend, HTTP/API, and service/data layers separate.
- Enforce authorization in the service layer.
- Use parameterized SQL and preserve patient, appointment, and history references.
- Keep the current Python standard-library, SQLite, and vanilla JavaScript stack; add no dependencies.
- Do not change existing notification behavior or add external clinical integrations.

## Review Focus

- Unassigned clinician reads or writes an encounter: deny at the service layer.
- Checkout requested before rooming or clinician documentation: reject without closing the visit.
- Patient or appointment confirmation does not match the appointment relationship: reject without partial check-in.
- Non-numeric, non-finite, or negative optional vital values: reject without partial rooming data.
- No follow-up items: checkout remains allowed after rooming and clinician documentation.

---

### Task 1: Persist encounter workflow data

**Files:**
- Modify: `service.py`

**Interfaces:**
- Add tables `rooming_records`, `clinician_visits`, `visit_plan_items`, and `visit_checkouts`, keyed to existing appointment and patient IDs.
- Each table uses `CREATE TABLE IF NOT EXISTS`; no rebuild of the existing appointments table.
- A checkout row is the durable completion marker.

- [ ] Add idempotent schema creation for all four workflow records, with foreign keys, timestamps, and appropriate per-appointment uniqueness.
- [ ] Add migrations only if required for existing databases; preserve existing appointment and note rows.

### Task 2: Implement rooming

**Files:**
- Create: `rooming.py`
- Modify: `service.py`
- Modify: `server.py`

**Interfaces:**
- Compose `RoomingOperations` into `ClinicService`.
- `record_rooming(actor, appointment_id, patient_id, values) -> dict`: receptionist only; requires both `patient_confirmed` and `appointment_confirmed`; validates patient association, visit reason, and optional finite/non-negative vitals; persists rooming and changes scheduled appointment to checked_in in one transaction.
- `POST /api/appointments/{id}/rooming` dispatches to `record_rooming`.

- [ ] Implement rooming validation, persistence, and audit event in one write transaction.
- [ ] Route rooming requests through the existing authenticated JSON API.

### Task 3: Implement clinician history and visit

**Files:**
- Create: `clinician_visit.py`
- Modify: `service.py`
- Modify: `server.py`

**Interfaces:**
- Compose `ClinicianVisitOperations` into `ClinicService`.
- `get_clinician_history(actor, appointment_id) -> dict`: assigned clinician only; returns prior patient visit notes, prior appointments, prior rooming vitals, and current appointment rooming data.
- `save_clinician_visit(actor, appointment_id, history_reviewed, assessment, note_text) -> dict`: assigned clinician only; requires explicit `history_reviewed=true`, non-empty assessment/note, and a checked-in appointment; one visit record per appointment.
- `GET /api/appointments/{id}/history` and `POST /api/appointments/{id}/visit` dispatch to these methods.

- [ ] Implement assigned-clinician history reads and encounter write validation.
- [ ] Preserve existing visit notes and include them in the history response.

### Task 4: Implement follow-up plan items

**Files:**
- Create: `plan_followup.py`
- Modify: `service.py`
- Modify: `server.py`

**Interfaces:**
- Compose `PlanFollowupOperations` into `ClinicService`.
- `add_plan_item(actor, appointment_id, kind, summary, due_date=None) -> dict`: assigned clinician only; `kind` is `follow_up` or `referral`; non-empty summary required.
- `list_plan_items(actor, appointment_id) -> list[dict]`: assigned clinician or receptionist for a patient on their workspace.
- `GET|POST /api/appointments/{id}/plan` dispatches to list/create operations.

- [ ] Implement follow-up/referral item validation, persistence, and audit events.
- [ ] Expose item list/create through the JSON API.

### Task 5: Implement checkout and completed state

**Files:**
- Create: `checkout.py`
- Modify: `service.py`
- Modify: `server.py`

**Interfaces:**
- Compose `CheckoutOperations` into `ClinicService`.
- `complete_checkout(actor, appointment_id, instructions) -> dict`: receptionist only; requires rooming and clinician visit records; plan items are optional; records instructions and completion timestamp.
- `POST /api/appointments/{id}/checkout` dispatches to `complete_checkout`.
- `list_appointments` returns status `completed` when a checkout record exists; retain stored `appointments.status` values and availability behavior.

- [ ] Enforce prerequisites and persist checkout in one transaction.
- [ ] Include completed state in appointment responses without rebuilding the SQLite appointments table.

### Task 6: Integrate role-specific UI

**Files:**
- Modify: `Frontend/index.html`
- Modify: `Frontend/app.js`
- Modify: `Frontend/styles.css`

**Interfaces:**
- Receptionist rooming UI confirms patient and appointment, records visit reason and optional blood pressure, pulse, temperature, respiratory rate, oxygen saturation, and weight.
- Clinician UI loads prior notes, appointments, and rooming vitals before assessment; records explicit history review, assessment, note, and optional follow-up/referral items.
- Receptionist checkout UI records instructions and completes the encounter; the patient portal displays saved instructions on the completed appointment.
- Browser communicates only through JSON API routes.

- [ ] Replace one-click check-in with rooming entry and render roomed status.
- [ ] Add clinician history, visit documentation, and follow-up/referral controls.
- [ ] Add checkout instructions and completion action; render completed status and hide invalid transitions.
- [ ] Preserve existing patient/appointment actions and role-specific visibility.

### Task 7: Document the encounter lifecycle

**Files:**
- Modify: `README.md`

- [ ] Describe rooming, clinician visit, follow-up planning, checkout, role access, and synthetic-data limitation.
- [ ] Update the feature summary and backend module overview.

## Current implementation note

The current project uses one LangGraph agent per workflow process (`availability`, `triage`, `clinician_visit`, `plan_followup`, and `checkout`), with shared helpers in `Helpers/` and prompts in `prompts/`. Patient visit summaries show only the signed-in patient's diagnosis name and ICD-10 code, medication directions, pharmacy address, and clinician-entered test results; encounter notes and Triage measurements remain private. A receptionist-created profile links to a patient login automatically when first name, last name, date of birth, and email match one unique profile; partial or ambiguous matches are not linked. Medication Instructions are optional; the other medication fields are required when a medication is entered. The clinician's Close window button activates after saving the visit and completing required pharmacy fields; any entered medication orders must be sent before the window closes. The default database contains no patient, appointment, or visit rows; staff accounts are retained, and the seeded Primary Care clinician `jordan` is named Jordan Ellis. Booking calendars gray out weekends, observed U.S. federal holidays, and clinic closure dates, and the slot selector stays disabled for closed dates. This note describes current behavior; the plan/spec above preserves historical design context. Deployment still requires explicit authorization.
