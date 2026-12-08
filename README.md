# Patient Management Demo

A local workflow demonstration for fictional clinic staff. It covers staff sign-in, role-based screens, synthetic patient registration, appointment booking, rooming, clinician encounter documentation, follow-up/referral planning, checkout, appointment confirmations, and audit events.

> **Demo only:** This application is not designed, reviewed, or approved for real patient information or clinical use. Use fictional data only. Do not expose it to the public internet or deploy it. Optional local-network access uses unencrypted HTTP and should only be used on a trusted Wi-Fi network.

## Run locally

Requires Python 3.11 or newer. The app uses only the Python standard library.

From this project directory:

```bash
python3 -m Backend.server
```

The launcher stops existing instances of this demo on its TCP ports, then opens [http://127.0.0.1:8765](http://127.0.0.1:8765) automatically. It stops only processes identified as this project; unrelated apps are left running, and a conflict on the configured port is reported. The server binds to loopback only. It creates `Data/demo.sqlite3` on first run; that local database is ignored by Git.

## Local Ollama assistant

Staff can use Ollama for appointment-message drafts, patient-friendly visit-summary drafts, clinician note structuring, referral-letter drafts, aggregate scheduling summaries, and questions about the documented app workflow. Signed-in patients can also ask appointment and portal questions or choose from ten common FAQs. These features call the Ollama API on the same computer; they do not use a hosted AI service. Start Ollama and download the default model once:

```bash
ollama pull llama3.2
```

Then start the app with:

```bash
OLLAMA_MODEL=llama3.2 python3 -m Backend.server
```

`OLLAMA_HOST` defaults to `http://127.0.0.1:11434` and may point only to a loopback Ollama service. `OLLAMA_MODEL` defaults to `llama3.2`; set it to the exact local model name you installed. The AI panels report when Ollama is offline or the model is missing. Generated staff text is not saved or sent automatically. Review every draft before using it. Operational summaries use aggregate counts; workflow search only uses `_process_steps.txt`. The patient chat uses the current question and a fixed list of portal FAQs; it does not load patient records or conversation history, and it cannot provide medical advice.

The app remains a synthetic-data demonstration. Do not enter names, health details, or other real patient information into the patient chat or any other model feature. The chat directs medical and emergency questions to the care team or local emergency services. Local inference does not make this application suitable for clinical use or production.

### Open the demo on an iPhone or another device on your Wi-Fi

By default, the demo remains available only on the Mac. To opt in to local-network access, stop the current run and start it from Terminal with:

```bash
HOST=0.0.0.0 python3 -m Backend.server
```

The startup message prints the Mac's Wi-Fi address. On the iPhone, join the same trusted Wi-Fi network and open `http://<Mac-Wi-Fi-IP>:8765` in Safari (use the address printed by the server). If macOS asks whether Python may accept incoming connections, allow it on private networks. Do not enable router port forwarding or use this mode on public Wi-Fi. Return to the default loopback-only mode by starting without `HOST=0.0.0.0`.

## Fictional demo accounts

All accounts use the password `demo-only-change-me`.

| Username | Sample name | Role |
|---|---|---|
| `morgan` | Morgan Example | Administrator |
| `riley` | Riley Sample | Receptionist |
| `jordan` | Jordan Demo | Clinician |

The seeded sample patient is Taylor Test. All sample names, contact details, notes, and records are synthetic.

## Appointment availability and confirmations

The receptionist selects a clinician and date; the app displays currently open 30-minute weekday slots. Clinic hours default to 9:00 AM–5:00 PM, Monday through Friday, using the computer's local time. The server checks availability again inside the booking transaction, so a slot taken by another request cannot be double-booked. Rescheduling opens a date and available-time picker, and checks the selected slot again in the reschedule transaction. Saving updates the appointment's time atomically, which releases the previous slot for another patient.

In Book a visit, the patient picker starts empty. Receptionists can search by name, phone, email, or area of care. Selecting a patient shows their areas and matching clinicians. Staff and patient booking forms offer visit-type choices such as new consultation, follow-up, routine checkup, specialist consultation, results review, urgent visit, and other.

Patients need an email address on their synthetic profile. When a slot is booked or rescheduled, the app queues a minimal confirmation containing the clinician and date/time; it does not include the visit reason or clinical notes. SMTP delivery is attempted only when configured. Without SMTP, the app explicitly reports that the email was not sent. If the SMTP server rejects or cannot send it, the appointment remains booked and the app reports a failed email.

Patient identity is unique by case-folded, whitespace-normalized first name, last name, and date of birth; specialty does not create a separate identity. Registration also blocks a matching normalized email address or phone number. The receptionist screen shows a blocking notice and directs staff to use the existing profile. The service checks again inside the write transaction, and SQLite enforces the name/date-of-birth key. A patient's care specialty can be changed on the existing profile or while booking; there is no “add anyway” duplicate override.

The app opens the browser automatically when started. Set `OPEN_BROWSER=false` to disable that for headless use.

## Specialty-based doctor selection

The demo includes Primary Care, Cardiology, Dermatology, Neurology, and Orthopedics as selectable areas of care. The local demo database ensures each area has an active sample clinician unless clinic staff already provide one. Administrators can add more clinicians and choose their specialty. A patient has one profile and can have multiple areas of care. Registering the same patient under a new area adds that area to the existing profile; the receptionist's Book a visit patient picker shows one selectable patient-area option for each linked area. The selected area filters the recommended doctors. Receptionists can edit patient identity, contact details, care areas, and the default area from the patient directory; edits retain the same patient ID and linked appointments. Patients can also create a password-protected portal account, choose a default area, and book with matching doctors and available times themselves.

The selected area is a patient preference, not a diagnosis or automated medical recommendation. Patients can see only their own profile and appointments; patient accounts cannot access staff screens, other patient records, or clinical notes. Existing staff-created patient profiles can be connected to a portal account only by entering a one-time verification code sent to the profile's email address. This linking flow requires SMTP configuration; if email delivery is unavailable, the patient must ask clinic staff for help. Self-service signup responses do not disclose whether a matching profile exists.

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
| `APPOINTMENT_MINUTES` | `30` | Slot length |
| `OPEN_BROWSER` | `true` | Automatically open the local app |

Set both SMTP username and password, or neither. Keep credentials in local environment variables or a secret manager; never commit them. This demo does not load a `.env` file automatically.

## Rooming, clinician visit, plan, and checkout

Rooming is available from 2 hours before through 2 hours after the scheduled appointment time; both the interface and service enforce this local-time window. Within that window, reception confirms the patient and appointment and records the visit reason and any entered vitals. The assigned clinician reviews prior notes, appointments, and rooming vitals, then records an assessment and encounter note. The clinician may add follow-up or referral items. Reception staff can complete checkout after rooming and clinician documentation, with or without written patient instructions. Visits with a checkout record display as completed.

These steps are a synthetic workflow demonstration only. Do not enter real patient information or use the records for clinical decisions.

## Role capabilities

- **Administrator:** creates staff accounts and reviews audit events. This role does not access the patient directory or clinical notes.
- **Receptionist:** registers patients, views the directory, books and changes appointments, rooms patients, and completes checkout.
- **Clinician:** views assigned patients and appointments, reviews patient history, documents encounters, and records follow-up or referral items.

Authorization is enforced by backend services as well as reflected in the interface. The API uses HTTP, short-lived HttpOnly/SameSite session cookies, and same-origin checks for browser POSTs. It binds to loopback by default; optional local-network mode is unencrypted and only for synthetic-data testing on trusted Wi-Fi. This is a learning/demo implementation, not a security review or production control set.

## Verify

```bash
python3 -m unittest discover -s tests -v
```

Tests use temporary SQLite databases and synthetic records. They do not read or modify `Data/demo.sqlite3`.

## Project boundaries

- `Frontend/`: browser UI; communicates only through JSON endpoints.
- `Backend/availability.py`: weekday slot generation and clinic-hours configuration.
- `Backend/mailer.py`: SMTP message delivery; no SMTP connection is made by default.
- `Backend/service.py`: shared role checks, booking validation, transactional SQLite persistence, and audit events.
- `Backend/rooming.py`: receptionist confirmation, visit reason, and vitals capture.
- `Backend/clinician_visit.py`: assigned-clinician history review and encounter documentation.
- `Backend/plan_followup.py`: follow-up and referral records.
- `Backend/checkout.py`: checkout instructions and visit completion.
- `Backend/server.py`: loopback HTTP server by default, optional trusted-LAN binding, session cookies, API routing, browser launch, and static asset delivery.
- `tests/`: service and HTTP integration tests.

There are no LLM, agent, model, cloud, or external storage components in this demo.
