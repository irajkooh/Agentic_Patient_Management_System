"""HTTP API and static frontend for the synthetic-data demo."""
from __future__ import annotations

import json
import ipaddress
import os
import re
import socket
import sqlite3
import sys
import threading
import webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .mailer import SMTPMailer, SMTPSettings
from LLMs.ollama_ai import OllamaClient, OllamaFeatures
from .port_manager import stop_existing_demo
from .service import ClinicService, ServiceError


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_ROOT = PROJECT_ROOT / "Frontend"
SESSION_COOKIE = "clinic_session"
PATIENT_SESSION_COOKIE = "patient_session"
HF_SPACE_MODE = os.environ.get("HF_SPACE", "").strip().lower() in {"1", "true", "yes"}
HOSTED_DEMO_MODE = os.environ.get("HOSTED_DEMO", "").strip().lower() in {"1", "true", "yes"}


def _session_cookie(name: str, value: str, max_age: int) -> str:
    if HF_SPACE_MODE:
        attributes = "HttpOnly; SameSite=None; Secure; Partitioned"
    elif HOSTED_DEMO_MODE:
        attributes = "HttpOnly; SameSite=Strict; Secure"
    else:
        attributes = "HttpOnly; SameSite=Strict"
    return f"{name}={value}; {attributes}; Path=/; Max-Age={max_age}"


MAX_REQUEST_BYTES = 1_000_000


