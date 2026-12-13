"""Application services for the local synthetic-data clinic demo."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from .availability import ClinicSchedule


DEMO_PASSWORD = "demo-only-change-me"
_ROLES = {"admin", "receptionist", "medical_assistant", "clinician"}
SPECIALTIES = ("Primary Care", "Cardiology", "Dermatology", "Neurology", "Orthopedics")
_DEMO_CLINICIANS = (
    ("demo_primary_care", "Jordan Ellis", "Primary Care"),
    ("demo_primary_care_2", "Sam Primary Care", "Primary Care"),
    ("demo_cardiology", "Casey Cardiology", "Cardiology"),
    ("demo_cardiology_2", "Avery Cardiology", "Cardiology"),
    ("demo_dermatology", "Dana Dermatology", "Dermatology"),
    ("demo_dermatology_2", "Morgan Dermatology", "Dermatology"),
    ("demo_neurology", "Noor Neurology", "Neurology"),
    ("demo_neurology_2", "Cameron Neurology", "Neurology"),
    ("demo_orthopedics", "Alex Orthopedics", "Orthopedics"),
    ("demo_orthopedics_2", "Taylor Orthopedics", "Orthopedics"),
)
_PASSWORD_ITERATIONS = 180_000


class ServiceError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PASSWORD_ITERATIONS)
    return f"pbkdf2_sha256${_PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"


def _verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, iterations, salt_hex, digest_hex = encoded.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(candidate.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


# Imported after shared service errors and timestamp helpers are defined.
from .checkout import CheckoutOperations
from .clinician_visit import ClinicianVisitOperations
from .plan_followup import PlanFollowupOperations
from .triage import TriageOperations
from .reporting import ReportOperations


class ClinicService(ReportOperations, TriageOperations, ClinicianVisitOperations, PlanFollowupOperations, CheckoutOperations):
    """Owns persistence, access rules, and audit events for the demo."""

    def __init__(self, db_path: str | Path, schedule: ClinicSchedule | None = None):
        self.db_path = str(db_path)
        self.schedule = schedule or ClinicSchedule.from_environment()
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.db_path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.create_function("patient_name_key", 1, self._name_key, deterministic=True)
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as db:
            db.execute("PRAGMA foreign_keys = OFF")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS staff (
                    id INTEGER PRIMARY KEY,
                    username TEXT UNIQUE NOT NULL,
                    display_name TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('admin', 'receptionist', 'medical_assistant', 'clinician')),
                    specialty TEXT,
                    password_hash TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS patients (
                    id INTEGER PRIMARY KEY,
                    first_name TEXT NOT NULL,
                    last_name TEXT NOT NULL,
                    date_of_birth TEXT NOT NULL,
                    care_specialty TEXT,
                    phone TEXT NOT NULL DEFAULT '',
                    email TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS patient_care_specialties (
                    patient_id INTEGER NOT NULL REFERENCES patients(id),
                    specialty TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(patient_id, specialty)
                );
                CREATE TABLE IF NOT EXISTS appointments (
                    id INTEGER PRIMARY KEY,
                    patient_id INTEGER NOT NULL REFERENCES patients(id),
                    clinician_id INTEGER NOT NULL REFERENCES staff(id),
                    starts_at TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'scheduled'
                        CHECK (status IN ('scheduled', 'checked_in', 'cancelled')),
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS visit_notes (
                    id INTEGER PRIMARY KEY,
                    patient_id INTEGER NOT NULL REFERENCES patients(id),
                    appointment_id INTEGER NOT NULL REFERENCES appointments(id),
                    clinician_id INTEGER NOT NULL REFERENCES staff(id),
                    note_text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rooming_records (
                    appointment_id INTEGER PRIMARY KEY REFERENCES appointments(id),
                    patient_id INTEGER NOT NULL REFERENCES patients(id),
                    patient_confirmed INTEGER NOT NULL CHECK (patient_confirmed IN (0, 1)),
                    appointment_confirmed INTEGER NOT NULL CHECK (appointment_confirmed IN (0, 1)),
                    visit_reason TEXT NOT NULL,
                    systolic_bp REAL, diastolic_bp REAL, pulse REAL, temperature_c REAL,
                    respiratory_rate REAL, oxygen_saturation REAL, weight_kg REAL, height_cm REAL,
                    recorded_by INTEGER NOT NULL REFERENCES staff(id),
                    recorded_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS clinician_visits (
                    appointment_id INTEGER PRIMARY KEY REFERENCES appointments(id),
                    patient_id INTEGER NOT NULL REFERENCES patients(id),
                    clinician_id INTEGER NOT NULL REFERENCES staff(id),
                    history_reviewed INTEGER NOT NULL CHECK (history_reviewed IN (0, 1)),
                    assessment TEXT NOT NULL, note_text TEXT NOT NULL,
                    diagnosis TEXT NOT NULL DEFAULT '', medication TEXT NOT NULL DEFAULT '',
                    diagnosis_form TEXT, medications_form TEXT,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS medication_orders (
                    id INTEGER PRIMARY KEY,
                    appointment_id INTEGER NOT NULL REFERENCES appointments(id),
                    patient_id INTEGER NOT NULL REFERENCES patients(id),
                    clinician_id INTEGER NOT NULL REFERENCES staff(id),
                    diagnosis TEXT NOT NULL DEFAULT '',
                    medication TEXT NOT NULL,
                    pharmacy_name TEXT NOT NULL,
                    address_line1 TEXT NOT NULL,
                    address_line2 TEXT NOT NULL DEFAULT '',
                    city TEXT NOT NULL,
                    state TEXT NOT NULL,
                    postal_code TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'saved_in_app',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS visit_test_results (
                    id INTEGER PRIMARY KEY,
                    appointment_id INTEGER NOT NULL REFERENCES appointments(id),
                    patient_id INTEGER NOT NULL REFERENCES patients(id),
                    clinician_id INTEGER NOT NULL REFERENCES staff(id),
                    test_name TEXT NOT NULL,
                    result TEXT NOT NULL,
                    result_date TEXT,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS visit_plan_items (
                    id INTEGER PRIMARY KEY,
                    appointment_id INTEGER NOT NULL REFERENCES appointments(id),
                    patient_id INTEGER NOT NULL REFERENCES patients(id),
                    clinician_id INTEGER NOT NULL REFERENCES staff(id),
                    kind TEXT NOT NULL CHECK (kind IN ('follow_up', 'referral')),
                    summary TEXT NOT NULL, due_date TEXT, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS visit_checkouts (
                    appointment_id INTEGER PRIMARY KEY REFERENCES appointments(id),
                    patient_id INTEGER NOT NULL REFERENCES patients(id),
                    completed_by INTEGER NOT NULL REFERENCES staff(id),
                    instructions TEXT NOT NULL DEFAULT '', completed_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY,
                    actor_id INTEGER NOT NULL REFERENCES staff(id),
                    action TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id INTEGER,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    staff_id INTEGER NOT NULL REFERENCES staff(id),
                    expires_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS patient_accounts (
                    patient_id INTEGER PRIMARY KEY REFERENCES patients(id),
                    email_normalized TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS patient_sessions (
                    token_hash TEXT PRIMARY KEY,
                    patient_id INTEGER NOT NULL REFERENCES patient_accounts(patient_id),
                    expires_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS patient_password_resets (
                    patient_id INTEGER PRIMARY KEY REFERENCES patient_accounts(patient_id),
                    token_hash TEXT UNIQUE NOT NULL,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS confirmation_emails (
                    id INTEGER PRIMARY KEY,
                    appointment_id INTEGER UNIQUE NOT NULL REFERENCES appointments(id),
                    recipient TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    body TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'sent', 'failed', 'not_configured')),
                    created_at TEXT NOT NULL,
                    sent_at TEXT
                );
                CREATE TABLE IF NOT EXISTS agent_reports (
                    id INTEGER PRIMARY KEY,
                    report_type TEXT NOT NULL,
                    created_by INTEGER NOT NULL REFERENCES staff(id),
                    appointment_id INTEGER REFERENCES appointments(id),
                    period_start TEXT,
                    period_end TEXT,
                    scope_key TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(created_by, report_type, scope_key)
                );
            """)
            # One-time portal-link codes are no longer used; discard any pending legacy tokens.
            db.execute("DROP TABLE IF EXISTS patient_link_verifications")
            db.execute("BEGIN IMMEDIATE")
            staff_columns = {row[1] for row in db.execute("PRAGMA table_info(staff)")}
            if "specialty" not in staff_columns:
                db.execute("ALTER TABLE staff ADD COLUMN specialty TEXT")
            patient_columns = {row[1] for row in db.execute("PRAGMA table_info(patients)")}
            if "care_specialty" not in patient_columns:
                db.execute("ALTER TABLE patients ADD COLUMN care_specialty TEXT")
            db.execute("UPDATE staff SET specialty='Primary Care' WHERE role='clinician' AND specialty IS NULL")
            db.execute("UPDATE patients SET care_specialty='Primary Care' WHERE care_specialty IS NULL")
            db.execute("""INSERT OR IGNORE INTO patient_care_specialties(patient_id,specialty,created_at)
                          SELECT id,care_specialty,created_at FROM patients
                          WHERE care_specialty IS NOT NULL AND care_specialty<>''""")
            if db.execute("PRAGMA user_version").fetchone()[0] < 1:
                db.execute("PRAGMA user_version=1")
            if db.execute("PRAGMA user_version").fetchone()[0] < 2:
                self._merge_duplicate_patient_profiles(db)
                db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_patients_unique_normalized_identity
                              ON patients(patient_name_key(first_name), patient_name_key(last_name), date_of_birth)""")
                db.execute("PRAGMA user_version=2")
            if db.execute("PRAGMA user_version").fetchone()[0] < 4:
                db.execute("""INSERT OR IGNORE INTO patient_care_specialties(patient_id,specialty,created_at)
                              SELECT id,care_specialty,created_at FROM patients
                              WHERE care_specialty IS NOT NULL AND care_specialty<>''""")
                db.execute("PRAGMA user_version=4")
            if db.execute("PRAGMA user_version").fetchone()[0] < 5:
                db.execute("DROP TABLE IF EXISTS staff_migration")
                db.execute("""CREATE TABLE staff_migration (
                               id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
                               display_name TEXT NOT NULL,
                               role TEXT NOT NULL CHECK (role IN ('admin', 'receptionist', 'medical_assistant', 'clinician')),
                               specialty TEXT, password_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1
                           )""")
                db.execute("""INSERT INTO staff_migration(id,username,display_name,role,specialty,password_hash,active)
                              SELECT id,username,display_name,role,specialty,password_hash,active FROM staff""")
                db.execute("DROP TABLE staff")
                db.execute("ALTER TABLE staff_migration RENAME TO staff")
                db.execute("PRAGMA user_version=5")
            if db.execute("PRAGMA user_version").fetchone()[0] < 6:
                visit_columns = {row[1] for row in db.execute("PRAGMA table_info(clinician_visits)")}
                if "diagnosis" not in visit_columns:
                    db.execute("ALTER TABLE clinician_visits ADD COLUMN diagnosis TEXT NOT NULL DEFAULT ''")
                if "medication" not in visit_columns:
                    db.execute("ALTER TABLE clinician_visits ADD COLUMN medication TEXT NOT NULL DEFAULT ''")
                db.execute("PRAGMA user_version=6")
            if db.execute("PRAGMA user_version").fetchone()[0] < 7:
                db.execute("PRAGMA user_version=7")
            if db.execute("PRAGMA user_version").fetchone()[0] < 8:
                triage_columns = {row[1] for row in db.execute("PRAGMA table_info(rooming_records)")}
                if "height_cm" not in triage_columns:
                    db.execute("ALTER TABLE rooming_records ADD COLUMN height_cm REAL")
                db.execute("PRAGMA user_version=8")
            if db.execute("PRAGMA user_version").fetchone()[0] < 9:
                visit_columns = {row[1] for row in db.execute("PRAGMA table_info(clinician_visits)")}
                if "diagnosis_form" not in visit_columns:
                    db.execute("ALTER TABLE clinician_visits ADD COLUMN diagnosis_form TEXT")
                if "medications_form" not in visit_columns:
                    db.execute("ALTER TABLE clinician_visits ADD COLUMN medications_form TEXT")
                db.execute("PRAGMA user_version=9")
            if db.execute("PRAGMA user_version").fetchone()[0] < 10:
                db.execute("PRAGMA user_version=10")
            if db.execute("SELECT COUNT(*) FROM staff").fetchone()[0] == 0:
                users = [
                    ("morgan", "Morgan Example", "admin"),
                    ("riley", "Riley Sample", "receptionist"),
                    ("jordan", "Jordan Ellis", "clinician"),
                ]
                db.executemany(
                    "INSERT INTO staff(username, display_name, role, specialty, password_hash) VALUES (?, ?, ?, ?, ?)",
                    [(username, name, role, "Primary Care" if role == "clinician" else None,
                      _hash_password(DEMO_PASSWORD)) for username, name, role in users],
                )
            self._seed_missing_demo_clinicians(db)
            self._seed_missing_demo_staff(db)
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("Database migration found broken foreign-key references.")
            db.commit()
            db.execute("PRAGMA foreign_keys = ON")

    @staticmethod
    def _seed_missing_demo_staff(db: sqlite3.Connection) -> None:
        """Ensure the synthetic demo has a second receptionist and a medical assistant account."""
        for role, candidates in (
            ("receptionist", (("casey", "Casey Sample"), ("receptionist_2", "Jamie Receptionist"))),
            ("medical_assistant", (("avery", "Avery Medical Assistant"), ("demo_medical_assistant_2", "Riley Medical Assistant"))),
        ):
            active_count = db.execute(
                "SELECT COUNT(*) FROM staff WHERE role=? AND active=1", (role,)
            ).fetchone()[0]
            for base_username, display_name in candidates:
                if active_count >= 2:
                    break
                if db.execute("SELECT 1 FROM staff WHERE username=?", (base_username,)).fetchone():
                    continue
                db.execute(
                    "INSERT INTO staff(username,display_name,role,password_hash) VALUES (?,?,?,?)",
                    (base_username, display_name, role, _hash_password(DEMO_PASSWORD)),
                )
                active_count += 1

    @staticmethod
    def _seed_missing_demo_clinicians(db: sqlite3.Connection) -> None:
        """Ensure every care area has at least two selectable demo clinicians."""
        for base_username, display_name, specialty in _DEMO_CLINICIANS:
            active_count = db.execute(
                "SELECT COUNT(*) FROM staff WHERE role='clinician' AND specialty=? AND active=1",
                (specialty,),
            ).fetchone()[0]
            if active_count >= 2:
                continue
            if db.execute("SELECT 1 FROM staff WHERE username=?", (base_username,)).fetchone():
                continue
            if db.execute(
                "SELECT 1 FROM staff WHERE role='clinician' AND specialty=? AND display_name=? AND active=1",
                (specialty, display_name),
            ).fetchone():
                continue
            db.execute(
                "INSERT INTO staff(username,display_name,role,specialty,password_hash) VALUES (?,?, 'clinician', ?, ?)",
                (base_username, display_name, specialty, _hash_password(DEMO_PASSWORD)),
            )

    def _merge_duplicate_patient_profiles(self, db: sqlite3.Connection) -> None:
        rows = db.execute("SELECT * FROM patients ORDER BY id").fetchall()
        groups: dict[tuple[str, str, str], list[sqlite3.Row]] = {}
        for row in rows:
            key = (self._name_key(row["first_name"]), self._name_key(row["last_name"]), row["date_of_birth"])
            groups.setdefault(key, []).append(row)
        duplicate_groups = [group for group in groups.values() if len(group) > 1]
        # Refuse before changing any profile if two portal accounts would need to become one.
        for group in duplicate_groups:
            ids = [row["id"] for row in group]
            placeholders = ",".join("?" for _ in ids)
            account_count = db.execute(
                f"SELECT COUNT(*) FROM patient_accounts WHERE patient_id IN ({placeholders})", ids,
            ).fetchone()[0]
            if account_count > 1:
                raise RuntimeError("Cannot merge duplicate patient records with multiple portal accounts.")

        db.execute("PRAGMA defer_foreign_keys=ON")
        for group in duplicate_groups:
            ids = [row["id"] for row in group]
            def history_score(row: sqlite3.Row) -> tuple[int, int, int, int]:
                pid = row["id"]
                has_account = db.execute("SELECT 1 FROM patient_accounts WHERE patient_id=?", (pid,)).fetchone() is not None
                appointments = db.execute("SELECT COUNT(*) FROM appointments WHERE patient_id=?", (pid,)).fetchone()[0]
                notes = db.execute("SELECT COUNT(*) FROM visit_notes WHERE patient_id=?", (pid,)).fetchone()[0]
                return (int(has_account), appointments, notes, -pid)

            keeper = max(group, key=history_score)
            keeper_id = keeper["id"]
            for duplicate_id in ids:
                if duplicate_id == keeper_id:
                    continue
                duplicate = next(row for row in group if row["id"] == duplicate_id)
                db.execute("UPDATE appointments SET patient_id=? WHERE patient_id=?", (keeper_id, duplicate_id))
                db.execute("UPDATE visit_notes SET patient_id=? WHERE patient_id=?", (keeper_id, duplicate_id))
                db.execute("UPDATE visit_test_results SET patient_id=? WHERE patient_id=?", (keeper_id, duplicate_id))
                db.execute("UPDATE patient_sessions SET patient_id=? WHERE patient_id=?", (keeper_id, duplicate_id))
                db.execute("UPDATE patient_accounts SET patient_id=? WHERE patient_id=?", (keeper_id, duplicate_id))
                db.execute("""INSERT OR IGNORE INTO patient_care_specialties(patient_id,specialty,created_at)
                              SELECT ?,specialty,created_at FROM patient_care_specialties WHERE patient_id=?""",
                           (keeper_id, duplicate_id))
                db.execute("DELETE FROM patient_care_specialties WHERE patient_id=?", (duplicate_id,))
                db.execute("UPDATE audit_events SET entity_id=? WHERE entity_type='patient' AND entity_id=?",
                           (keeper_id, duplicate_id))
                # Keep the surviving profile's preferred specialty; fill only absent contact fields.
                db.execute("""UPDATE patients SET
                              phone=CASE WHEN phone='' THEN ? ELSE phone END,
                              email=CASE WHEN email='' THEN ? ELSE email END
                              WHERE id=?""",
                           (duplicate["phone"], duplicate["email"], keeper_id))
                db.execute("DELETE FROM patients WHERE id=?", (duplicate_id,))

    @staticmethod
    def _actor(actor: dict[str, Any] | None, *roles: str) -> dict[str, Any]:
        if not actor:
            raise ServiceError("Sign in is required.", 401)
        if actor.get("role") not in roles:
            raise ServiceError("Your role cannot perform this action.", 403)
        return actor

    @staticmethod
    def _dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    @staticmethod
    def _text(values: dict[str, Any], key: str) -> str:
        value = values.get(key, "")
        return value.strip() if isinstance(value, str) else ""

    def _audit(self, db: sqlite3.Connection, actor: dict[str, Any], action: str, kind: str, entity_id: int | None = None) -> None:
        db.execute(
            "INSERT INTO audit_events(actor_id, action, entity_type, entity_id, created_at) VALUES (?, ?, ?, ?, ?)",
            (actor["id"], action, kind, entity_id, _utc_now()),
        )

    def authenticate(self, username: str, password: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM staff WHERE username=? AND active=1", (username.strip().lower(),)).fetchone()
        if not row or not _verify_password(password, row["password_hash"]):
            return None
        return {"id": row["id"], "username": row["username"], "display_name": row["display_name"], "role": row["role"]}

    def create_session(self, actor: dict[str, Any]) -> str:
        token = secrets.token_urlsafe(32)
        expires = (datetime.now(timezone.utc) + timedelta(hours=8)).isoformat(timespec="seconds")
        with self._connect() as db:
            db.execute("INSERT INTO sessions(token_hash, staff_id, expires_at) VALUES (?, ?, ?)",
                       (hashlib.sha256(token.encode()).hexdigest(), actor["id"], expires))
        return token

    def session_user(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        now = _utc_now()
        with self._connect() as db:
            row = db.execute(
                """SELECT s.id, s.username, s.display_name, s.role
                   FROM sessions x JOIN staff s ON s.id=x.staff_id
                   WHERE x.token_hash=? AND x.expires_at>? AND s.active=1""",
                (token_hash, now),
            ).fetchone()
            if not row:
                db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))
        return self._dict(row)

    def logout(self, token: str | None) -> None:
        if token:
            with self._connect() as db:
                db.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))

    def begin_patient_signup(self, values: dict[str, Any]) -> dict[str, str]:
        first = self._text(values, "first_name")
        last = self._text(values, "last_name")
        dob = self._text(values, "date_of_birth")
        phone = self._text(values, "phone")
        email = self._text(values, "email")
        email_key = email.casefold()
        password = values.get("password") if isinstance(values.get("password"), str) else ""
        specialty = self._text(values, "care_specialty")
        local, separator, domain = email.partition("@")
        if not first or not last or len(password) < 12 or specialty not in SPECIALTIES:
            raise ServiceError("Complete the required fields and use a password of at least 12 characters.")
        if (not separator or not local or not domain or domain.count(".") < 1 or email.count("@") != 1
                or len(email) > 254 or any(ch.isspace() for ch in email)
                or domain.startswith(".") or domain.endswith(".")):
            raise ServiceError("Enter a valid email address.")
        try:
            birth_date = date.fromisoformat(dob)
        except ValueError:
            raise ServiceError("Enter a valid date of birth.")
        if birth_date > date.today():
            raise ServiceError("Date of birth cannot be in the future.")

        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            matches = self._patient_duplicate_rows(db, first, last, dob, phone, email)
            exact = [row for row in matches if (
                row["date_of_birth"] == dob
                and self._name_key(row["first_name"]) == self._name_key(first)
                and self._name_key(row["last_name"]) == self._name_key(last)
                and row["email"].strip().casefold() == email_key
            )]
            if matches:
                if len(matches) != 1 or len(exact) != 1:
                    return {"action": "contact_staff"}
                patient_id = exact[0]["id"]
                account = db.execute("SELECT 1 FROM patient_accounts WHERE patient_id=?", (patient_id,)).fetchone()
                if account:
                    return {"action": "contact_staff"}
                try:
                    db.execute(
                        "INSERT INTO patient_accounts(patient_id, email_normalized, password_hash, created_at) VALUES (?, ?, ?, ?)",
                        (patient_id, email_key, _hash_password(password), _utc_now()),
                    )
                except sqlite3.IntegrityError:
                    return {"action": "contact_staff"}
                self._add_patient_care_area(db, patient_id, specialty)
                return {"action": "account_linked"}

            cursor = db.execute(
                """INSERT INTO patients(first_name, last_name, date_of_birth, care_specialty, phone, email, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (first, last, dob, specialty, phone, email, _utc_now()),
            )
            patient_id = cursor.lastrowid
            self._add_patient_care_area(db, patient_id, specialty)
            db.execute(
                "INSERT INTO patient_accounts(patient_id, email_normalized, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (patient_id, email_key, _hash_password(password), _utc_now()),
            )
        return {"action": "account_created"}

    def authenticate_patient(self, email: str, password: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                """SELECT p.id, p.first_name, p.last_name, p.care_specialty, a.email_normalized, a.password_hash
                   FROM patient_accounts a JOIN patients p ON p.id=a.patient_id
                   WHERE a.email_normalized=? AND a.active=1""", (email.strip().casefold(),),
            ).fetchone()
            care_specialties = self._patient_care_areas(db, row["id"], row["care_specialty"]) if row else []
        if not row or not _verify_password(password, row["password_hash"]):
            return None
        return {"id": row["id"], "patient_id": row["id"], "email": row["email_normalized"],
                "display_name": row["first_name"] + " " + row["last_name"],
                "care_specialty": row["care_specialty"], "care_specialties": care_specialties, "role": "patient"}

    def create_patient_session(self, actor: dict[str, Any]) -> str:
        actor = self._actor(actor, "patient")
        token = secrets.token_urlsafe(32)
        expires = (datetime.now(timezone.utc) + timedelta(hours=8)).isoformat(timespec="seconds")
        with self._connect() as db:
            db.execute("INSERT INTO patient_sessions(token_hash, patient_id, expires_at) VALUES (?, ?, ?)",
                       (hashlib.sha256(token.encode()).hexdigest(), actor["patient_id"], expires))
        return token

    def patient_session_user(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with self._connect() as db:
            row = db.execute(
                """SELECT p.id, p.first_name, p.last_name, p.care_specialty, a.email_normalized
                   FROM patient_sessions x JOIN patient_accounts a ON a.patient_id=x.patient_id
                   JOIN patients p ON p.id=x.patient_id
                   WHERE x.token_hash=? AND x.expires_at>? AND a.active=1""",
                (token_hash, _utc_now()),
            ).fetchone()
            care_specialties = self._patient_care_areas(db, row["id"], row["care_specialty"]) if row else []
            if not row:
                db.execute("DELETE FROM patient_sessions WHERE token_hash=?", (token_hash,))
        if not row:
            return None
        return {"id": row["id"], "patient_id": row["id"], "email": row["email_normalized"],
                "display_name": row["first_name"] + " " + row["last_name"],
                "care_specialty": row["care_specialty"], "care_specialties": care_specialties, "role": "patient"}

    def logout_patient(self, token: str | None) -> None:
        if token:
            with self._connect() as db:
                db.execute("DELETE FROM patient_sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))

    def get_patient_profile(self, actor: dict[str, Any] | None) -> dict[str, Any]:
        actor = self._actor(actor, "patient")
        with self._connect() as db:
            row = db.execute(
                "SELECT id, first_name, last_name, date_of_birth, care_specialty, phone, email FROM patients WHERE id=?",
                (actor["patient_id"],),
            ).fetchone()
            profile = dict(row)
            profile["care_specialties"] = self._patient_care_areas(db, row["id"], row["care_specialty"])
        return profile

    def update_patient_care_specialty(self, actor: dict[str, Any] | None, specialty: str) -> dict[str, Any]:
        actor = self._actor(actor, "patient")
        if specialty not in SPECIALTIES:
            raise ServiceError("Choose a valid area of care.")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute("UPDATE patients SET care_specialty=? WHERE id=?", (specialty, actor["patient_id"]))
            if cursor.rowcount != 1:
                raise ServiceError("Patient profile not found.", 404)
            self._add_patient_care_area(db, actor["patient_id"], specialty)
            care_specialties = self._patient_care_areas(db, actor["patient_id"], specialty)
        return {**actor, "care_specialty": specialty, "care_specialties": care_specialties}

    def list_patient_appointments(self, actor: dict[str, Any] | None) -> list[dict[str, Any]]:
        actor = self._actor(actor, "patient")
        with self._connect() as db:
            rows = db.execute(
                """SELECT a.id, a.starts_at, a.reason,
                          CASE WHEN c.appointment_id IS NOT NULL THEN 'completed' ELSE a.status END AS status,
                          s.display_name AS clinician_name, s.specialty,
                          COALESCE(c.instructions, '') AS follow_up_instructions
                   FROM appointments a JOIN staff s ON s.id=a.clinician_id
                   LEFT JOIN visit_checkouts c ON c.appointment_id=a.id
                   WHERE a.patient_id=? ORDER BY a.starts_at""", (actor["patient_id"],),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_patient_visit_summaries(self, actor: dict[str, Any] | None) -> list[dict[str, Any]]:
        """Return the signed-in patient's own clinician-approved portal results only."""
        actor = self._actor(actor, "patient")
        with self._connect() as db:
            visits = db.execute(
                """SELECT v.appointment_id, v.diagnosis, v.medication, v.diagnosis_form,
                          v.medications_form, v.updated_at, a.starts_at,
                          s.display_name AS clinician_name, s.specialty
                   FROM clinician_visits v
                   JOIN appointments a ON a.id=v.appointment_id
                   JOIN staff s ON s.id=v.clinician_id
                   WHERE v.patient_id=? AND a.patient_id=?
                   ORDER BY a.starts_at DESC""",
                (actor["patient_id"], actor["patient_id"]),
            ).fetchall()
            output = []
            for visit in visits:
                diagnosis = None
                medications = []
                try:
                    diagnosis = json.loads(visit["diagnosis_form"] or "null")
                except (TypeError, json.JSONDecodeError):
                    pass
                try:
                    medications = json.loads(visit["medications_form"] or "[]")
                except (TypeError, json.JSONDecodeError):
                    pass
                if isinstance(diagnosis, dict):
                    diagnosis = {"name": diagnosis.get("name"),
                                 "icd10_code": diagnosis.get("icd10_code")}
                else:
                    legacy_diagnosis = (visit["diagnosis"] or "").split("\n", 1)[0]
                    name, separator, code = legacy_diagnosis.partition(" · ICD-10 ")
                    diagnosis = {"name": name or None,
                                 "icd10_code": code if separator else None}
                if not isinstance(medications, list):
                    medications = []
                medications = [
                    {field: entry.get(field) for field in
                     ("name", "strength", "dose", "route", "frequency", "duration", "quantity", "refills", "instructions")}
                    for entry in medications if isinstance(entry, dict)
                ]
                orders = db.execute(
                    """SELECT medication, pharmacy_name, address_line1, address_line2,
                              city, state, postal_code, created_at
                       FROM medication_orders WHERE appointment_id=? AND patient_id=?
                       ORDER BY id""",
                    (visit["appointment_id"], actor["patient_id"]),
                ).fetchall()
                tests = db.execute(
                    """SELECT test_name, result, result_date, created_at
                       FROM visit_test_results WHERE appointment_id=? AND patient_id=?
                       ORDER BY result_date DESC, id DESC""",
                    (visit["appointment_id"], actor["patient_id"]),
                ).fetchall()
                output.append({
                    "appointment_id": visit["appointment_id"], "starts_at": visit["starts_at"],
                    "clinician_name": visit["clinician_name"], "specialty": visit["specialty"],
                    "updated_at": visit["updated_at"], "diagnosis": diagnosis,
                    "medications": medications,
                    "pharmacy_orders": [dict(row) for row in orders],
                    "test_results": [dict(row) for row in tests],
                })
        return output

    def list_staff(self, actor: dict[str, Any] | None) -> list[dict[str, Any]]:
        actor = self._actor(actor, "admin")
        with self._connect() as db:
            rows = db.execute("SELECT id, username, display_name, role, specialty, active FROM staff ORDER BY display_name").fetchall()
            self._audit(db, actor, "staff.listed", "staff")
        return [dict(row) for row in rows]

    def reset_staff_password(
        self, actor: dict[str, Any] | None, staff_id: int, new_password: str
    ) -> dict[str, str]:
        actor = self._actor(actor, "admin")
        if not isinstance(new_password, str) or len(new_password) < 12:
            raise ServiceError("Choose a temporary password with at least 12 characters.")
        with self._connect() as db:
            target = db.execute("SELECT id FROM staff WHERE id=? AND active=1", (staff_id,)).fetchone()
            if not target:
                raise ServiceError("Active staff account not found.", 404)
            db.execute("UPDATE staff SET password_hash=? WHERE id=?", (_hash_password(new_password), staff_id))
            db.execute("DELETE FROM sessions WHERE staff_id=?", (staff_id,))
            self._audit(db, actor, "staff.password_reset", "staff", staff_id)
        return {"message": "Temporary password set. Share it with the staff member privately."}

    def create_staff(self, actor: dict[str, Any] | None, values: dict[str, Any]) -> dict[str, Any]:
        actor = self._actor(actor, "admin")
        username = self._text(values, "username").lower()
        name = self._text(values, "display_name")
        role = self._text(values, "role")
        specialty = self._text(values, "specialty") if role == "clinician" else ""
        password_value = values.get("password", "")
        password = password_value if isinstance(password_value, str) else ""
        if not username or not name or role not in _ROLES or len(password) < 12:
            raise ServiceError("Provide a username, display name, valid role, and password of at least 12 characters.")
        if role == "clinician" and specialty not in SPECIALTIES:
            raise ServiceError("Choose a valid specialty for the clinician.")
        try:
            with self._connect() as db:
                cursor = db.execute(
                    "INSERT INTO staff(username, display_name, role, specialty, password_hash) VALUES (?, ?, ?, ?, ?)",
                    (username, name, role, specialty or None, _hash_password(password)),
                )
                staff_id = cursor.lastrowid
                self._audit(db, actor, "staff.created", "staff", staff_id)
        except sqlite3.IntegrityError as exc:
            raise ServiceError("That username is already in use.") from exc
        return {"id": staff_id, "username": username, "display_name": name, "role": role,
                "specialty": specialty or None, "active": 1}

    def list_specialties(self, actor: dict[str, Any] | None = None) -> list[str]:
        if actor:
            self._actor(actor, "admin", "receptionist", "clinician", "patient")
        return list(SPECIALTIES)

    def list_patients(self, actor: dict[str, Any] | None) -> list[dict[str, Any]]:
        actor = self._actor(actor, "receptionist", "clinician")
        with self._connect() as db:
            if actor["role"] == "clinician":
                rows = db.execute(
                    """SELECT DISTINCT p.* FROM patients p JOIN appointments a ON a.patient_id=p.id
                       WHERE a.clinician_id=? ORDER BY p.last_name, p.first_name""", (actor["id"],)
                ).fetchall()
            else:
                rows = db.execute("SELECT * FROM patients ORDER BY id DESC").fetchall()
            self._audit(db, actor, "patient.directory_viewed", "patient")
            for row in rows:
                self._audit(db, actor, "patient.viewed", "patient", row["id"])
            result = []
            for row in rows:
                item = dict(row)
                item["care_specialties"] = self._patient_care_areas(db, row["id"], row["care_specialty"])
                result.append(item)
        return result

    @staticmethod
    def _patient_care_areas(db: sqlite3.Connection, patient_id: int, fallback: str | None = None) -> list[str]:
        rows = db.execute("SELECT specialty FROM patient_care_specialties WHERE patient_id=?", (patient_id,)).fetchall()
        areas = {row["specialty"] for row in rows}
        if not areas and fallback:
            areas.add(fallback)
        return sorted(areas, key=lambda area: (SPECIALTIES.index(area) if area in SPECIALTIES else len(SPECIALTIES), area))

    @staticmethod
    def _add_patient_care_area(db: sqlite3.Connection, patient_id: int, specialty: str) -> bool:
        cursor = db.execute(
            "INSERT OR IGNORE INTO patient_care_specialties(patient_id,specialty,created_at) VALUES (?,?,?)",
            (patient_id, specialty, _utc_now()),
        )
        return cursor.rowcount == 1

    @staticmethod
    def _phone_key(value: str) -> str:
        return "".join(character for character in value if character.isdigit())

    @staticmethod
    def _name_key(value: str) -> str:
        return " ".join(value.casefold().split())

    def _patient_duplicate_rows(
        self, db: sqlite3.Connection, first: str, last: str, dob: str, phone: str, email: str,
    ) -> list[sqlite3.Row]:
        phone_key = self._phone_key(phone)
        email_key = email.strip().casefold()
        rows = db.execute("SELECT id, first_name, last_name, date_of_birth, phone, email FROM patients").fetchall()
        return [row for row in rows if (
            (self._name_key(row["first_name"]) == self._name_key(first)
             and self._name_key(row["last_name"]) == self._name_key(last)
             and row["date_of_birth"] == dob)
            or (email_key and row["email"].strip().casefold() == email_key)
            or (phone_key and self._phone_key(row["phone"]) == phone_key)
        )]

    def find_patient_duplicates(self, actor: dict[str, Any] | None, values: dict[str, Any]) -> list[dict[str, Any]]:
        self._actor(actor, "receptionist")
        first = self._text(values, "first_name")
        last = self._text(values, "last_name")
        dob = self._text(values, "date_of_birth")
        phone = self._text(values, "phone")
        email = self._text(values, "email")
        if not first or not last or not dob:
            raise ServiceError("Enter first name, last name, and date of birth to check for duplicates.")
        with self._connect() as db:
            rows = self._patient_duplicate_rows(db, first, last, dob, phone, email)
        # Return only the fields needed to distinguish a possible match; contact details stay private.
        return [{key: row[key] for key in ("id", "first_name", "last_name", "date_of_birth")} for row in rows]

    def create_patient(self, actor: dict[str, Any] | None, values: dict[str, Any]) -> dict[str, Any]:
        actor = self._actor(actor, "receptionist")
        first = self._text(values, "first_name")
        last = self._text(values, "last_name")
        dob = self._text(values, "date_of_birth")
        email = self._text(values, "email")
        care_specialty = self._text(values, "care_specialty") or "Primary Care"
        if not first or not last or not dob:
            raise ServiceError("First name, last name, and date of birth are required.")
        if care_specialty not in SPECIALTIES:
            raise ServiceError("Choose a valid area of care.")
        local, separator, domain = email.partition("@")
        if (not separator or not local or not domain or domain.count(".") < 1
                or email.count("@") != 1 or len(email) > 254 or any(ch.isspace() for ch in email)
                or domain.startswith(".") or domain.endswith(".")):
            raise ServiceError("A valid email address is required for appointment confirmations.")
        try:
            birth_date = date.fromisoformat(dob)
        except ValueError:
            raise ServiceError("Enter a valid date of birth.")
        if birth_date > date.today():
            raise ServiceError("Date of birth cannot be in the future.")
        phone = self._text(values, "phone")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            duplicates = self._patient_duplicate_rows(db, first, last, dob, phone, email)
            identity = [row for row in duplicates if (
                self._name_key(row["first_name"]) == self._name_key(first)
                and self._name_key(row["last_name"]) == self._name_key(last)
                and row["date_of_birth"] == dob
            )]
            if identity:
                patient_id = identity[0]["id"]
                specialty_added = self._add_patient_care_area(db, patient_id, care_specialty)
                if specialty_added:
                    self._audit(db, actor, "patient.specialty_added", "patient", patient_id)
                row = db.execute("SELECT * FROM patients WHERE id=?", (patient_id,)).fetchone()
                return {**dict(row), "created": False, "specialty_added": specialty_added,
                        "care_specialties": self._patient_care_areas(db, patient_id, row["care_specialty"])}
            if duplicates:
                raise ServiceError("A matching patient record already exists. Use the existing profile instead of registering again.", 409)
            try:
                cursor = db.execute(
                    """INSERT INTO patients(first_name, last_name, date_of_birth, care_specialty, phone, email, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (first, last, dob, care_specialty, phone, email, _utc_now()),
                )
            except sqlite3.IntegrityError as exc:
                raise ServiceError("A patient with this name and date of birth already exists. Use the existing profile instead.", 409) from exc
            patient_id = cursor.lastrowid
            self._add_patient_care_area(db, patient_id, care_specialty)
            self._audit(db, actor, "patient.created", "patient", patient_id)
            row = db.execute("SELECT * FROM patients WHERE id=?", (patient_id,)).fetchone()
            care_specialties = self._patient_care_areas(db, patient_id, care_specialty)
        return {**dict(row), "created": True, "specialty_added": True, "care_specialties": care_specialties}

    def update_patient(self, actor: dict[str, Any] | None, patient_id: int, values: dict[str, Any]) -> dict[str, Any]:
        actor = self._actor(actor, "receptionist")
        first = self._text(values, "first_name")
        last = self._text(values, "last_name")
        dob = self._text(values, "date_of_birth")
        phone = self._text(values, "phone")
        email = self._text(values, "email")
        specialty = self._text(values, "care_specialty")
        areas_value = values.get("care_specialties")
        if not first or not last or not dob:
            raise ServiceError("First name, last name, and date of birth are required.")
        local, separator, domain = email.partition("@")
        if (not separator or not local or not domain or domain.count(".") < 1
                or email.count("@") != 1 or len(email) > 254 or any(ch.isspace() for ch in email)
                or domain.startswith(".") or domain.endswith(".")):
            raise ServiceError("A valid email address is required for appointment confirmations.")
        try:
            birth_date = date.fromisoformat(dob)
        except ValueError:
            raise ServiceError("Enter a valid date of birth.")
        if birth_date > date.today():
            raise ServiceError("Date of birth cannot be in the future.")
        if (not isinstance(areas_value, list) or not areas_value
                or any(not isinstance(area, str) or area not in SPECIALTIES for area in areas_value)
                or len(set(areas_value)) != len(areas_value)):
            raise ServiceError("Select at least one valid area of care.")
        if specialty not in areas_value:
            raise ServiceError("The default area of care must be one of the selected areas.")

        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT id FROM patients WHERE id=?", (patient_id,)).fetchone()
            if not current:
                raise ServiceError("Patient not found.", 404)
            duplicates = [row for row in self._patient_duplicate_rows(db, first, last, dob, phone, email)
                          if row["id"] != patient_id]
            if duplicates:
                raise ServiceError("These details match another patient. Correct the information before saving.", 409)
            try:
                db.execute("""UPDATE patients SET first_name=?,last_name=?,date_of_birth=?,phone=?,email=?,care_specialty=?
                              WHERE id=?""", (first, last, dob, phone, email, specialty, patient_id))
                account = db.execute("SELECT 1 FROM patient_accounts WHERE patient_id=?", (patient_id,)).fetchone()
                if account:
                    db.execute("UPDATE patient_accounts SET email_normalized=? WHERE patient_id=?",
                               (email.strip().casefold(), patient_id))
            except sqlite3.IntegrityError as exc:
                raise ServiceError("These details match another patient. Correct the information before saving.", 409) from exc
            db.execute("DELETE FROM patient_care_specialties WHERE patient_id=?", (patient_id,))
            db.executemany(
                "INSERT INTO patient_care_specialties(patient_id,specialty,created_at) VALUES (?,?,?)",
                [(patient_id, area, _utc_now()) for area in areas_value],
            )
            self._audit(db, actor, "patient.updated", "patient", patient_id)
            row = db.execute("SELECT * FROM patients WHERE id=?", (patient_id,)).fetchone()
            care_specialties = self._patient_care_areas(db, patient_id, specialty)
        return {**dict(row), "care_specialties": care_specialties}

    def list_appointments(self, actor: dict[str, Any] | None) -> list[dict[str, Any]]:
        actor = self._actor(actor, "receptionist", "clinician")
        with self._connect() as db:
            query = """SELECT a.*, p.first_name, p.last_name, s.display_name AS clinician_name,
                              s.username AS clinician_username,
                              CASE WHEN c.appointment_id IS NOT NULL THEN 'completed' ELSE a.status END AS display_status,
                              CASE WHEN r.appointment_id IS NOT NULL THEN 1 ELSE 0 END AS has_rooming,
                              CASE WHEN v.appointment_id IS NOT NULL THEN 1 ELSE 0 END AS has_clinician_visit,
                              CASE WHEN c.appointment_id IS NOT NULL THEN 1 ELSE 0 END AS has_checkout
                       FROM appointments a JOIN patients p ON p.id=a.patient_id
                       JOIN staff s ON s.id=a.clinician_id
                       LEFT JOIN rooming_records r ON r.appointment_id=a.id
                       LEFT JOIN clinician_visits v ON v.appointment_id=a.id
                       LEFT JOIN visit_checkouts c ON c.appointment_id=a.id"""
            if actor["role"] == "clinician":
                rows = db.execute(query + " WHERE a.clinician_id=? ORDER BY a.starts_at", (actor["id"],)).fetchall()
            else:
                rows = db.execute(query + " ORDER BY a.starts_at").fetchall()
            self._audit(db, actor, "appointments.viewed", "appointment")
        result = []
        for row in rows:
            item = dict(row)
            item["status"] = item.pop("display_status")
            result.append(item)
        return result

    def list_appointment_activity(self, actor: dict[str, Any] | None, appointment_id: int) -> list[dict[str, Any]]:
        actor = self._actor(actor, "admin", "receptionist")
        with self._connect() as db:
            if not db.execute("SELECT 1 FROM appointments WHERE id=?", (appointment_id,)).fetchone():
                raise ServiceError("Appointment not found.", 404)
            rows = db.execute(
                """SELECT e.id, s.display_name AS actor, e.action, e.created_at
                   FROM audit_events e JOIN staff s ON s.id=e.actor_id
                   WHERE e.entity_type='appointment' AND e.entity_id=?
                   ORDER BY e.id DESC LIMIT 100""",
                (appointment_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_clinicians(self, actor: dict[str, Any] | None, specialty: str | None = None) -> list[dict[str, Any]]:
        actor = self._actor(actor, "receptionist", "patient")
        if actor["role"] == "patient":
            if specialty is not None and specialty != actor["care_specialty"]:
                raise ServiceError("Clinician recommendations must match your selected area of care.", 403)
            specialty = actor["care_specialty"]
        if specialty is not None and specialty not in SPECIALTIES:
            raise ServiceError("Choose a valid specialty.")
        with self._connect() as db:
            query = "SELECT id, username, display_name, specialty FROM staff WHERE role='clinician' AND active=1"
            params: tuple[str, ...] = ()
            if specialty is not None:
                query += " AND specialty=?"
                params = (specialty,)
            rows = db.execute(query + " ORDER BY display_name", params).fetchall()
        return [dict(row) for row in rows]

    def list_demo_staff_logins(self) -> list[dict[str, Any]]:
        """Return public labels and whether seeded sample passwords are still active."""
        with self._connect() as db:
            rows = db.execute(
                """SELECT username, display_name, role, specialty, password_hash FROM staff
                   WHERE active=1 ORDER BY role, display_name"""
            ).fetchall()
        return [
            {
                "username": row["username"], "display_name": row["display_name"],
                "role": row["role"], "specialty": row["specialty"],
                "uses_sample_password": _verify_password(DEMO_PASSWORD, row["password_hash"]),
            }
            for row in rows
        ]

    def list_triage_appointments(self, actor: dict[str, Any] | None) -> list[dict[str, Any]]:
        actor = self._actor(actor, "medical_assistant")
        with self._connect() as db:
            rows = db.execute(
                """SELECT a.id, a.patient_id, a.starts_at, a.reason, a.status,
                          p.first_name, p.last_name, s.display_name AS clinician_name,
                          CASE WHEN r.appointment_id IS NOT NULL THEN 1 ELSE 0 END AS has_rooming
                   FROM appointments a
                   JOIN patients p ON p.id=a.patient_id JOIN staff s ON s.id=a.clinician_id
                   LEFT JOIN rooming_records r ON r.appointment_id=a.id
                   LEFT JOIN clinician_visits v ON v.appointment_id=a.id
                   LEFT JOIN visit_checkouts c ON c.appointment_id=a.id
                   WHERE a.status IN ('scheduled', 'checked_in')
                     AND v.appointment_id IS NULL AND c.appointment_id IS NULL
                   ORDER BY a.starts_at"""
            ).fetchall()
            self._audit(db, actor, "triage.queue_viewed", "appointment")
        return [dict(row) for row in rows]

    def change_staff_password(
        self, actor: dict[str, Any] | None, current_password: str, new_password: str
    ) -> dict[str, str]:
        actor = self._actor(actor, "admin", "receptionist", "medical_assistant", "clinician")
        self._validate_password_change(current_password, new_password)
        with self._connect() as db:
            row = db.execute("SELECT password_hash FROM staff WHERE id=? AND active=1", (actor["id"],)).fetchone()
            if not row or not _verify_password(current_password, row["password_hash"]):
                raise ServiceError("Current password is incorrect.", 403)
            db.execute("UPDATE staff SET password_hash=? WHERE id=?", (_hash_password(new_password), actor["id"]))
            self._audit(db, actor, "staff.password_changed", "staff", actor["id"])
        return {"message": "Password updated."}

    def request_patient_password_reset(self, email: str, email_delivery_enabled: bool) -> dict[str, str] | None:
        normalized = email.strip().casefold() if isinstance(email, str) else ""
        if not normalized or not email_delivery_enabled:
            return None
        now = datetime.now(timezone.utc)
        with self._connect() as db:
            account = db.execute(
                "SELECT patient_id FROM patient_accounts WHERE email_normalized=? AND active=1", (normalized,)
            ).fetchone()
            if not account:
                return None
            patient_id = account["patient_id"]
            prior = db.execute(
                "SELECT created_at FROM patient_password_resets WHERE patient_id=?", (patient_id,)
            ).fetchone()
            if prior and datetime.fromisoformat(prior["created_at"]) > now - timedelta(minutes=1):
                return None
            code = secrets.token_urlsafe(32)
            db.execute(
                """INSERT INTO patient_password_resets(patient_id,token_hash,expires_at,created_at)
                   VALUES (?,?,?,?) ON CONFLICT(patient_id) DO UPDATE SET
                   token_hash=excluded.token_hash,expires_at=excluded.expires_at,created_at=excluded.created_at""",
                (patient_id, hashlib.sha256(code.encode()).hexdigest(),
                 (now + timedelta(minutes=30)).isoformat(timespec="seconds"), now.isoformat(timespec="seconds")),
            )
            return {"recipient": normalized, "code": code}

    def revoke_patient_password_reset(self, code: str) -> None:
        if not code:
            return
        with self._connect() as db:
            db.execute("DELETE FROM patient_password_resets WHERE token_hash=?",
                       (hashlib.sha256(code.encode()).hexdigest(),))

    def complete_patient_password_reset(self, email: str, code: str, new_password: str) -> dict[str, str]:
        normalized = email.strip().casefold() if isinstance(email, str) else ""
        self._validate_password_change("", new_password)
        if not normalized or not code:
            raise ServiceError("The reset code is invalid or expired.", 400)
        token_hash = hashlib.sha256(code.encode()).hexdigest()
        now = datetime.now(timezone.utc)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            reset = db.execute(
                """SELECT r.patient_id,r.expires_at FROM patient_password_resets r
                   JOIN patient_accounts a ON a.patient_id=r.patient_id
                   WHERE r.token_hash=? AND a.email_normalized=? AND a.active=1""",
                (token_hash, normalized),
            ).fetchone()
            if not reset or datetime.fromisoformat(reset["expires_at"]) <= now:
                raise ServiceError("The reset code is invalid or expired.", 400)
            patient_id = reset["patient_id"]
            db.execute("UPDATE patient_accounts SET password_hash=? WHERE patient_id=?",
                       (_hash_password(new_password), patient_id))
            db.execute("DELETE FROM patient_password_resets WHERE patient_id=?", (patient_id,))
            db.execute("DELETE FROM patient_sessions WHERE patient_id=?", (patient_id,))
        return {"message": "Password reset. You can now sign in with your new password."}

    def change_patient_password(
        self, actor: dict[str, Any] | None, current_password: str, new_password: str
    ) -> dict[str, str]:
        actor = self._actor(actor, "patient")
        self._validate_password_change(current_password, new_password)
        with self._connect() as db:
            row = db.execute(
                "SELECT password_hash FROM patient_accounts WHERE patient_id=? AND active=1",
                (actor["patient_id"],),
            ).fetchone()
            if not row or not _verify_password(current_password, row["password_hash"]):
                raise ServiceError("Current password is incorrect.", 403)
            db.execute(
                "UPDATE patient_accounts SET password_hash=? WHERE patient_id=?",
                (_hash_password(new_password), actor["patient_id"]),
            )
        return {"message": "Password updated."}

    @staticmethod
    def _validate_password_change(current_password: str, new_password: str) -> None:
        if not isinstance(new_password, str) or len(new_password) < 12:
            raise ServiceError("Choose a password with at least 12 characters.")
        if new_password == current_password:
            raise ServiceError("Choose a new password that differs from the current one.")

    def _slots_for_clinician(
        self, db: sqlite3.Connection, clinician_id: int, slot_date: date, now: datetime | None = None,
        exclude_appointment_id: int | None = None,
    ) -> list[dict[str, str]]:
        query = """SELECT starts_at FROM appointments
                   WHERE clinician_id=? AND substr(starts_at, 1, 10)=?
                     AND status IN ('scheduled', 'checked_in')"""
        params: list[Any] = [clinician_id, slot_date.isoformat()]
        if exclude_appointment_id is not None:
            query += " AND id<>?"
            params.append(exclude_appointment_id)
        rows = db.execute(query, params).fetchall()
        return self.schedule.available_slots(slot_date, [row["starts_at"] for row in rows], now)

    def available_slots(
        self, actor: dict[str, Any] | None, clinician_username: str, slot_date: str,
        now: datetime | None = None,
    ) -> list[dict[str, str]]:
        actor = self._actor(actor, "receptionist", "clinician", "patient")
        username = clinician_username.strip().lower()
        if actor["role"] == "clinician" and actor["username"] != username:
            raise ServiceError("Clinicians can only check their own availability.", 403)
        try:
            requested_date = date.fromisoformat(slot_date)
        except ValueError:
            raise ServiceError("Choose a valid appointment date.")
        with self._connect() as db:
            clinician = db.execute(
                "SELECT id, specialty FROM staff WHERE username=? AND role='clinician' AND active=1", (username,)
            ).fetchone()
            if not clinician:
                raise ServiceError("Choose an active clinician.")
            if actor["role"] == "patient":
                patient = db.execute("SELECT care_specialty FROM patients WHERE id=?", (actor["patient_id"],)).fetchone()
                if not patient or clinician["specialty"] != patient["care_specialty"]:
                    raise ServiceError("Choose a clinician in your selected area of care.", 403)
            slots = self._slots_for_clinician(db, clinician["id"], requested_date, now)
            if actor["role"] != "patient":
                self._audit(db, actor, "availability.checked", "staff", clinician["id"])
        return slots

    def available_reschedule_slots(
        self, actor: dict[str, Any] | None, appointment_id: int, slot_date: str,
        now: datetime | None = None,
    ) -> list[dict[str, str]]:
        actor = self._actor(actor, "receptionist")
        try:
            requested_date = date.fromisoformat(slot_date)
        except ValueError:
            raise ServiceError("Choose a valid appointment date.")
        with self._connect() as db:
            appointment = db.execute(
                "SELECT clinician_id, status, starts_at FROM appointments WHERE id=?", (appointment_id,)
            ).fetchone()
            if not appointment:
                raise ServiceError("Appointment not found.", 404)
            if appointment["status"] != "scheduled":
                raise ServiceError("Only scheduled appointments can be rescheduled.")
            slots = self._slots_for_clinician(
                db, appointment["clinician_id"], requested_date, now,
                exclude_appointment_id=appointment_id,
            )
            if requested_date.isoformat() == appointment["starts_at"][:10]:
                slots = [slot for slot in slots if slot["starts_at"] != appointment["starts_at"]]
            self._audit(db, actor, "availability.checked", "appointment", appointment_id)
        return slots

    def _confirmation_body(self, patient_name: str, clinician_name: str, starts_at: str) -> str:
        appointment_time = datetime.fromisoformat(starts_at)
        formatted = appointment_time.strftime("%A, %B %d, %Y at %I:%M %p")
        return (
            f"Hello {patient_name},\n\n"
            f"Your appointment with {clinician_name} is confirmed for {formatted} "
            "in the clinic's local time.\n\n"
            "If you need to change your appointment, please contact the clinic.\n\n"
            "Clinic Desk Demo"
        )

    def _upsert_confirmation(self, db: sqlite3.Connection, appointment_id: int, subject: str) -> int:
        details = db.execute(
            """SELECT a.starts_at, p.first_name, p.last_name, p.email, s.display_name AS clinician_name
               FROM appointments a JOIN patients p ON p.id=a.patient_id
               JOIN staff s ON s.id=a.clinician_id WHERE a.id=?""", (appointment_id,)
        ).fetchone()
        body = self._confirmation_body(
            f"{details['first_name']} {details['last_name']}", details["clinician_name"], details["starts_at"]
        )
        db.execute(
            """INSERT INTO confirmation_emails(appointment_id, recipient, subject, body, status, created_at)
               VALUES (?, ?, ?, ?, 'pending', ?)
               ON CONFLICT(appointment_id) DO UPDATE SET recipient=excluded.recipient,
                   subject=excluded.subject, body=excluded.body, status='pending',
                   created_at=excluded.created_at, sent_at=NULL""",
            (appointment_id, details["email"], subject, body, _utc_now()),
        )
        return db.execute(
            "SELECT id FROM confirmation_emails WHERE appointment_id=?", (appointment_id,)
        ).fetchone()["id"]

    def create_appointment(self, actor: dict[str, Any] | None, values: dict[str, Any]) -> dict[str, Any]:
        if actor and actor.get("role") == "patient":
            actor = self._actor(actor, "patient")
            patient_id = actor["patient_id"]
        else:
            actor = self._actor(actor, "receptionist")
            try:
                patient_id = int(values.get("patient_id"))
            except (TypeError, ValueError):
                raise ServiceError("Choose a patient.")
        username = self._text(values, "clinician_username").lower()
        starts_at = self._text(values, "starts_at")
        reason = self._text(values, "reason")
        if not starts_at or not reason:
            raise ServiceError("Appointment date and reason are required.")
        try:
            requested_start = datetime.fromisoformat(starts_at)
        except ValueError:
            raise ServiceError("Enter a valid appointment date and time.")
        if requested_start.tzinfo is not None:
            raise ServiceError("Appointment time must use the clinic's local time.")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            patient = db.execute("SELECT id, email, care_specialty FROM patients WHERE id=?", (patient_id,)).fetchone()
            clinician = db.execute(
                "SELECT id, display_name, specialty FROM staff WHERE username=? AND role='clinician' AND active=1", (username,)
            ).fetchone()
            if not patient or not clinician:
                raise ServiceError("Choose an existing patient and active clinician.")
            if not patient["email"]:
                raise ServiceError("Add the patient's email address before booking.")
            requested_specialty = patient["care_specialty"]
            if actor["role"] == "receptionist" and "care_specialty" in values:
                requested_specialty = self._text(values, "care_specialty")
            if requested_specialty not in SPECIALTIES:
                raise ServiceError("Choose a valid area of care.")
            if clinician["specialty"] != requested_specialty:
                raise ServiceError("Choose a clinician in the patient's selected area of care.", 403)
            if actor["role"] == "receptionist" and requested_specialty != patient["care_specialty"]:
                db.execute("UPDATE patients SET care_specialty=? WHERE id=?", (requested_specialty, patient_id))
            slots = self._slots_for_clinician(db, clinician["id"], requested_start.date())
            if starts_at not in {slot["starts_at"] for slot in slots}:
                raise ServiceError("That time is no longer available. Choose an available slot.", 409)
            self._add_patient_care_area(db, patient_id, requested_specialty)
            cursor = db.execute(
                """INSERT INTO appointments(patient_id, clinician_id, starts_at, reason, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (patient_id, clinician["id"], starts_at, reason, _utc_now()),
            )
            appointment_id = cursor.lastrowid
            confirmation_id = self._upsert_confirmation(
                db, appointment_id, "Appointment confirmation — Clinic Desk Demo"
            )
            if actor["role"] != "patient":
                self._audit(db, actor, "appointment.created", "appointment", appointment_id)
            row = db.execute("SELECT * FROM appointments WHERE id=?", (appointment_id,)).fetchone()
        return {**dict(row), "confirmation_id": confirmation_id, "confirmation_status": "pending"}

    def get_confirmation(self, confirmation_id: int) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute(
                "SELECT id, appointment_id, recipient, subject, body, status FROM confirmation_emails WHERE id=?",
                (confirmation_id,),
            ).fetchone()
        if not row:
            raise ServiceError("Confirmation message not found.", 404)
        return dict(row)

    def set_confirmation_status(
        self, actor: dict[str, Any] | None, confirmation_id: int, status: str,
    ) -> None:
        actor = self._actor(actor, "receptionist", "patient")
        if status not in {"sent", "failed", "not_configured"}:
            raise ServiceError("Invalid confirmation status.")
        with self._connect() as db:
            row = db.execute(
                """SELECT c.appointment_id, a.patient_id FROM confirmation_emails c
                   JOIN appointments a ON a.id=c.appointment_id WHERE c.id=?""", (confirmation_id,)
            ).fetchone()
            if not row:
                raise ServiceError("Confirmation message not found.", 404)
            if actor["role"] == "patient" and row["patient_id"] != actor["patient_id"]:
                raise ServiceError("Your role cannot update this confirmation.", 403)
            sent_at = _utc_now() if status == "sent" else None
            db.execute(
                "UPDATE confirmation_emails SET status=?, sent_at=? WHERE id=?",
                (status, sent_at, confirmation_id),
            )
            if actor["role"] != "patient":
                self._audit(db, actor, f"appointment.confirmation_email.{status}", "appointment", row["appointment_id"])

    def reschedule_appointment(self, actor: dict[str, Any] | None, appointment_id: int, starts_at: str) -> dict[str, Any]:
        actor = self._actor(actor, "receptionist")
        starts_at = starts_at.strip() if isinstance(starts_at, str) else ""
        if not starts_at:
            raise ServiceError("Appointment date is required.")
        try:
            datetime.fromisoformat(starts_at)
        except ValueError:
            raise ServiceError("Enter a valid appointment date and time.")
        requested_start = datetime.fromisoformat(starts_at)
        if requested_start.tzinfo is not None:
            raise ServiceError("Appointment time must use the clinic's local time.")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT status, clinician_id, starts_at FROM appointments WHERE id=?", (appointment_id,)
            ).fetchone()
            if not row:
                raise ServiceError("Appointment not found.", 404)
            if row["status"] != "scheduled":
                raise ServiceError("Only scheduled appointments can be rescheduled.")
            if starts_at == row["starts_at"]:
                raise ServiceError("Choose a different appointment time to reschedule.")
            slots = self._slots_for_clinician(
                db, row["clinician_id"], requested_start.date(), exclude_appointment_id=appointment_id
            )
            if starts_at not in {slot["starts_at"] for slot in slots}:
                raise ServiceError("That time is no longer available. Choose an available slot.", 409)
            db.execute("UPDATE appointments SET starts_at=? WHERE id=?", (starts_at, appointment_id))
            self._upsert_confirmation(db, appointment_id, "Appointment rescheduled — Clinic Desk Demo")
            self._audit(db, actor, "appointment.rescheduled", "appointment", appointment_id)
            updated = db.execute("SELECT * FROM appointments WHERE id=?", (appointment_id,)).fetchone()
            confirmation_id = db.execute(
                "SELECT id FROM confirmation_emails WHERE appointment_id=?", (appointment_id,)
            ).fetchone()["id"]
        return {**dict(updated), "confirmation_id": confirmation_id, "confirmation_status": "pending"}

    def cancel_appointment(self, actor: dict[str, Any] | None, appointment_id: int) -> dict[str, Any]:
        actor = self._actor(actor, "receptionist")
        with self._connect() as db:
            row = db.execute("SELECT status FROM appointments WHERE id=?", (appointment_id,)).fetchone()
            if not row:
                raise ServiceError("Appointment not found.", 404)
            if row["status"] != "scheduled":
                raise ServiceError("Only scheduled appointments can be cancelled.")
            db.execute("UPDATE appointments SET status='cancelled' WHERE id=?", (appointment_id,))
            self._audit(db, actor, "appointment.cancelled", "appointment", appointment_id)
            updated = db.execute("SELECT * FROM appointments WHERE id=?", (appointment_id,)).fetchone()
        return dict(updated)

    def check_in(self, actor: dict[str, Any] | None, appointment_id: int) -> dict[str, Any]:
        actor = self._actor(actor, "receptionist")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM appointments WHERE id=?", (appointment_id,)).fetchone()
            if not row:
                raise ServiceError("Appointment not found.", 404)
            if row["status"] != "scheduled":
                raise ServiceError("Only scheduled appointments can be checked in.")
            self._validate_rooming_window(row["starts_at"])
            db.execute("UPDATE appointments SET status='checked_in' WHERE id=?", (appointment_id,))
            self._audit(db, actor, "appointment.checked_in", "appointment", appointment_id)
            updated = db.execute("SELECT * FROM appointments WHERE id=?", (appointment_id,)).fetchone()
        return dict(updated)

    def add_visit_note(self, actor: dict[str, Any] | None, patient_id: int, appointment_id: int | None, text: str) -> dict[str, Any]:
        actor = self._actor(actor, "clinician")
        note = text.strip() if isinstance(text, str) else ""
        if not note:
            raise ServiceError("Visit note cannot be empty.")
        if appointment_id is None:
            raise ServiceError("Select an appointment for this note.")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            appointment = db.execute(
                "SELECT * FROM appointments WHERE id=? AND patient_id=? AND clinician_id=?",
                (appointment_id, patient_id, actor["id"]),
            ).fetchone()
            if not appointment:
                raise ServiceError("Visit notes can only be added to your assigned appointment.", 403)
            if appointment["status"] != "checked_in":
                raise ServiceError("Visit notes can only be added during an active checked-in visit.")
            if not db.execute("SELECT 1 FROM rooming_records WHERE appointment_id=?",
                              (appointment_id,)).fetchone():
                raise ServiceError("Complete Triage before adding a visit note.")
            if not db.execute("SELECT 1 FROM clinician_visits WHERE appointment_id=?",
                              (appointment_id,)).fetchone():
                raise ServiceError("Save the clinician visit before adding an additional note.")
            if db.execute("SELECT 1 FROM visit_checkouts WHERE appointment_id=?",
                          (appointment_id,)).fetchone():
                raise ServiceError("A checked-out visit cannot be changed.")
            cursor = db.execute(
                """INSERT INTO visit_notes(patient_id, appointment_id, clinician_id, note_text, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (patient_id, appointment_id, actor["id"], note, _utc_now()),
            )
            note_id = cursor.lastrowid
            self._audit(db, actor, "visit_note.created", "visit_note", note_id)
            row = db.execute(
                """SELECT n.*, s.display_name AS author FROM visit_notes n JOIN staff s ON s.id=n.clinician_id
                   WHERE n.id=?""", (note_id,)
            ).fetchone()
        return {"id": row["id"], "patient_id": row["patient_id"], "appointment_id": row["appointment_id"],
                "author": row["author"], "text": row["note_text"], "created_at": row["created_at"]}

    def list_notes(self, actor: dict[str, Any] | None, patient_id: int) -> list[dict[str, Any]]:
        actor = self._actor(actor, "clinician")
        with self._connect() as db:
            assigned = db.execute(
                "SELECT 1 FROM appointments WHERE patient_id=? AND clinician_id=? LIMIT 1",
                (patient_id, actor["id"]),
            ).fetchone()
            if not assigned:
                raise ServiceError("Patient is not assigned to you.", 403)
            legacy_rows = db.execute(
                """SELECT n.id, n.patient_id, n.appointment_id, n.note_text AS text, n.created_at,
                          s.display_name AS author, 'note' AS record_type
                   FROM visit_notes n JOIN staff s ON s.id=n.clinician_id WHERE n.patient_id=?""",
                (patient_id,),
            ).fetchall()
            encounter_rows = db.execute(
                """SELECT v.appointment_id AS id, v.patient_id, v.appointment_id,
                          CASE WHEN v.diagnosis<>'' OR v.medication<>'' THEN
                               'Diagnosis: ' || v.diagnosis || char(10) || 'Medication: ' ||
                               CASE WHEN v.medication='' THEN 'None recorded' ELSE v.medication END
                               ELSE 'Assessment: ' || v.assessment || char(10) || char(10) ||
                                    'Encounter note: ' || v.note_text END AS text,
                          v.updated_at AS created_at, s.display_name AS author, 'encounter' AS record_type
                   FROM clinician_visits v JOIN staff s ON s.id=v.clinician_id WHERE v.patient_id=?""",
                (patient_id,),
            ).fetchall()
            self._audit(db, actor, "patient.notes_viewed", "patient", patient_id)
        rows = sorted([dict(row) for row in (*legacy_rows, *encounter_rows)],
                      key=lambda row: row["created_at"], reverse=True)
        return rows

    def list_audit(self, actor: dict[str, Any] | None) -> list[dict[str, Any]]:
        actor = self._actor(actor, "admin")
        with self._connect() as db:
            rows = db.execute(
                """SELECT e.id, s.display_name AS actor, e.action, e.entity_type, e.entity_id, e.created_at
                   FROM audit_events e JOIN staff s ON s.id=e.actor_id ORDER BY e.id DESC LIMIT 200"""
            ).fetchall()
            self._audit(db, actor, "audit.viewed", "audit_event")
        return [dict(row) for row in rows]
