---
title: Agentic Patient Management System
sdk: gradio
app_file: app.py
hardware: zero-a10g
python_version: "3.12"
---

# Agentic Patient Management System

A local workflow demonstration for fictional clinic staff. It covers staff sign-in, role-based screens, synthetic patient registration, appointment booking, Medical Assistant Triage, clinician encounter documentation, follow-up/referral planning, checkout, appointment confirmations, and audit events.

> **Synthetic-data demo only.** This application is not designed, reviewed, or approved for real patient information or clinical use. Never enter real patient information. The Hugging Face Space creates a temporary SQLite database and may restart at any time. Use fictional data only; do not use it for clinical care.

## Run locally

Requires Python 3.11 or newer and `uv`. LangGraph is a runtime dependency; Ollama is required for agent report generation.

From this project directory, create the project virtual environment and start the app:

```bash
uv sync
source .venv/bin/activate
python -m Backend.server
```

`uv sync` creates the local `.venv` from `pyproject.toml` and `uv.lock` and installs LangGraph. Activate it before using `python`. The HTTP server and SQLite storage use the Python standard library; agent graphs use LangGraph, and model calls use local Ollama.

The launcher stops existing instances of this demo on its TCP ports, then opens [http://127.0.0.1:8765](http://127.0.0.1:8765) automatically. It stops only processes identified as this project; unrelated apps are left running, and a conflict on the configured port is reported. The server binds to loopback only. It creates `Data/demo.sqlite3` on first run; that local database is ignored by Git.

## Deploy to Hugging Face Spaces

This repository is configured for the Gradio ZeroGPU Space `irajkoohi/Agentic_Patient_Management_System`. The deployment workflow is manual (`workflow_dispatch`) and targets this Space. Keep the Space on ZeroGPU; free CPU Basic Gradio and Docker Spaces require a paid plan.

The hosted app keeps the existing clinic server behind a Gradio front door and starts a private Ollama CPU service inside the Space. The Space installs the Debian `zstd` package required by Ollama’s installer. On first startup it installs Ollama and downloads the `llama3.2` model; startup can take several minutes. The model and SQLite database live in temporary Space storage, so Hugging Face may need to download them again after a container restart. The patient chat sends each selected FAQ question to Ollama for a generated answer. Never use this hosted synthetic-data app with real patient information.

To reduce idle sleep, schedule a free external HTTP check every 10 minutes to `<your-space-url>/health`. If the Space is private, the check also needs an HF read token scoped to that Space; store it only in the check service's secret/header settings, never in this repository.

## LangGraph process agents and reports

LangGraph agents live in `Agents/`, with shared graph construction in `Helpers/` and editable prompt files in `prompts/`. The workflow has one agent for each process: availability and receptionist activity, Medical Assistant Triage, clinician visit, plan and follow-up, and checkout. The public toggle in the page header displays or hides the LangGraph Mermaid diagram before or after sign-in. The browser loads its same-origin source from `Frontend/workflow.mmd`; update that file from `Agents/workflow_graph.py` whenever the workflow changes.

Receptionists can generate activity reports for a chosen local date range. Medical Assistants can generate Triage reports for a visit, and assigned clinicians can generate diagnosis and medication reports for their visits. Reports appear as formatted, readable sections with editable fields; the UI does not show the underlying JSON. Each report identifies its ID, creator, and local date/time. Staff can save a draft, load it later, or delete it. Each newly generated report is a separate saved record, even if another report has the same date range or visit. Saving a loaded report updates only that report. Each account can list, load, edit, and delete only its own reports; the server enforces this for all three report types. Generation uses local Ollama through LangGraph and does not change appointments or clinical records. Source records remain authoritative, and generated report text must be reviewed before use.

The UI provides a saved-report list for each staff report type. Ollama must be running with the configured model to generate a draft. Saved reports can be opened and edited without regenerating them, and deleted by their creator.

## Local Ollama assistant

Staff can use Ollama for appointment-message drafts, patient-friendly visit-summary drafts, clinician note structuring, referral-letter drafts, aggregate scheduling summaries, and questions about the documented app workflow. Signed-in patients can also ask appointment and portal questions or choose from ten common FAQs. Locally, these features call the Ollama API on the same computer. In the Hugging Face Space, the FAQ requests use the Ollama service running inside the container. Start Ollama and download the default model once:

```bash
ollama pull llama3.2
```

Then start the app with:

```bash
source .venv/bin/activate
OLLAMA_MODEL=llama3.2 python -m Backend.server
```

`OLLAMA_HOST` defaults to `http://127.0.0.1:11434` and may point only to a loopback Ollama service. `OLLAMA_MODEL` defaults to `llama3.2`; set it to the exact local model name you installed. The AI panels report when Ollama is offline or the model is missing. Patient chat requests are not answered from a static FAQ when Ollama is unavailable; the app reports that Ollama could not answer. Generated staff text is not saved or sent automatically. Review every draft before using it. Operational summaries use aggregate counts; workflow search only uses `_process_steps.txt`. The patient chat uses the current question and a fixed list of portal FAQs; it does not load patient records or conversation history, and it cannot provide medical advice.

The app remains a synthetic-data demonstration. Do not enter names, health details, or other real patient information into the patient chat or any other model feature. The chat directs medical and emergency questions to the care team or local emergency services. Local inference does not make this application suitable for clinical use or production.

### Open the demo on an iPhone or another device on your Wi-Fi

By default, the demo remains available only on the Mac. To opt in to local-network access, stop the current run and start it from Terminal with:

```bash
source .venv/bin/activate
HOST=0.0.0.0 python -m Backend.server
```

The startup message prints the Mac's Wi-Fi address. On the iPhone, join the same trusted Wi-Fi network and open `http://<Mac-Wi-Fi-IP>:8765` in Safari (use the address printed by the server). If macOS asks whether Python may accept incoming connections, allow it on private networks. Do not enable router port forwarding or use this mode on public Wi-Fi. Return to the default loopback-only mode by starting without `HOST=0.0.0.0`.

## Fictional demo accounts

The staff sign-in page has separate account dropdowns for Receptionists, Medical Assistants, Clinicians, and Administrators. All seeded accounts initially use the password `demo-only-change-me`. Staff and patient portal users can change their own password after signing in; the current password is required, and a new password must have at least 12 characters. Patients who forget their password can request a one-time code by email. Reset emails require SMTP to be configured; if no code arrives, the patient should contact clinic staff. Staff who forget a password can ask an administrator to set a temporary password from Staff accounts, then change it after signing in.

| Username | Sample name | Role |
|---|---|---|
| `morgan` | Morgan Example | Administrator |
| `riley` | Riley Sample | Receptionist |
| `casey` | Casey Sample | Receptionist |
| `avery` | Avery Medical Assistant | Medical Assistant |
| `demo_medical_assistant_2` | Riley Medical Assistant | Medical Assistant |
| `jordan` | Jordan Ellis | Primary Care clinician |
| `demo_primary_care_2` | Sam Primary Care | Primary Care clinician |
| `demo_cardiology` / `demo_cardiology_2` | Casey Cardiology / Avery Cardiology | Cardiology clinicians |
| `demo_dermatology` / `demo_dermatology_2` | Dana Dermatology / Morgan Dermatology | Dermatology clinicians |
| `demo_neurology` / `demo_neurology_2` | Noor Neurology / Cameron Neurology | Neurology clinicians |
| `demo_orthopedics` / `demo_orthopedics_2` | Alex Orthopedics / Taylor Orthopedics | Orthopedics clinicians |

The database starts with no patients, appointments, visits, or patient portal accounts. Add your own fictional patient records through the app. It seeds at least two receptionist accounts, two Medical Assistant accounts, and two clinician choices for every listed specialty. All seeded staff accounts initially use the password `demo-only-change-me`. Existing local staff accounts are preserved; seed accounts are added only as needed.

## Appointment availability and confirmations

The receptionist selects a clinician and date; the app displays currently open 30-minute slots. Saturdays, Sundays, observed U.S. federal holidays, and any clinic-specific closure dates are grayed out in the date picker; the slot picker stays disabled and identifies a closure if a closed date is selected. The server rejects bookings and reschedules on closed dates too. Clinic hours default to 9:00 AM–5:00 PM, Monday through Friday, using the computer's local time. The server checks availability again inside the booking transaction, so a slot taken by another request cannot be double-booked. Rescheduling uses the same closed-date rules and rechecks the slot in the reschedule transaction. Saving updates the appointment's time atomically, which releases the previous slot for another patient.

In Book a visit, the patient picker starts empty. Receptionists can search by name, phone, email, or area of care. Selecting a patient shows their areas and matching clinicians. Staff and patient booking forms offer visit-type choices such as new consultation, follow-up, routine checkup, specialist consultation, results review, urgent visit, and other.

Patients need an email address on their synthetic profile. When a slot is booked or rescheduled, the app queues a minimal confirmation containing the clinician and date/time; it does not include the visit reason or clinical notes. SMTP delivery is attempted only when configured. Without SMTP, the app explicitly reports that the email was not sent. If the SMTP server rejects or cannot send it, the appointment remains booked and the app reports a failed email.

Patient identity is unique by case-folded, whitespace-normalized first name, last name, and date of birth; specialty does not create a separate identity. Registration also blocks a matching normalized email address or phone number. The receptionist screen shows a blocking notice and directs staff to use the existing profile. The service checks again inside the write transaction, and SQLite enforces the name/date-of-birth key. A patient's care specialty can be changed on the existing profile or while booking; there is no “add anyway” duplicate override.

The app opens the browser automatically when started. Set `OPEN_BROWSER=false` to disable that for headless use.

## Specialty-based doctor selection

The demo includes Primary Care, Cardiology, Dermatology, Neurology, and Orthopedics as selectable areas of care, with at least two active selectable clinicians per area. Administrators can add more clinicians and choose their specialty. A patient has one profile and can have multiple areas of care. Registering the same patient under a new area adds that area to the existing profile; the receptionist's Book a visit patient picker shows one selectable patient-area option for each linked area. The selected area filters the recommended doctors. Receptionists can edit patient identity, contact details, care areas, and the default area from the patient directory; edits retain the same patient ID and linked appointments. Patients can also create a password-protected portal account, choose a default area, and book with matching doctors and available times themselves.

The selected area is a patient preference, not a diagnosis or automated medical recommendation. Patients can see only their own profile, appointments, and saved patient-facing visit details: diagnosis name and ICD-10 code, medication directions, pharmacy address, and test name/result/date. The portal does not expose clinician encounter notes, Triage measurements, or other patients' records. When reception has already created a patient profile, the patient creates a portal account by entering the same first name, last name, date of birth, and email. When those four details match one unique profile, signup automatically links the portal account to that profile; partial or ambiguous matches are not linked. Signup responses do not disclose whether a matching profile exists.

All record tables across receptionist, clinician, administrator, and patient workspaces provide a filter field for each data column. Click any column heading to sort ascending, then click it again to reverse the order. Filters can be combined and cleared independently; available record counts show how many rows match.

Configure these process environment variables before starting the app to enable sending:

| Variable | Default | Purpose |
|---|---:|---|
| `SMTP_HOST` | unset | SMTP server; required |
| `SMTP_PORT` | `587` | SMTP port |
| `SMTP_FROM` | unset | Sender address; required |
| `SMTP_USERNAME` | unset | SMTP account, if needed |
| `SMTP_PASSWORD` | unset | SMTP password, if needed |
| `SMTP_STARTTLS` | `true` | Use STARTTLS; set false for implicit TLS |
| `SMTP_TIMEOUT_SECONDS` | `10` | Connection timeout |
| `CLINIC_OPEN_TIME` | `09:00` | Local opening time, 24-hour clock |
| `CLINIC_CLOSE_TIME` | `17:00` | Local closing time, 24-hour clock |
| `CLINIC_HOLIDAYS` | unset | Extra clinic closure dates, comma-separated `YYYY-MM-DD` values |
| `APPOINTMENT_MINUTES` | `30` | Slot length |
| `OPEN_BROWSER` | `true` | Automatically open the local app |

Set both SMTP username and password, or neither. Keep credentials in local environment variables or a secret manager; never commit them. This demo does not load a `.env` file automatically.

Observed U.S. federal holidays close the schedule automatically. Add local holidays or other clinic closure days with `CLINIC_HOLIDAYS`, for example `2026-12-24,2026-12-31`.

## Triage, clinician visit, plan, and checkout

Medical Assistants use the Triage queue to confirm the patient and appointment, capture the visit reason and available vitals, and check in the patient. Triage is available at any time for active appointments; there is no time window. Only the Medical Assistant role can view the Triage queue or submit Triage. After Triage, the assigned clinician reviews prior notes, appointments, and Triage details, then records a diagnosis and medication details. Medication Instructions are optional; the other medication fields must be complete when a medication is entered. A pharmacy order can be saved with a U.S. pharmacy address, but the app does not transmit prescriptions. The clinician can close the visit window after saving the visit and completing the required pharmacy address; any unsaved medication orders must be sent first. The clinician may add follow-up or referral items. Reception staff can complete checkout after Triage and clinician documentation, with or without written patient instructions. Visits with a checkout record display as completed.

These steps are a synthetic workflow demonstration only. Do not enter real patient information or use the records for clinical decisions.

## Role capabilities

- **Administrator:** creates staff accounts and reviews audit events. This role does not access the patient directory or clinical notes.
- **Receptionist:** registers patients, views the directory, books and changes appointments, reviews appointment activity, and completes checkout.
- **Medical Assistant:** views the Triage queue and records patient confirmation, visit reason, and vitals for active visits.
- **Clinician:** views assigned patients and appointments, reviews patient history, documents encounters, and records follow-up or referral items.

Each appointment's Activity view shows recorded actions, staff names, and timestamps to Receptionists and Administrators. Authorization is enforced by backend services as well as reflected in the interface. The API uses HTTP, short-lived HttpOnly/SameSite session cookies, and same-origin checks for browser POSTs. It binds to loopback by default; optional local-network mode is unencrypted and only for synthetic-data testing on trusted Wi-Fi. This is a learning/demo implementation, not a security review or production control set.

## Runtime validation

The app enforces rules on backend requests, independently of the browser interface. `Backend/service.py` checks staff roles, patient identity, and booking or rescheduling availability. `Backend/triage.py` restricts Triage to Medical Assistants and validates patient confirmation and vital measurements. `Backend/clinician_visit.py` checks clinician assignment, diagnosis and medication fields, and that pharmacy orders match a saved visit. Workflow state checks also run in `Backend/plan_followup.py` and `Backend/checkout.py`.

## Project boundaries

- `Frontend/`: browser UI; communicates only through JSON endpoints. Mermaid is served locally from `Frontend/mermaid.min.js`.
- `Backend/availability.py`: weekday slot generation and clinic-hours configuration.
- `Backend/mailer.py`: SMTP message delivery; no SMTP connection is made by default.
- `Backend/service.py`: shared role checks, booking validation, transactional SQLite persistence, and audit events.
- `Backend/triage.py`: Medical Assistant Triage, patient confirmation, visit reason, and vitals capture.
- `Backend/clinician_visit.py`: assigned-clinician history review, diagnosis and medication validation, and pharmacy orders.
- `Backend/plan_followup.py`: follow-up and referral records.
- `Backend/checkout.py`: checkout instructions and visit completion.
- `Backend/server.py`: loopback HTTP server by default, optional trusted-LAN binding, session cookies, API routing, browser launch, and static asset delivery.
- `app.py`: Hugging Face Gradio ZeroGPU entrypoint and loopback reverse proxy for the existing clinic server.
- `LLMs/ollama_ai.py`: loopback-only Ollama client and clinician-reviewed AI features.
- `Agents/`: one LangGraph agent per workflow process and the end-to-end process graph.
- `Helpers/langgraph_agents.py`: shared LangGraph report graph and structured report handling.
- `prompts/`: editable, process-specific report instructions.
- `Backend/reporting.py`: role checks, report inputs, SQLite report persistence, and report access rules.

The app uses Ollama with a locally running `llama3.2` model for generated drafts and portal answers. It does not send prompts to a hosted AI service. Hugging Face Space files and the database are temporary and may be reset.