def make_server(service: ClinicService, host: str = "127.0.0.1", port: int = 8765,
                frontend_dir: str | Path | None = None, mailer: SMTPMailer | None = None) -> ThreadingHTTPServer:
    """Create the demo server on loopback or all local interfaces when explicitly requested."""
    if host not in {"127.0.0.1", "localhost", "0.0.0.0"}:
        raise ValueError("HOST must be 127.0.0.1, localhost, or 0.0.0.0.")
    static_root = Path(frontend_dir) if frontend_dir else FRONTEND_ROOT
    ai_features = OllamaFeatures(service, OllamaClient())

    class Handler(BaseHTTPRequestHandler):
        server_version = "ClinicDemo/0.1"
        protocol_version = "HTTP/1.0"

        def log_message(self, format: str, *args: object) -> None:
            # Keep patient identifiers and session activity out of server logs.
            return

        def _headers(self, content_type: str, cache: str = "no-store") -> None:
            frame_ancestors = "https://huggingface.co" if HF_SPACE_MODE else "'none'"
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", cache)
            self.send_header("Connection", "close")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; script-src 'self'; style-src 'self'; "
                             f"img-src 'self' data:; base-uri 'none'; frame-ancestors {frame_ancestors}; form-action 'self'")

        def _json(self, status: int, value: object, extra_headers: list[tuple[str, str]] | None = None) -> None:
            body = json.dumps(value, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self._headers("application/json; charset=utf-8")
            for name, value in extra_headers or []:
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _error(self, error: ServiceError) -> None:
            self._json(error.status, {"error": str(error)})

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > MAX_REQUEST_BYTES:
                raise ServiceError("Request body is too large.", 413)
            try:
                value = json.loads(self.rfile.read(length) or b"{}")
            except (json.JSONDecodeError, UnicodeDecodeError):
                raise ServiceError("Request body must be valid JSON.")
            if not isinstance(value, dict):
                raise ServiceError("Request body must be a JSON object.")
            return value

        def _cookie_token(self, name: str = SESSION_COOKIE) -> str | None:
            cookie = SimpleCookie()
            cookie.load(self.headers.get("Cookie", ""))
            morsel = cookie.get(name)
            return morsel.value if morsel else None

        def _actor(self):
            return service.session_user(self._cookie_token())

        def _patient_actor(self):
            return service.patient_session_user(self._cookie_token(PATIENT_SESSION_COOKIE))

        def _same_origin(self) -> bool:
            origin = self.headers.get("Origin")
            if not origin:
                return True
            return urlsplit(origin).netloc == self.headers.get("Host")

        def _static(self, path: str) -> bool:
            names = {"/": "index.html", "/index.html": "index.html",
                     "/app.js": "app.js", "/styles.css": "styles.css",
                     "/mermaid.min.js": "mermaid.min.js",
                     "/workflow.mmd": "workflow.mmd"}
            name = names.get(path)
            if not name:
                return False
            file_path = static_root / name
            try:
                body = file_path.read_bytes()
            except FileNotFoundError:
                self._json(404, {"error": "Page not found."})
                return True
            content_type = ("text/html; charset=utf-8" if name.endswith(".html") else
                            "text/javascript; charset=utf-8" if name.endswith(".js") else
                            "text/plain; charset=utf-8" if name.endswith(".mmd") else
                            "text/css; charset=utf-8")
            self.send_response(200)
            self._headers(content_type, "no-cache")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = True
            return True

        def do_GET(self) -> None:
            parsed = urlsplit(self.path)
            path = parsed.path
            if path == "/health":
                self._json(200, {"status": "ok"})
                return
            if path == "/api/closed-dates":
                try:
                    year = int(parse_qs(parsed.query).get("year", [""])[0])
                    if year < 1900 or year > 2200:
                        raise ValueError
                except ValueError:
                    self._json(400, {"error": "Choose a valid calendar year."})
                    return
                holidays = service.schedule.holiday_dates(year)
                self._json(200, {
                    "holidays": {day.isoformat(): name for day, name in holidays.items()},
                    "closed_dates": service.schedule.closed_dates(year),
                })
                return
            if self._static(path):
                return
            try:
                if path == "/api/login-options":
                    self._json(200, service.list_demo_staff_logins())
                    return
                actor = self._patient_actor() if path.startswith("/api/patient/") else self._actor()
                if path == "/api/patient/me":
                    self._json(200, service.get_patient_profile(actor))
                elif path == "/api/patient/ai/status":
                    service._actor(actor, "patient")
                    self._json(200, ai_features.client.status())
                elif path == "/api/patient/appointments":
                    self._json(200, service.list_patient_appointments(actor))
                elif path == "/api/patient/clinicians":
                    query = parse_qs(parsed.query)
                    self._json(200, service.list_clinicians(actor, query.get("specialty", [None])[0]))
                elif path == "/api/patient/availability":
                    query = parse_qs(parsed.query)
                    username = query.get("clinician_username", [""])[0]
                    slot_date = query.get("date", [""])[0]
                    self._json(200, service.available_slots(actor, username, slot_date))
                elif path == "/api/me":
                    self._json(200, {"user": actor})
                elif path == "/api/ai/status":
                    service._actor(actor, "admin", "receptionist", "clinician")
                    self._json(200, ai_features.client.status())
                elif path == "/api/specialties":
                    self._json(200, service.list_specialties(actor))
                elif path == "/api/patients":
                    self._json(200, service.list_patients(actor))
                elif path == "/api/triage/appointments":
                    self._json(200, service.list_triage_appointments(actor))
                elif path == "/api/reports/appointments":
                    query = parse_qs(parsed.query)
                    report_type = query.get("report_type", [""])[0]
                    self._json(200, service.list_report_appointments(actor, report_type))
                elif path == "/api/appointments":
                    self._json(200, service.list_appointments(actor))
                elif path == "/api/clinicians":
                    query = parse_qs(parsed.query)
                    specialty = query.get("specialty", [None])[0]
                    self._json(200, service.list_clinicians(actor, specialty))
                elif path == "/api/availability":
                    query = parse_qs(parsed.query)
                    username = query.get("clinician_username", [""])[0]
                    slot_date = query.get("date", [""])[0]
                    self._json(200, service.available_slots(actor, username, slot_date))
                elif path == "/api/staff":
                    self._json(200, service.list_staff(actor))
                elif path == "/api/audit":
                    self._json(200, service.list_audit(actor))
                elif path == "/api/workflow/mermaid":
                    self._json(200, {"diagram": service.agent_workflow_mermaid()})
                elif path == "/api/reports":
                    query = parse_qs(parsed.query)
                    report_type = query.get("report_type", [None])[0]
                    self._json(200, service.list_agent_reports(actor, report_type))
                else:
                    reschedule_slots_match = re.fullmatch(r"/api/appointments/(\d+)/availability", path)
                    if reschedule_slots_match:
                        query = parse_qs(parsed.query)
                        slot_date = query.get("date", [""])[0]
                        self._json(200, service.available_reschedule_slots(
                            actor, int(reschedule_slots_match.group(1)), slot_date
                        ))
                    else:
                        appointment_match = re.fullmatch(r"/api/appointments/(\d+)/(history|plan|activity)", path)
                        if appointment_match:
                            appointment_id = int(appointment_match.group(1))
                            action = appointment_match.group(2)
                            if action == "history":
                                self._json(200, service.get_clinician_history(actor, appointment_id))
                            elif action == "activity":
                                self._json(200, service.list_appointment_activity(actor, appointment_id))
                            else:
                                self._json(200, service.list_plan_items(actor, appointment_id))
                        else:
                            match = re.fullmatch(r"/api/patients/(\d+)/notes", path)
                            if match:
                                self._json(200, service.list_notes(actor, int(match.group(1))))
                            else:
                                self._json(404, {"error": "Route not found."})
            except ServiceError as error:
                self._error(error)
            except sqlite3.Error:
                self._json(500, {"error": "The requested data could not be loaded. Please try again."})

        def _deliver_confirmation(self, actor, appointment: dict) -> dict:
            confirmation_id = appointment["confirmation_id"]
            status = "not_configured"
            if mailer is not None:
                try:
                    mailer.send_confirmation(service.get_confirmation(confirmation_id))
                    status = "sent"
                except Exception:
                    # Keep the booking; record a clear failed status without exposing SMTP details.
                    status = "failed"
            service.set_confirmation_status(actor, confirmation_id, status)
            return {**appointment, "confirmation_status": status}

        def do_POST(self) -> None:
            if not self._same_origin():
                self._json(403, {"error": "Cross-origin request denied."})
                return
            path = urlsplit(self.path).path
            try:
                values = self._body()
                if path == "/api/patient/password/reset/request":
                    reset = service.request_patient_password_reset(
                        str(values.get("email", "")), email_delivery_enabled=mailer is not None
                    )
                    if reset:
                        try:
                            mailer.send_patient_password_reset(reset["recipient"], reset["code"])
                        except Exception:
                            service.revoke_patient_password_reset(reset["code"])
                    self._json(202, {"message": "If a patient portal account uses that email, a reset code will be sent when clinic email is enabled. If no code arrives, contact clinic staff."})
                    return
                if path == "/api/patient/password/reset/complete":
                    self._json(200, service.complete_patient_password_reset(
                        str(values.get("email", "")), str(values.get("code", "")),
                        str(values.get("new_password", "")),
                    ))
                    return
                if path == "/api/patient/signup":
                    result = service.begin_patient_signup(values, email_delivery_enabled=mailer is not None)
                    if result["action"] == "verification_sent":
                        try:
                            mailer.send_portal_verification(result["recipient"], result["code"])
                        except Exception:
                            service.revoke_patient_link_code(result["code"])
                    self._json(202, {"message": "Request received. If an account was created, sign in with this email and password. If you already have a clinic profile, check your email for a verification code. If no code arrives, contact clinic staff."})
                    return
                if path == "/api/patient/signup/complete":
                    actor = service.complete_patient_link(
                        str(values.get("email", "")), str(values.get("code", "")),
                        str(values.get("password", "")), str(values.get("care_specialty", "")),
                    )
                    patient_token = service.create_patient_session(actor)
                    self._json(200, {"user": actor}, [
                        ("Set-Cookie", _session_cookie(PATIENT_SESSION_COOKIE, patient_token, 28800)),
                        ("Set-Cookie", _session_cookie(SESSION_COOKIE, "", 0)),
                    ])
                    return
                if path == "/api/patient/login":
                    actor = service.authenticate_patient(str(values.get("email", "")), str(values.get("password", "")))
                    if not actor:
                        raise ServiceError("Email or password is incorrect.", 401)
                    patient_token = service.create_patient_session(actor)
                    self._json(200, {"user": actor}, [
                        ("Set-Cookie", _session_cookie(PATIENT_SESSION_COOKIE, patient_token, 28800)),
                        ("Set-Cookie", _session_cookie(SESSION_COOKIE, "", 0)),
                    ])
                    return
                if path == "/api/login":
                    actor = service.authenticate(str(values.get("username", "")), str(values.get("password", "")))
                    if not actor:
                        raise ServiceError("Username or password is incorrect.", 401)
                    token = service.create_session(actor)
                    self._json(200, {"user": actor}, [
                        ("Set-Cookie", _session_cookie(SESSION_COOKIE, token, 28800)),
                        ("Set-Cookie", _session_cookie(PATIENT_SESSION_COOKIE, "", 0)),
                    ])
                    return
                if path.startswith("/api/patient/"):
                    token = self._cookie_token(PATIENT_SESSION_COOKIE)
                    actor = service.patient_session_user(token)
                else:
                    token = self._cookie_token()
                    actor = service.session_user(token)
                if path == "/api/logout":
                    service.logout(token)
                    self._json(200, {"ok": True}, [
                        ("Set-Cookie", _session_cookie(SESSION_COOKIE, "", 0))
                    ])
                elif path == "/api/patient/logout":
                    service.logout_patient(token)
                    self._json(200, {"ok": True}, [
                        ("Set-Cookie", _session_cookie(PATIENT_SESSION_COOKIE, "", 0))
                    ])
                elif path == "/api/patient/password/change":
                    self._json(200, service.change_patient_password(
                        actor, str(values.get("current_password", "")), str(values.get("new_password", ""))
                    ))
                elif path == "/api/password/change":
                    self._json(200, service.change_staff_password(
                        actor, str(values.get("current_password", "")), str(values.get("new_password", ""))
                    ))
                elif path == "/api/reports/generate":
                    report_type = str(values.get("report_type", ""))
                    self._json(200, service.generate_agent_report(actor, report_type, values, ai_features.client))
                elif path == "/api/reports/save":
                    self._json(200, service.save_agent_report(actor, values))
                elif path == "/api/patient/ai/chat":
                    self._json(200, ai_features.patient_chat(actor, values))
                elif path == "/api/patient/appointments":
                    appointment = service.create_appointment(actor, values)
                    appointment = self._deliver_confirmation(actor, appointment)
                    self._json(201, {"appointment": appointment,
                                     "confirmation_status": appointment["confirmation_status"]})
                elif path.startswith("/api/ai/"):
                    if path == "/api/ai/message":
                        result = ai_features.draft_message(actor, values)
                    elif path == "/api/ai/visit-summary":
                        result = ai_features.visit_summary(actor, values)
                    elif path == "/api/ai/structure-note":
                        result = ai_features.structure_note(actor, values)
                    elif path == "/api/ai/referral":
                        result = ai_features.referral(actor, values)
                    elif path == "/api/ai/operations":
                        result = ai_features.operations(actor)
                    elif path == "/api/ai/workflow-search":
                        result = ai_features.search_procedures(actor, values)
                    else:
                        self._json(404, {"error": "AI feature not found."})
                        return
                    self._json(200, result)
                elif path == "/api/patient/care-specialty":
                    self._json(200, service.update_patient_care_specialty(actor, str(values.get("care_specialty", ""))))
                elif path == "/api/patients":
                    patient = service.create_patient(actor, values)
                    self._json(201 if patient["created"] else 200, patient)
                elif path == "/api/patients/duplicate-check":
                    self._json(200, {"matches": service.find_patient_duplicates(actor, values)})
                elif re.fullmatch(r"/api/patients/(\d+)/update", path):
                    patient_id = int(re.fullmatch(r"/api/patients/(\d+)/update", path).group(1))
                    self._json(200, service.update_patient(actor, patient_id, values))
                elif path == "/api/appointments":
                    appointment = service.create_appointment(actor, values)
                    appointment = self._deliver_confirmation(actor, appointment)
                    self._json(201, {"appointment": appointment,
                                     "confirmation_status": appointment["confirmation_status"]})
                elif path == "/api/staff":
                    self._json(201, service.create_staff(actor, values))
                elif re.fullmatch(r"/api/staff/(\d+)/password/reset", path):
                    staff_id = int(re.fullmatch(r"/api/staff/(\d+)/password/reset", path).group(1))
                    self._json(200, service.reset_staff_password(
                        actor, staff_id, str(values.get("new_password", ""))
                    ))
                else:
                    match = re.fullmatch(r"/api/appointments/(\d+)/(triage|rooming|visit|medication-orders|plan|checkout|notes|reschedule|cancel)", path)
                    if not match:
                        self._json(404, {"error": "Route not found."})
                    else:
                        appointment_id = int(match.group(1))
                        action = match.group(2)
                        if action in {"triage", "rooming"}:
                            result = service.record_triage(actor, appointment_id, values.get("patient_id"), values)
                        elif action == "visit":
                            result = service.save_clinician_visit(
                                actor, appointment_id, values.get("history_reviewed"),
                                values.get("diagnosis"), values.get("medications"),
                            )
                        elif action == "medication-orders":
                            result = service.create_medication_order(actor, appointment_id, values)
                        elif action == "plan":
                            result = service.add_plan_item(
                                actor, appointment_id, values.get("kind", ""),
                                values.get("summary", ""), values.get("due_date"),
                            )
                        elif action == "checkout":
                            result = service.complete_checkout(actor, appointment_id, values.get("instructions", ""))
                        elif action == "reschedule":
                            result = service.reschedule_appointment(actor, appointment_id, str(values.get("starts_at", "")))
                            result = self._deliver_confirmation(actor, result)
                        elif action == "cancel":
                            result = service.cancel_appointment(actor, appointment_id)
                        else:
                            appointment = next((item for item in service.list_appointments(actor)
                                                if item["id"] == appointment_id), None)
                            if not appointment:
                                raise ServiceError("Appointment not found.", 404)
                            result = service.add_visit_note(actor, appointment["patient_id"], appointment_id,
                                                            values.get("text", ""))
                        self._json(201 if action in {"notes", "visit", "plan"} else 200, result)
            except ServiceError as error:
                self._error(error)
            except (ValueError, TypeError):
                self._json(400, {"error": "Invalid request."})
            except sqlite3.Error:
                self._json(500, {"error": "The request could not be completed. Please try again."})

        def do_DELETE(self) -> None:
            if not self._same_origin():
                self._json(403, {"error": "Cross-origin request denied."})
                return
            match = re.fullmatch(r"/api/reports/(\d+)", urlsplit(self.path).path)
            if not match:
                self._json(404, {"error": "Report not found."})
                return
            try:
                actor = service.session_user(self._cookie_token())
                self._json(200, service.delete_agent_report(actor, int(match.group(1))))
            except ServiceError as error:
                self._error(error)
            except (ValueError, TypeError):
                self._json(400, {"error": "Invalid report identifier."})
            except sqlite3.Error:
                self._json(500, {"error": "The request could not be completed. Please try again."})

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._headers("application/json; charset=utf-8")
            self.end_headers()

    class LocalThreadingHTTPServer(ThreadingHTTPServer):
        daemon_threads = True
        block_on_close = False

    return LocalThreadingHTTPServer((host, port), Handler)


def run_server(server: ThreadingHTTPServer, url: str, open_browser: bool = True) -> None:
    if open_browser:
        def open_browser_page() -> None:
            try:
                webbrowser.open(url, new=2)
            except Exception:
                # Browser launch failures should not prevent a local server from starting.
                pass

        # Start serving before asking macOS to launch the browser. The browser
        # helper can block while the app is already listening on its port.
        threading.Thread(target=open_browser_page, name="clinic-open-browser", daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _lan_ipv4_address() -> str | None:
    """Return the IPv4 address selected for outbound traffic, if available."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 80))
            address = probe.getsockname()[0]
        return address if ipaddress.ip_address(address).is_private else None
    except (OSError, ValueError):
        return None


def main() -> None:
    project_root = Path(__file__).resolve().parents[1]
    venv_root = project_root / ".venv"
    venv_python = venv_root / (
        "Scripts/python.exe" if os.name == "nt" else "bin/python"
    )
    if venv_python.is_file() and Path(sys.prefix).resolve() != venv_root.resolve():
        # Always use this project's environment when it exists. The shell may
        # have another venv active, which can import the server but not agents.
        os.execv(str(venv_python), [str(venv_python), "-m", "Backend.server"])
    try:
        import langgraph.graph  # noqa: F401
    except ImportError:
        raise RuntimeError(
            "LangGraph is missing from the active project environment. Run `uv sync` and restart."
        )
    db_path = Path(os.environ.get("CLINIC_DEMO_DB", project_root / "Data/demo.sqlite3"))
    port = int(os.environ.get("PORT", "8765"))
    host = os.environ.get("HOST", "127.0.0.1").strip()
    # Hugging Face provides an isolated process/container for each Space; no
    # other local demo process can contend for its port, and lsof may be absent.
    stopped_pids = [] if (HF_SPACE_MODE or HOSTED_DEMO_MODE) else stop_existing_demo(port)
    if stopped_pids:
        print(f"Stopped {len(stopped_pids)} previous demo server process(es) before binding port {port}.")
    settings = SMTPSettings.from_environment()
    mailer = SMTPMailer(settings) if settings else None
    server = make_server(ClinicService(db_path), host=host, port=port, mailer=mailer)
    url = f"http://127.0.0.1:{port}"
    print(f"Synthetic-data demo listening at {url}")
    if host == "0.0.0.0":
        lan_address = _lan_ipv4_address()
        if lan_address:
            print(f"On the same trusted Wi-Fi, open http://{lan_address}:{port} on your phone.")
        else:
            print(f"For another device on your local network, open http://<Mac-LAN-IP>:{port}.")
        print("Local-network mode uses unencrypted HTTP; use synthetic data on a trusted network only.")
    if mailer is None:
        print("Confirmation emails are not sent until SMTP_HOST and SMTP_FROM are configured.")
    print("Press Ctrl-C to stop.")
    open_browser = os.environ.get("OPEN_BROWSER", "true").strip().lower() not in {"0", "false", "no"}
    run_server(server, url, open_browser=open_browser)


if __name__ == "__main__":
    main()
