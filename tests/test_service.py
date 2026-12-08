import tempfile
import unittest
import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path

from Backend.service import ClinicService, ServiceError, _hash_password


class ClinicServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.service = ClinicService(Path(self.temp_dir.name) / "test.sqlite3")
        self.admin = self.service.authenticate("morgan", "demo-only-change-me")
        self.receptionist = self.service.authenticate("riley", "demo-only-change-me")
        self.clinician = self.service.authenticate("jordan", "demo-only-change-me")
        self.seed_start = self.service.list_appointments(self.receptionist)[0]["starts_at"]
        self.booking_date = self.seed_start[:10]
        self.booking_slot = self.booking_date + "T09:30"

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_demo_staff_can_sign_in_and_invalid_password_is_rejected(self):
        self.assertEqual(self.admin["role"], "admin")
        self.assertEqual(self.receptionist["role"], "receptionist")
        self.assertEqual(self.clinician["role"], "clinician")
        self.assertIsNone(self.service.authenticate("riley", "wrong-password"))

    def test_demo_seeds_and_restores_a_clinician_for_each_specialty(self):
        specialties = self.service.list_specialties(self.admin)
        for specialty in specialties:
            with self.subTest(specialty=specialty):
                clinicians = self.service.list_clinicians(self.receptionist, specialty)
                self.assertTrue(clinicians, f"No demo clinician for {specialty}")

        cardiologist = self.service.list_clinicians(self.receptionist, "Cardiology")[0]
        with self.service._connect() as db:
            db.execute("DELETE FROM staff WHERE username=?", (cardiologist["username"],))
        ClinicService(self.service.db_path)
        self.assertTrue(self.service.list_clinicians(self.receptionist, "Cardiology"))

    def test_receptionist_can_register_and_find_synthetic_patient(self):
        patient = self.service.create_patient(
            self.receptionist,
            {"first_name": "Robin", "last_name": "Sample", "date_of_birth": "1995-04-12", "phone": "555-0198", "email": "robin@example.test"},
        )
        rows = self.service.list_patients(self.receptionist)
        self.assertEqual(patient["id"], rows[0]["id"])
        self.assertEqual(rows[0]["first_name"], "Robin")

    def test_specialty_catalog_and_filtered_clinicians(self):
        specialties = self.service.list_specialties(self.admin)
        self.assertEqual(specialties, ["Primary Care", "Cardiology", "Dermatology", "Neurology", "Orthopedics"])
        clinician = self.service.create_staff(
            self.admin,
            {"username": "casey", "display_name": "Casey Sample", "role": "clinician",
             "password": "a-new-demo-pass", "specialty": "Cardiology"},
        )
        self.assertEqual(clinician["specialty"], "Cardiology")
        seeded = next(item for item in self.service.list_staff(self.admin) if item["username"] == "jordan")
        self.assertEqual(seeded["specialty"], "Primary Care")
        self.assertIn("casey", [item["username"] for item in self.service.list_clinicians(self.receptionist, "Cardiology")])

    def test_clinician_requires_valid_specialty(self):
        with self.assertRaises(ServiceError):
            self.service.create_staff(
                self.admin,
                {"username": "casey", "display_name": "Casey Sample", "role": "clinician",
                 "password": "a-new-demo-pass", "specialty": "Unknown"},
            )

    def test_patient_registration_persists_care_specialty(self):
        patient = self.service.create_patient(
            self.receptionist,
            {"first_name": "Robin", "last_name": "Sample", "date_of_birth": "1995-04-12",
             "phone": "555-0198", "email": "robin@example.test", "care_specialty": "Cardiology"},
        )
        self.assertEqual(patient["care_specialty"], "Cardiology")
        self.assertEqual(patient["care_specialties"], ["Cardiology"])

    def test_duplicate_registration_adds_area_to_existing_profile(self):
        existing = self.service.list_patients(self.receptionist)[0]
        patient = self.service.create_patient(
            self.receptionist,
            {"first_name": existing["first_name"], "last_name": existing["last_name"],
             "date_of_birth": existing["date_of_birth"], "phone": existing["phone"],
             "email": existing["email"], "care_specialty": "Cardiology"},
        )
        self.assertEqual(patient["id"], existing["id"])
        self.assertFalse(patient["created"])
        self.assertTrue(patient["specialty_added"])
        self.assertEqual(patient["care_specialties"], ["Primary Care", "Cardiology"])
        self.assertEqual(len(self.service.list_patients(self.receptionist)), 1)

    def test_receptionist_can_correct_patient_profile_and_areas(self):
        existing = self.service.list_patients(self.receptionist)[0]
        updated = self.service.update_patient(self.receptionist, existing["id"], {
            "first_name": "Taylor", "last_name": "Corrected", "date_of_birth": "1990-01-02",
            "phone": "555-0101", "email": "taylor.corrected@example.test",
            "care_specialty": "Cardiology", "care_specialties": ["Primary Care", "Cardiology"],
        })
        self.assertEqual(updated["id"], existing["id"])
        self.assertEqual(updated["last_name"], "Corrected")
        self.assertEqual(updated["care_specialty"], "Cardiology")
        self.assertEqual(updated["care_specialties"], ["Primary Care", "Cardiology"])
        self.assertEqual(len(self.service.list_patients(self.receptionist)), 1)

    def test_receptionist_edit_rejects_another_patients_identity(self):
        second = self.service.create_patient(
            self.receptionist,
            {"first_name": "Robin", "last_name": "Sample", "date_of_birth": "1995-04-12",
             "phone": "555-0198", "email": "robin@example.test", "care_specialty": "Primary Care"},
        )
        with self.assertRaises(ServiceError) as caught:
            self.service.update_patient(self.receptionist, second["id"], {
                "first_name": "Taylor", "last_name": "Test", "date_of_birth": "1990-01-02",
                "phone": "555-0198", "email": "robin@example.test", "care_specialty": "Primary Care",
                "care_specialties": ["Primary Care"],
            })
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(len(self.service.list_patients(self.receptionist)), 2)

    def test_receptionist_email_correction_updates_patient_login(self):
        result = self.service.begin_patient_signup(
            {"first_name": "Robin", "last_name": "Portal", "date_of_birth": "1995-04-12",
             "phone": "555-0198", "email": "robin.portal@example.test", "password": "patient-demo-pass",
             "care_specialty": "Primary Care"}, email_delivery_enabled=False,
        )
        self.assertEqual(result["action"], "account_created")
        patient = next(row for row in self.service.list_patients(self.receptionist) if row["email"] == "robin.portal@example.test")
        self.service.update_patient(self.receptionist, patient["id"], {
            "first_name": "Robin", "last_name": "Portal", "date_of_birth": "1995-04-12",
            "phone": "555-0198", "email": "robin.corrected@example.test",
            "care_specialty": "Primary Care", "care_specialties": ["Primary Care"],
        })
        self.assertIsNone(self.service.authenticate_patient("robin.portal@example.test", "patient-demo-pass"))
        self.assertEqual(self.service.authenticate_patient("robin.corrected@example.test", "patient-demo-pass")["role"], "patient")

    def test_existing_database_migrates_specialties_without_losing_records(self):
        legacy_path = Path(self.temp_dir.name) / "legacy.sqlite3"
        connection = sqlite3.connect(legacy_path)
        connection.executescript("""
            CREATE TABLE staff (id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL, role TEXT NOT NULL, password_hash TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE patients (id INTEGER PRIMARY KEY, first_name TEXT NOT NULL,
                last_name TEXT NOT NULL, date_of_birth TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
        """)
        connection.executemany(
            "INSERT INTO staff(id, username, display_name, role, password_hash) VALUES (?, ?, ?, ?, ?)",
            [(1, "morgan", "Morgan Example", "admin", _hash_password("demo-only-change-me")),
             (2, "riley", "Riley Sample", "receptionist", _hash_password("demo-only-change-me")),
             (3, "jordan", "Jordan Demo", "clinician", _hash_password("demo-only-change-me"))],
        )
        connection.execute(
            "INSERT INTO patients VALUES (1, 'Taylor', 'Test', '1990-01-02', '555-0100', 'taylor@example.test', '2026-01-01T00:00:00+00:00')"
        )
        connection.commit()
        connection.close()

        migrated = ClinicService(legacy_path)
        with sqlite3.connect(legacy_path) as db:
            schema_version = db.execute("PRAGMA user_version").fetchone()[0]
            staff_columns = {row[1] for row in db.execute("PRAGMA table_info(staff)")}
            patient_columns = {row[1] for row in db.execute("PRAGMA table_info(patients)")}
            patient_count = db.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
        self.assertIn("specialty", staff_columns)
        self.assertIn("care_specialty", patient_columns)
        self.assertEqual(patient_count, 1)
        self.assertEqual(schema_version, 4)
        clinicians = migrated.list_clinicians(migrated.authenticate("riley", "demo-only-change-me"), "Primary Care")
        self.assertTrue(clinicians)

    def test_duplicate_migration_keeps_history_and_installs_database_guard(self):
        path = Path(self.temp_dir.name) / "duplicate-legacy.sqlite3"
        legacy = ClinicService(path)
        with legacy._connect() as db:
            db.execute("DROP INDEX IF EXISTS idx_patients_unique_normalized_identity")
            db.execute("INSERT INTO patients(first_name,last_name,date_of_birth,care_specialty,phone,email,created_at) VALUES (?,?,?,?,?,?,?)",
                       ("Robin", "Sample", "1995-04-12", "Cardiology", "555-0198", "robin@example.test", "2026-01-01T00:00:00+00:00"))
            db.execute("INSERT INTO patients(first_name,last_name,date_of_birth,care_specialty,phone,email,created_at) VALUES (?,?,?,?,?,?,?)",
                       ("  robin ", "SAMPLE", "1995-04-12", "Primary Care", "5550198", "ROBIN@example.test", "2026-01-02T00:00:00+00:00"))
            keeper = db.execute("SELECT id FROM patients WHERE email='ROBIN@example.test'").fetchone()[0]
            duplicate = db.execute("SELECT id FROM patients WHERE email='robin@example.test'").fetchone()[0]
            db.execute("INSERT INTO patient_care_specialties(patient_id,specialty,created_at) VALUES (?,?,?)",
                       (duplicate, "Cardiology", "2026-01-01T00:00:00+00:00"))
            db.execute("INSERT INTO patient_care_specialties(patient_id,specialty,created_at) VALUES (?,?,?)",
                       (keeper, "Primary Care", "2026-01-02T00:00:00+00:00"))
            clinician_id = db.execute("SELECT id FROM staff WHERE username='jordan'").fetchone()[0]
            db.execute("INSERT INTO appointments(patient_id,clinician_id,starts_at,reason,created_at) VALUES (?,?,?,?,?)",
                       (keeper, clinician_id, "2030-01-02T09:00", "Demo visit", "2026-01-02T00:00:00+00:00"))
            db.execute("INSERT INTO audit_events(actor_id,action,entity_type,entity_id,created_at) VALUES (?,?,?,?,?)",
                       (2, "patient.viewed", "patient", duplicate, "2026-01-02T00:00:00+00:00"))
            db.execute("PRAGMA user_version=1")

        migrated = ClinicService(path)
        with migrated._connect() as db:
            profiles = db.execute("SELECT id, care_specialty FROM patients WHERE id IN (?,?) ORDER BY id", (keeper, duplicate)).fetchall()
            appointment_patient = db.execute("SELECT patient_id FROM appointments WHERE starts_at='2030-01-02T09:00'").fetchone()[0]
            audit_patient = db.execute("SELECT entity_id FROM audit_events WHERE action='patient.viewed'").fetchone()[0]
            patient_areas = {row[0] for row in db.execute("SELECT specialty FROM patient_care_specialties WHERE patient_id=?", (keeper,))}
            schema_version = db.execute("PRAGMA user_version").fetchone()[0]
            self.assertEqual([(row['id'], row['care_specialty']) for row in profiles], [(keeper, "Primary Care")])
            self.assertEqual(appointment_patient, keeper)
            self.assertEqual(audit_patient, keeper)
            self.assertEqual(patient_areas, {"Primary Care", "Cardiology"})
            self.assertEqual(schema_version, 4)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO patients(first_name,last_name,date_of_birth,care_specialty,phone,email,created_at) VALUES (?,?,?,?,?,?,?)",
                           ("ROBIN", "sample", "1995-04-12", "Cardiology", "555-0198", "robin@example.test", "2030-01-01T00:00:00+00:00"))

    def test_duplicate_migration_refuses_conflicting_portal_accounts_without_mutation(self):
        path = Path(self.temp_dir.name) / "duplicate-accounts.sqlite3"
        legacy = ClinicService(path)
        with legacy._connect() as db:
            db.execute("DROP INDEX IF EXISTS idx_patients_unique_normalized_identity")
            patient_ids = []
            for email in ("first@example.test", "second@example.test"):
                cursor = db.execute("INSERT INTO patients(first_name,last_name,date_of_birth,care_specialty,phone,email,created_at) VALUES (?,?,?,?,?,?,?)",
                                    ("Alex", "Example", "1980-05-06", "Primary Care", "555-0140", email, "2026-01-01T00:00:00+00:00"))
                patient_ids.append(cursor.lastrowid)
                db.execute("INSERT INTO patient_accounts(patient_id,email_normalized,password_hash,created_at) VALUES (?,?,?,?)",
                           (cursor.lastrowid, email, _hash_password("test-password"), "2026-01-01T00:00:00+00:00"))
            db.execute("PRAGMA user_version=1")

        with self.assertRaisesRegex(RuntimeError, "multiple portal accounts"):
            ClinicService(path)
        with sqlite3.connect(path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM patients WHERE id IN (?,?)", patient_ids).fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM patient_accounts WHERE patient_id IN (?,?)", patient_ids).fetchone()[0], 2)

    def test_patient_signup_creates_account_for_new_profile(self):
        result = self.service.begin_patient_signup(
            {"first_name": "Robin", "last_name": "Sample", "date_of_birth": "1995-04-12",
             "phone": "555-0198", "email": "robin@example.test", "password": "patient-demo-pass",
             "care_specialty": "Cardiology"}, email_delivery_enabled=False,
        )
        self.assertEqual(result["action"], "account_created")
        patient = self.service.authenticate_patient("ROBIN@example.test", "patient-demo-pass")
        self.assertEqual(patient["role"], "patient")
        self.assertEqual(patient["care_specialty"], "Cardiology")
        self.assertEqual(patient["care_specialties"], ["Cardiology"])
        with sqlite3.connect(self.service.db_path) as db:
            password_hash = db.execute("SELECT password_hash FROM patient_accounts").fetchone()[0]
        self.assertNotEqual(password_hash, "patient-demo-pass")

    def test_existing_patient_link_requires_email_code_and_does_not_duplicate(self):
        existing = self.service.list_patients(self.receptionist)[0]
        values = {"first_name": existing["first_name"], "last_name": existing["last_name"],
                  "date_of_birth": existing["date_of_birth"], "phone": existing["phone"],
                  "email": existing["email"], "password": "patient-demo-pass",
                  "care_specialty": "Cardiology"}
        result = self.service.begin_patient_signup(values, email_delivery_enabled=True)
        self.assertEqual(result["action"], "verification_sent")
        self.service.complete_patient_link(values["email"], result["code"], values["password"], "Cardiology")
        patient = self.service.authenticate_patient(values["email"], values["password"])
        self.assertEqual(patient["patient_id"], existing["id"])
        self.assertEqual(patient["care_specialty"], "Cardiology")
        self.assertEqual(len(self.service.list_patients(self.receptionist)), 1)

    def test_existing_patient_link_is_not_created_without_email_delivery(self):
        existing = self.service.list_patients(self.receptionist)[0]
        result = self.service.begin_patient_signup(
            {"first_name": existing["first_name"], "last_name": existing["last_name"],
             "date_of_birth": existing["date_of_birth"], "phone": existing["phone"],
             "email": existing["email"], "password": "patient-demo-pass",
             "care_specialty": "Primary Care"}, email_delivery_enabled=False,
        )
        self.assertEqual(result["action"], "contact_staff")
        self.assertIsNone(self.service.authenticate_patient(existing["email"], "patient-demo-pass"))
        self.assertEqual(len(self.service.list_patients(self.receptionist)), 1)

    def test_patient_signup_cannot_create_another_profile_for_a_different_specialty(self):
        existing = self.service.list_patients(self.receptionist)[0]
        result = self.service.begin_patient_signup(
            {"first_name": existing["first_name"], "last_name": existing["last_name"],
             "date_of_birth": existing["date_of_birth"], "phone": existing["phone"],
             "email": existing["email"], "password": "patient-demo-pass",
             "care_specialty": "Cardiology"},
            email_delivery_enabled=False,
        )
        self.assertEqual(result["action"], "contact_staff")
        self.assertEqual(len(self.service.list_patients(self.receptionist)), 1)

    def test_patient_session_is_separate_and_expires_on_logout(self):
        self.service.begin_patient_signup(
            {"first_name": "Robin", "last_name": "Sample", "date_of_birth": "1995-04-12",
             "phone": "555-0198", "email": "robin@example.test", "password": "patient-demo-pass",
             "care_specialty": "Primary Care"}, email_delivery_enabled=False,
        )
        actor = self.service.authenticate_patient("robin@example.test", "patient-demo-pass")
        token = self.service.create_patient_session(actor)
        self.assertEqual(self.service.patient_session_user(token)["patient_id"], actor["patient_id"])
        self.service.logout_patient(token)
        self.assertIsNone(self.service.patient_session_user(token))

    def test_expired_patient_session_cannot_be_reused(self):
        self._patient_portal_actor()
        actor = self.service.authenticate_patient("portal@example.test", "patient-demo-pass")
        token = self.service.create_patient_session(actor)
        with sqlite3.connect(self.service.db_path) as db:
            db.execute("UPDATE patient_sessions SET expires_at='2000-01-01T00:00:00+00:00'")
        self.assertIsNone(self.service.patient_session_user(token))

    def test_wrong_patient_link_code_cannot_create_an_account(self):
        existing = self.service.list_patients(self.receptionist)[0]
        values = {"first_name": existing["first_name"], "last_name": existing["last_name"],
                  "date_of_birth": existing["date_of_birth"], "phone": existing["phone"],
                  "email": existing["email"], "password": "patient-demo-pass",
                  "care_specialty": "Primary Care"}
        self.service.begin_patient_signup(values, email_delivery_enabled=True)
        with self.assertRaises(ServiceError):
            self.service.complete_patient_link(values["email"], "wrong-code", values["password"], "Primary Care")
        self.assertIsNone(self.service.authenticate_patient(values["email"], values["password"]))

    def test_expired_patient_link_code_is_rejected(self):
        existing = self.service.list_patients(self.receptionist)[0]
        values = {"first_name": existing["first_name"], "last_name": existing["last_name"],
                  "date_of_birth": existing["date_of_birth"], "phone": existing["phone"],
                  "email": existing["email"], "password": "patient-demo-pass",
                  "care_specialty": "Primary Care"}
        result = self.service.begin_patient_signup(values, email_delivery_enabled=True)
        with sqlite3.connect(self.service.db_path) as db:
            db.execute("UPDATE patient_link_verifications SET expires_at='2000-01-01T00:00:00+00:00'")
        with self.assertRaises(ServiceError):
            self.service.complete_patient_link(values["email"], result["code"], values["password"], "Primary Care")

    def test_expired_patient_link_code_cannot_create_an_account(self):
        existing = self.service.list_patients(self.receptionist)[0]
        values = {"first_name": existing["first_name"], "last_name": existing["last_name"],
                  "date_of_birth": existing["date_of_birth"], "phone": existing["phone"],
                  "email": existing["email"], "password": "patient-demo-pass",
                  "care_specialty": "Primary Care"}
        result = self.service.begin_patient_signup(values, email_delivery_enabled=True)
        with sqlite3.connect(self.service.db_path) as db:
            db.execute("UPDATE patient_link_verifications SET expires_at='2000-01-01T00:00:00+00:00'")
        with self.assertRaises(ServiceError):
            self.service.complete_patient_link(values["email"], result["code"], values["password"], "Primary Care")

    def _patient_portal_actor(self, email="portal@example.test", specialty="Primary Care"):
        self.service.begin_patient_signup(
            {"first_name": "Morgan", "last_name": "Portal", "date_of_birth": "1994-07-18",
             "phone": "555-0197", "email": email, "password": "patient-demo-pass",
             "care_specialty": specialty}, email_delivery_enabled=False,
        )
        return self.service.authenticate_patient(email, "patient-demo-pass")

    def _add_cardiologist(self):
        return self.service.create_staff(
            self.admin,
            {"username": "casey", "display_name": "Casey Sample", "role": "clinician",
             "password": "a-new-demo-pass", "specialty": "Cardiology"},
        )

    def test_patient_booking_uses_session_patient_and_matching_specialty(self):
        patient = self._patient_portal_actor(specialty="Cardiology")
        self._add_cardiologist()
        appointment = self.service.create_appointment(
            patient,
            {"patient_id": 1, "clinician_username": "casey", "starts_at": self.booking_slot,
             "reason": "Demo visit"},
        )
        self.assertEqual(appointment["patient_id"], patient["patient_id"])
        self.service.set_confirmation_status(patient, appointment["confirmation_id"], "sent")

    def test_patient_booking_rejects_clinician_outside_selected_specialty(self):
        patient = self._patient_portal_actor(specialty="Cardiology")
        with self.assertRaises(ServiceError):
            self.service.create_appointment(
                patient,
                {"patient_id": patient["patient_id"], "clinician_username": "jordan",
                 "starts_at": self.booking_slot, "reason": "Demo visit"},
            )

    def test_staff_booking_rejects_clinician_outside_patient_specialty(self):
        self._add_cardiologist()
        with self.assertRaises(ServiceError):
            self.service.create_appointment(
                self.receptionist,
                {"patient_id": 1, "clinician_username": "casey", "starts_at": self.booking_slot,
                 "reason": "Demo visit"},
            )

    def test_patient_availability_only_lists_matching_specialty(self):
        patient = self._patient_portal_actor(specialty="Cardiology")
        self._add_cardiologist()
        clinicians = self.service.list_clinicians(patient, "Cardiology")
        self.assertIn("casey", [item["username"] for item in clinicians])
        self.assertTrue(all(item["specialty"] == "Cardiology" for item in clinicians))
        slots = self.service.available_slots(patient, "casey", self.booking_date)
        self.assertIn(self.booking_slot, [item["starts_at"] for item in slots])

    def test_patient_cannot_request_recommendations_for_another_specialty(self):
        patient = self._patient_portal_actor(specialty="Primary Care")
        self._add_cardiologist()
        with self.assertRaises(ServiceError):
            self.service.list_clinicians(patient, "Cardiology")

    def test_patient_can_change_requested_specialty_and_get_new_recommendations(self):
        patient = self._patient_portal_actor(specialty="Primary Care")
        self._add_cardiologist()
        updated = self.service.update_patient_care_specialty(patient, "Cardiology")
        self.assertEqual(updated["care_specialty"], "Cardiology")
        clinicians = self.service.list_clinicians(updated)
        self.assertIn("casey", [item["username"] for item in clinicians])
        self.assertTrue(all(item["specialty"] == "Cardiology" for item in clinicians))

    def test_receptionist_can_book_in_patient_selected_alternative_specialty(self):
        self._add_cardiologist()
        appointment = self.service.create_appointment(
            self.receptionist,
            {"patient_id": 1, "care_specialty": "Cardiology", "clinician_username": "casey",
             "starts_at": self.booking_slot, "reason": "Demo visit"},
        )
        self.assertEqual(appointment["patient_id"], 1)
        patient = self.service.list_patients(self.receptionist)[0]
        self.assertEqual(patient["care_specialty"], "Cardiology")
        self.assertEqual(patient["care_specialties"], ["Primary Care", "Cardiology"])

    def test_patient_cannot_list_patient_directory(self):
        patient = self._patient_portal_actor()
        with self.assertRaises(ServiceError):
            self.service.list_patients(patient)

    def test_patient_registration_requires_email_for_confirmations(self):
        with self.assertRaises(ServiceError):
            self.service.create_patient(
                self.receptionist,
                {"first_name": "Taylor", "last_name": "Test", "date_of_birth": "1990-01-02"},
            )

    def test_patient_duplicate_check_normalizes_email_and_phone(self):
        existing = self.service.list_patients(self.receptionist)[0]
        matches = self.service.find_patient_duplicates(
            self.receptionist,
            {"first_name": existing["first_name"].upper(), "last_name": existing["last_name"].lower(),
             "date_of_birth": existing["date_of_birth"], "phone": "(555) 0100",
             "email": existing["email"].upper()},
        )
        self.assertEqual([existing["id"]], [match["id"] for match in matches])
        self.assertNotIn("email", matches[0])
        self.assertNotIn("phone", matches[0])

    def test_patient_registration_same_identity_and_default_area_is_noop(self):
        result = self.service.create_patient(
            self.receptionist,
            {"first_name": "Taylor", "last_name": "Test", "date_of_birth": "1990-01-02",
             "phone": "5550100", "email": "TAYLOR@example.test"},
        )
        self.assertEqual(result["id"], 1)
        self.assertFalse(result["created"])
        self.assertFalse(result["specialty_added"])
        self.assertEqual(len(self.service.list_patients(self.receptionist)), 1)

    def test_duplicate_same_area_is_noop_even_with_old_override_flag(self):
        result = self.service.create_patient(
            self.receptionist,
            {"first_name": "  TAYLOR  ", "last_name": "Test", "date_of_birth": "1990-01-02",
             "phone": "555-0100", "email": "taylor@example.test", "care_specialty": "Primary Care",
             "allow_duplicate": True},
        )
        self.assertEqual(result["id"], 1)
        self.assertFalse(result["created"])
        self.assertFalse(result["specialty_added"])
        self.assertEqual(len(self.service.list_patients(self.receptionist)), 1)

    def test_booking_creates_minimal_confirmation_outbox_message(self):
        appointment = self.service.create_appointment(
            self.receptionist,
            {"patient_id": 1, "clinician_username": "jordan",
             "starts_at": self.booking_slot, "reason": "Private visit type"},
        )
        message = self.service.get_confirmation(appointment["confirmation_id"])
        self.assertEqual(message["recipient"], "taylor@example.test")
        self.assertIn(datetime.fromisoformat(self.booking_slot).strftime("%B"), message["body"])
        self.assertNotIn("Private visit type", message["body"])

    def test_patient_registration_rejects_malformed_email(self):
        with self.assertRaises(ServiceError):
            self.service.create_patient(
                self.receptionist,
                {"first_name": "Taylor", "last_name": "Test", "date_of_birth": "1990-01-02",
                 "email": "taylor@@example.test"},
            )

    def test_patient_registration_rejects_invalid_birth_date(self):
        with self.assertRaises(ServiceError):
            self.service.create_patient(
                self.receptionist,
                {"first_name": "Taylor", "last_name": "Test", "date_of_birth": "not-a-date"},
            )

    def test_patient_registration_rejects_null_names(self):
        with self.assertRaises(ServiceError):
            self.service.create_patient(
                self.receptionist,
                {"first_name": None, "last_name": "Test", "date_of_birth": "1990-01-02"},
            )

    def test_admin_can_create_a_staff_account(self):
        created = self.service.create_staff(
            self.admin,
            {"username": "lee", "display_name": "Lee Sample", "role": "receptionist",
             "password": "a-new-demo-pass"},
        )
        self.assertEqual(created["role"], "receptionist")
        self.assertEqual(self.service.authenticate("lee", "a-new-demo-pass")["display_name"], "Lee Sample")

    def test_non_admin_cannot_create_a_staff_account(self):
        with self.assertRaises(ServiceError):
            self.service.create_staff(
                self.receptionist,
                {"username": "lee", "display_name": "Lee Sample", "role": "receptionist",
                 "password": "a-new-demo-pass"},
            )

    def test_patient_directory_access_audits_each_patient_id(self):
        patient = self.service.list_patients(self.receptionist)[0]
        events = self.service.list_audit(self.admin)
        self.assertTrue(any(
            event["action"] == "patient.viewed" and event["entity_id"] == patient["id"]
            for event in events
        ))

    def test_admin_cannot_read_patient_directory(self):
        with self.assertRaises(ServiceError):
            self.service.list_patients(self.admin)

    def test_availability_offers_open_future_slots_but_excludes_booked_slot(self):
        now = datetime.combine(date.today(), time(0, 0))
        slots = self.service.available_slots(
            self.receptionist, "jordan", self.booking_date, now=now,
        )
        starts = [slot["starts_at"] for slot in slots]
        self.assertNotIn(self.seed_start, starts)
        self.assertIn(self.booking_slot, starts)
        self.assertEqual(starts[0], self.booking_slot)

    def test_availability_returns_no_slots_on_weekends(self):
        today = date.today()
        days_until_saturday = (5 - today.weekday()) % 7
        if days_until_saturday == 0:
            days_until_saturday = 7
        saturday = today + timedelta(days=days_until_saturday)
        slots = self.service.available_slots(
            self.receptionist, "jordan", saturday.isoformat(),
            now=datetime.combine(today, time(0, 0)),
        )
        self.assertEqual(slots, [])

    def test_booking_rejects_a_slot_that_was_already_taken(self):
        self.service.create_appointment(
            self.receptionist,
            {"patient_id": 1, "clinician_username": "jordan",
             "starts_at": self.booking_slot, "reason": "Demo visit"},
        )
        with self.assertRaises(ServiceError):
            self.service.create_appointment(
                self.receptionist,
                {"patient_id": 1, "clinician_username": "jordan",
                 "starts_at": self.booking_slot, "reason": "Demo visit"},
            )

    def test_cancelling_appointment_releases_its_slot(self):
        self.service.cancel_appointment(self.receptionist, 1)
        now = datetime.combine(date.today(), time(0, 0))
        slots = self.service.available_slots(
            self.receptionist, "jordan", self.booking_date, now=now,
        )
        self.assertIn(self.seed_start, [slot["starts_at"] for slot in slots])

    def test_reschedule_rejects_a_slot_taken_by_another_appointment(self):
        seed_appointment = self.service.list_appointments(self.receptionist)[0]
        self.service.create_appointment(
            self.receptionist,
            {"patient_id": 1, "clinician_username": "jordan",
             "starts_at": self.booking_slot, "reason": "Demo visit"},
        )
        with self.assertRaises(ServiceError):
            self.service.reschedule_appointment(
                self.receptionist, seed_appointment["id"], self.booking_slot,
            )

    def test_receptionist_can_book_and_check_in_appointment(self):
        patient = self.service.list_patients(self.receptionist)[0]
        appointment = self.service.create_appointment(
            self.receptionist,
            {"patient_id": patient["id"], "clinician_username": "jordan", "starts_at": self.booking_slot, "reason": "Demo visit"},
        )
        checked_in = self.service.check_in(self.receptionist, appointment["id"])
        self.assertEqual(checked_in["status"], "checked_in")


    def test_receptionist_can_reschedule_appointment(self):
        appointment = self.service.list_appointments(self.receptionist)[0]
        updated = self.service.reschedule_appointment(
            self.receptionist, appointment["id"], self.booking_date + "T10:30"
        )
        self.assertEqual(updated["starts_at"], self.booking_date + "T10:30")

    def test_receptionist_can_cancel_appointment(self):
        appointment = self.service.list_appointments(self.receptionist)[0]
        updated = self.service.cancel_appointment(self.receptionist, appointment["id"])
        self.assertEqual(updated["status"], "cancelled")

    def test_receptionist_cannot_write_clinical_note(self):
        patient = self.service.list_patients(self.receptionist)[0]
        with self.assertRaises(ServiceError):
            self.service.add_visit_note(self.receptionist, patient["id"], None, "synthetic note")

    def test_clinician_can_add_note_to_assigned_appointment(self):
        patient = self.service.list_patients(self.receptionist)[0]
        appointment = self.service.create_appointment(
            self.receptionist,
            {"patient_id": patient["id"], "clinician_username": "jordan", "starts_at": self.booking_slot, "reason": "Demo visit"},
        )
        note = self.service.add_visit_note(self.clinician, patient["id"], appointment["id"], "Demo note only.")
        self.assertEqual(note["author"], "Jordan Demo")
        self.assertEqual(note["text"], "Demo note only.")

    def test_admin_can_review_audit_events_but_receptionist_cannot(self):
        self.service.create_patient(
            self.receptionist,
            {"first_name": "Morgan", "last_name": "Another", "date_of_birth": "1981-03-04", "phone": "555-0184", "email": "morgan.another@example.test"},
        )
        events = self.service.list_audit(self.admin)
        self.assertTrue(any(event["action"] == "patient.created" for event in events))
        with self.assertRaises(ServiceError):
            self.service.list_audit(self.receptionist)


if __name__ == "__main__":
    unittest.main()
