import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import Mock, patch

from Backend.server import make_server, run_server
from Backend.service import ClinicService


class HttpApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        service = ClinicService(Path(self.temp_dir.name) / "api.sqlite3")
        self.service = service
        self.receptionist = self.service.authenticate("riley", "demo-only-change-me")
        self.booking_date = self.service.list_appointments(self.receptionist)[0]["starts_at"][:10]
        self.booking_slot = self.booking_date + "T09:30"
        self.mailer = Mock()
        self.servers = []
        self.server, self.base = self.start_server(self.mailer)

    def start_server(self, mailer):
        server = make_server(self.service, port=0, mailer=mailer)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.servers.append((server, thread))
        return server, f"http://127.0.0.1:{server.server_port}"

    def tearDown(self):
        for server, thread in self.servers:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.temp_dir.cleanup()

    def request(self, path, method="GET", payload=None, cookie=None):
        data = json.dumps(payload).encode() if payload is not None else None
        headers = {"Content-Type": "application/json"}
        if cookie:
            headers["Cookie"] = cookie
        req = Request(self.base + path, data=data, headers=headers, method=method)
        return urlopen(req)

    def login(self, username):
        response = self.request("/api/login", method="POST",
                                payload={"username": username, "password": "demo-only-change-me"})
        header = response.headers["Set-Cookie"]
        self.last_set_cookie = header
        self.last_set_cookie_headers = response.headers.get_all("Set-Cookie")
        response.read()
        response.close()
        return header.split(";", 1)[0]

    def test_login_returns_cookie_and_session_identity(self):
        cookie = self.login("riley")
        self.assertTrue(any("patient_session=;" in header for header in self.last_set_cookie_headers))
        response = self.request("/api/me", cookie=cookie)
        self.assertEqual(json.loads(response.read())["user"]["role"], "receptionist")
        self.assertIn("httponly", self.last_set_cookie.lower())
        self.assertIn("samesite=strict", self.last_set_cookie.lower())


    def test_availability_endpoint_returns_doctor_slots(self):
        cookie = self.login("riley")
        response = self.request(
            "/api/availability?clinician_username=jordan&date=" + self.booking_date,
            cookie=cookie,
        )
        slots = json.loads(response.read())
        starts = [slot["starts_at"] for slot in slots]
        self.assertNotIn(self.booking_date + "T09:00", starts)
        self.assertIn(self.booking_slot, starts)

    def test_patient_duplicate_check_endpoint_normalizes_case(self):
        cookie = self.login("riley")
        response = self.request("/api/patients", method="GET", cookie=cookie)
        existing = json.loads(response.read())[0]
        response = self.request("/api/patients/duplicate-check", method="POST", cookie=cookie,
                                payload={"first_name": existing["first_name"].upper(),
                                         "last_name": existing["last_name"].lower(),
                                         "date_of_birth": existing["date_of_birth"],
                                         "phone": "5550100", "email": existing["email"].upper()})
        matches = json.loads(response.read())["matches"]
        self.assertEqual([existing["id"]], [match["id"] for match in matches])
        self.assertNotIn("email", matches[0])
        self.assertNotIn("phone", matches[0])

    def test_patient_registration_adds_new_area_without_duplicate_patient(self):
        cookie = self.login("riley")
        existing = json.loads(self.request("/api/patients", cookie=cookie).read())[0]
        response = self.request("/api/patients", method="POST", cookie=cookie, payload={
            "first_name": "  " + existing["first_name"].upper() + "  ",
            "last_name": existing["last_name"].lower(),
            "date_of_birth": existing["date_of_birth"],
            "phone": existing["phone"], "email": existing["email"],
            "care_specialty": "Cardiology", "allow_duplicate": True,
        })
        result = json.loads(response.read())
        self.assertEqual(response.status, 200)
        self.assertEqual(result["id"], existing["id"])
        self.assertFalse(result["created"])
        self.assertTrue(result["specialty_added"])
        patients = self.service.list_patients(self.receptionist)
        self.assertEqual(len(patients), 1)
        self.assertEqual(patients[0]["care_specialties"], ["Primary Care", "Cardiology"])

    def test_patient_update_endpoint_corrects_details_and_areas(self):
        cookie = self.login("riley")
        existing = json.loads(self.request("/api/patients", cookie=cookie).read())[0]
        response = self.request("/api/patients/1/update", method="POST", cookie=cookie, payload={
            "first_name": "Taylor", "last_name": "Corrected", "date_of_birth": "1990-01-02",
            "phone": "555-0101", "email": "taylor.corrected@example.test",
            "care_specialty": "Cardiology", "care_specialties": ["Primary Care", "Cardiology"],
        })
        result = json.loads(response.read())
        self.assertEqual(result["id"], existing["id"])
        self.assertEqual(result["last_name"], "Corrected")
        self.assertEqual(result["care_specialties"], ["Primary Care", "Cardiology"])
        self.assertEqual(len(self.service.list_patients(self.receptionist)), 1)

    def test_only_receptionist_can_update_patient(self):
        cookie = self.login("jordan")
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/patients/1/update", method="POST", cookie=cookie, payload={})
        self.assertEqual(caught.exception.code, 403)
        caught.exception.read()

    def test_frontend_contains_receptionist_patient_edit_dialog(self):
        response = self.request("/")
        page = response.read().decode()
        self.assertIn('id="patient-edit-dialog"', page)
        self.assertIn('id="patient-edit-specialties"', page)

    def test_specialty_catalog_and_filtered_clinician_endpoint(self):
        cookie = self.login("riley")
        response = self.request("/api/specialties")
        self.assertEqual(json.loads(response.read()), ["Primary Care", "Cardiology", "Dermatology", "Neurology", "Orthopedics"])
        response = self.request("/api/clinicians?specialty=Primary%20Care", cookie=cookie)
        clinicians = json.loads(response.read())
        self.assertTrue(clinicians)
        self.assertTrue(all(clinician["specialty"] == "Primary Care" for clinician in clinicians))

    def test_patient_can_signup_login_and_access_only_patient_endpoints(self):
        payload = {"first_name": "Robin", "last_name": "Sample", "date_of_birth": "1995-04-12",
                   "phone": "555-0198", "email": "robin@example.test", "password": "patient-demo-pass",
                   "care_specialty": "Primary Care"}
        response = self.request("/api/patient/signup", method="POST", payload=payload)
        self.assertEqual(response.status, 202)
        message = json.loads(response.read())["message"].lower()
        self.assertNotIn("robin", message)
        response = self.request("/api/patient/login", method="POST",
                                payload={"email": payload["email"], "password": payload["password"]})
        self.assertTrue(any("clinic_session=;" in header for header in response.headers.get_all("Set-Cookie")))
        patient_cookie = response.headers["Set-Cookie"].split(";", 1)[0]
        response.read()
        profile = json.loads(self.request("/api/patient/me", cookie=patient_cookie).read())
        self.assertEqual(profile["email"], payload["email"])
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/patients", cookie=patient_cookie)
        self.assertEqual(caught.exception.code, 401)
        caught.exception.read()

    def test_patient_can_link_existing_profile_only_with_email_code(self):
        staff_cookie = self.login("riley")
        existing = json.loads(self.request("/api/patients", cookie=staff_cookie).read())[0]
        payload = {"first_name": existing["first_name"], "last_name": existing["last_name"],
                   "date_of_birth": existing["date_of_birth"], "phone": existing["phone"],
                   "email": existing["email"], "password": "patient-demo-pass",
                   "care_specialty": "Primary Care"}
        response = self.request("/api/patient/signup", method="POST", payload=payload)
        self.assertEqual(response.status, 202)
        response.read()
        self.mailer.send_portal_verification.assert_called_once()
        code = self.mailer.send_portal_verification.call_args.args[1]
        response = self.request("/api/patient/signup/complete", method="POST", payload={
            "email": payload["email"], "code": code, "password": payload["password"],
            "care_specialty": payload["care_specialty"],
        })
        patient_cookie = response.headers["Set-Cookie"].split(";", 1)[0]
        response.read()
        self.assertEqual(len(self.service.list_patients(self.receptionist)), 1)
        self.assertEqual(json.loads(self.request("/api/patient/me", cookie=patient_cookie).read())["id"], existing["id"])

    def test_patient_books_only_for_self_and_sees_only_own_appointments(self):
        payload = {"first_name": "Robin", "last_name": "Sample", "date_of_birth": "1995-04-12",
                   "phone": "555-0198", "email": "robin@example.test", "password": "patient-demo-pass",
                   "care_specialty": "Primary Care"}
        self.request("/api/patient/signup", method="POST", payload=payload).read()
        response = self.request("/api/patient/login", method="POST",
                                payload={"email": payload["email"], "password": payload["password"]})
        first_cookie = response.headers["Set-Cookie"].split(";", 1)[0]
        response.read()
        second_payload = {**payload, "first_name": "Lee", "last_name": "Portal", "email": "lee@example.test", "phone": "555-0196"}
        self.request("/api/patient/signup", method="POST", payload=second_payload).read()
        response = self.request("/api/patient/login", method="POST",
                                payload={"email": second_payload["email"], "password": payload["password"]})
        second_cookie = response.headers["Set-Cookie"].split(";", 1)[0]
        response.read()

        response = self.request("/api/patient/appointments", method="POST", cookie=first_cookie, payload={
            "patient_id": 1, "clinician_username": "jordan", "starts_at": self.booking_slot,
            "reason": "Demo visit",
        })
        self.assertEqual(response.status, 201)
        own_appointments = json.loads(self.request("/api/patient/appointments", cookie=first_cookie).read())
        other_appointments = json.loads(self.request("/api/patient/appointments", cookie=second_cookie).read())
        self.assertEqual(len(own_appointments), 1)
        self.assertEqual(other_appointments, [])
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/staff", cookie=first_cookie)
        self.assertEqual(caught.exception.code, 401)
        caught.exception.read()

    def test_patient_can_change_area_of_care_and_get_matching_doctors(self):
        payload = {"first_name": "Robin", "last_name": "Sample", "date_of_birth": "1995-04-12",
                   "phone": "555-0198", "email": "robin@example.test", "password": "patient-demo-pass",
                   "care_specialty": "Cardiology"}
        self.request("/api/patient/signup", method="POST", payload=payload).read()
        response = self.request("/api/patient/login", method="POST",
                                payload={"email": payload["email"], "password": payload["password"]})
        cookie = response.headers["Set-Cookie"].split(";", 1)[0]
        response.read()
        response = self.request("/api/patient/care-specialty", method="POST", cookie=cookie,
                                payload={"care_specialty": "Primary Care"})
        self.assertEqual(json.loads(response.read())["care_specialty"], "Primary Care")
        clinicians = json.loads(self.request("/api/patient/clinicians", cookie=cookie).read())
        self.assertTrue(all(clinician["specialty"] == "Primary Care" for clinician in clinicians))

    def test_staff_session_cannot_read_patient_portal_profile(self):
        staff_cookie = self.login("riley")
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/patient/me", cookie=staff_cookie)
        self.assertEqual(caught.exception.code, 401)
        caught.exception.read()

    def test_patient_signup_response_does_not_disclose_existing_profile_match(self):
        new_response = self.request("/api/patient/signup", method="POST", payload={
            "first_name": "Robin", "last_name": "Sample", "date_of_birth": "1995-04-12",
            "phone": "555-0198", "email": "robin@example.test", "password": "patient-demo-pass",
            "care_specialty": "Primary Care",
        })
        new_body = json.loads(new_response.read())
        staff_cookie = self.login("riley")
        existing = json.loads(self.request("/api/patients", cookie=staff_cookie).read())[0]
        match_response = self.request("/api/patient/signup", method="POST", payload={
            "first_name": existing["first_name"], "last_name": existing["last_name"],
            "date_of_birth": existing["date_of_birth"], "phone": existing["phone"],
            "email": existing["email"], "password": "patient-demo-pass", "care_specialty": "Primary Care",
        })
        self.assertEqual(new_response.status, match_response.status)
        self.assertEqual(new_body, json.loads(match_response.read()))

    def test_failed_link_email_revokes_verification_code(self):
        existing = self.service.list_patients(self.receptionist)[0]
        self.mailer.send_portal_verification.side_effect = OSError("synthetic mail failure")
        response = self.request("/api/patient/signup", method="POST", payload={
            "first_name": existing["first_name"], "last_name": existing["last_name"],
            "date_of_birth": existing["date_of_birth"], "phone": existing["phone"],
            "email": existing["email"], "password": "patient-demo-pass", "care_specialty": "Primary Care",
        })
        self.assertEqual(response.status, 202)
        response.read()
        with sqlite3.connect(self.service.db_path) as db:
            remaining = db.execute("SELECT COUNT(*) FROM patient_link_verifications").fetchone()[0]
        self.assertEqual(remaining, 0)

    def test_browser_opens_automatically_when_server_starts(self):
        fake_server = Mock()
        with patch("server.webbrowser.open", return_value=True) as open_browser:
            run_server(fake_server, "http://127.0.0.1:8765", open_browser=True)
        open_browser.assert_called_once_with("http://127.0.0.1:8765", new=2)
        fake_server.serve_forever.assert_called_once()

    def test_browser_opening_can_be_disabled_for_headless_runs(self):
        fake_server = Mock()
        with patch("server.webbrowser.open") as open_browser:
            run_server(fake_server, "http://127.0.0.1:8765", open_browser=False)
        open_browser.assert_not_called()

    def test_frontend_is_served_with_security_headers(self):
        response = self.request("/")
        page = response.read().decode()
        self.assertEqual(response.status, 200)
        self.assertIn("Fictional names and synthetic records only", page)
        self.assertIn("Available appointment times", page)
        self.assertIn('type="date"', page)
        self.assertIn('id="staff-specialty"', page)
        self.assertIn('id="patient-signup-form"', page)
        self.assertIn('id="patient-appointment-form"', page)
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])

    def test_cross_origin_post_is_rejected(self):
        req = Request(self.base + "/api/login", data=b"{}", headers={
            "Content-Type": "application/json", "Origin": "https://example.invalid"
        }, method="POST")
        with self.assertRaises(HTTPError) as caught:
            urlopen(req)
        self.assertEqual(caught.exception.code, 403)
        caught.exception.read()
        caught.exception.close()

    def test_api_rejects_null_visit_note(self):
        cookie = self.login("jordan")
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/appointments/1/notes", method="POST",
                         payload={"text": None}, cookie=cookie)
        self.assertEqual(caught.exception.code, 400)
        caught.exception.read()
        caught.exception.close()

    def test_booking_triggers_confirmation_sender(self):
        cookie = self.login("riley")
        patient = json.loads(self.request("/api/patients", cookie=cookie).read())[0]
        response = self.request("/api/appointments", method="POST", cookie=cookie, payload={
            "patient_id": patient["id"], "clinician_username": "jordan",
            "starts_at": self.booking_slot, "reason": "Demo visit",
        })
        result = json.loads(response.read())
        self.assertEqual(result["confirmation_status"], "sent")
        self.mailer.send_confirmation.assert_called_once()

    def test_email_failure_does_not_undo_successful_booking(self):
        self.mailer.send_confirmation.side_effect = RuntimeError("SMTP credentials hidden")
        cookie = self.login("riley")
        patient = json.loads(self.request("/api/patients", cookie=cookie).read())[0]
        response = self.request("/api/appointments", method="POST", cookie=cookie, payload={
            "patient_id": patient["id"], "clinician_username": "jordan",
            "starts_at": self.booking_slot, "reason": "Demo visit",
        })
        result = json.loads(response.read())
        self.assertEqual(result["confirmation_status"], "failed")
        appointment_rows = json.loads(self.request("/api/appointments", cookie=cookie).read())
        self.assertTrue(any(row["starts_at"] == self.booking_slot for row in appointment_rows))

    def test_booking_reports_email_not_sent_without_smtp_configuration(self):
        self.server, self.base = self.start_server(None)
        cookie = self.login("riley")
        patient = json.loads(self.request("/api/patients", cookie=cookie).read())[0]
        response = self.request("/api/appointments", method="POST", cookie=cookie, payload={
            "patient_id": patient["id"], "clinician_username": "jordan",
            "starts_at": self.booking_slot, "reason": "Demo visit",
        })
        result = json.loads(response.read())
        self.assertEqual(result["confirmation_status"], "not_configured")

    def test_role_denial_is_an_http_403(self):
        cookie = self.login("riley")
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/audit", cookie=cookie)
        self.assertEqual(caught.exception.code, 403)
        caught.exception.read()
        caught.exception.close()

    def test_clinician_can_create_note_through_api(self):
        cookie = self.login("jordan")
        response = self.request("/api/appointments/1/notes", method="POST",
                                payload={"text": "Synthetic workflow note."}, cookie=cookie)
        result = json.loads(response.read())
        self.assertEqual(response.status, 201)
        self.assertEqual(result["author"], "Jordan Demo")


if __name__ == "__main__":
    unittest.main()
