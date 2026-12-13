"""Clinician visit documentation and pharmacy order operations."""
from __future__ import annotations
import json
import re
from datetime import date
from typing import Any
from .service import ServiceError, _utc_now

_US_STATES = {"AL","AK","AZ","AR","CA","CO","CT","DE","DC","FL","GA","HI","ID","IL","IN","IA","KS","KY","LA","ME","MD","MA","MI","MN","MS","MO","MT","NE","NV","NH","NJ","NM","NY","NC","ND","OH","OK","OR","PA","RI","SC","SD","TN","TX","UT","VT","VA","WA","WV","WI","WY"}

class ClinicianVisitOperations:
    def get_clinician_history(self, actor: dict[str, Any] | None, appointment_id: int) -> dict[str, Any]:
        actor = self._actor(actor, "clinician")
        with self._connect() as db:
            appointment = db.execute(
                """SELECT a.*, p.first_name, p.last_name, p.date_of_birth, s.display_name AS clinician_name
                   FROM appointments a JOIN patients p ON p.id=a.patient_id
                   JOIN staff s ON s.id=a.clinician_id WHERE a.id=? AND a.clinician_id=?""",
                (appointment_id, actor["id"]),
            ).fetchone()
            if not appointment:
                raise ServiceError("Appointment is not assigned to you.", 403)
            patient_id = appointment["patient_id"]
            prior_notes = db.execute(
                """SELECT n.id, n.appointment_id, n.note_text AS text, n.created_at,
                          s.display_name AS author, 'note' AS record_type
                   FROM visit_notes n JOIN staff s ON s.id=n.clinician_id
                   WHERE n.patient_id=? AND n.appointment_id<>?
                   UNION ALL
                   SELECT v.appointment_id AS id, v.appointment_id,
                          CASE WHEN v.diagnosis<>'' OR v.medication<>'' THEN
                               'Diagnosis: ' || v.diagnosis || char(10) || 'Medication: ' ||
                               CASE WHEN v.medication='' THEN 'None recorded' ELSE v.medication END
                               ELSE 'Assessment: ' || v.assessment || char(10) || char(10) ||
                                    'Encounter note: ' || v.note_text END AS text,
                          v.updated_at AS created_at, s.display_name AS author, 'encounter' AS record_type
                   FROM clinician_visits v JOIN staff s ON s.id=v.clinician_id
                   WHERE v.patient_id=? AND v.appointment_id<>?
                   ORDER BY created_at DESC""",
                (patient_id, appointment_id, patient_id, appointment_id),
            ).fetchall()
            prior_appointments = db.execute(
                """SELECT a.id, a.starts_at, a.reason, a.status, s.display_name AS clinician_name,
                          CASE WHEN c.appointment_id IS NOT NULL THEN 1 ELSE 0 END AS completed
                   FROM appointments a JOIN staff s ON s.id=a.clinician_id
                   LEFT JOIN visit_checkouts c ON c.appointment_id=a.id
                   WHERE a.patient_id=? AND a.id<>? AND a.starts_at<? ORDER BY a.starts_at DESC""",
                (patient_id, appointment_id, appointment["starts_at"]),
            ).fetchall()
            prior_rooming = db.execute(
                """SELECT r.appointment_id, r.visit_reason, r.systolic_bp, r.diastolic_bp, r.pulse,
                          r.temperature_c, r.respiratory_rate, r.oxygen_saturation, r.weight_kg, r.height_cm,
                          r.recorded_at, a.starts_at
                   FROM rooming_records r JOIN appointments a ON a.id=r.appointment_id
                   WHERE r.patient_id=? AND r.appointment_id<>? AND a.starts_at<?
                   ORDER BY a.starts_at DESC""",
                (patient_id, appointment_id, appointment["starts_at"]),
            ).fetchall()
            current_rooming = db.execute("SELECT * FROM rooming_records WHERE appointment_id=?",
                                         (appointment_id,)).fetchone()
            current_visit = db.execute("SELECT * FROM clinician_visits WHERE appointment_id=?",
                                       (appointment_id,)).fetchone()
            medication_orders = db.execute(
                """SELECT id, diagnosis, medication, pharmacy_name, address_line1, address_line2,
                          city, state, postal_code, status, created_at
                   FROM medication_orders WHERE appointment_id=? AND clinician_id=? ORDER BY id DESC""",
                (appointment_id, actor["id"]),
            ).fetchall()
            test_results = db.execute(
                """SELECT test_name, result, result_date, notes, created_at
                   FROM visit_test_results WHERE appointment_id=? AND clinician_id=?
                   ORDER BY result_date DESC, id DESC""",
                (appointment_id, actor["id"]),
            ).fetchall()
            self._audit(db, actor, "encounter.history_viewed", "appointment", appointment_id)
        return {
            "patient": {"id": patient_id, "first_name": appointment["first_name"],
                        "last_name": appointment["last_name"], "date_of_birth": appointment["date_of_birth"]},
            "appointment": dict(appointment),
            "prior_notes": [dict(row) for row in prior_notes],
            "prior_appointments": [dict(row) for row in prior_appointments],
            "prior_rooming": [dict(row) for row in prior_rooming],
            "current_rooming": dict(current_rooming) if current_rooming else None,
            "clinician_visit": dict(current_visit) if current_visit else None,
            "medication_orders": [dict(row) for row in medication_orders],
            "test_results": [dict(row) for row in test_results],
        }

    def save_clinician_visit(self, actor: dict[str, Any] | None, appointment_id: int,
                             history_reviewed: Any, diagnosis: Any, medications: Any,
                             test_results: Any = None) -> dict[str, Any]:
        actor = self._actor(actor, "clinician")
        if history_reviewed is not True:
            raise ServiceError("Confirm that you reviewed the patient history.")
        diagnosis_fields = {"name": 500, "icd10_code": 20, "notes": 2000}
        medication_fields = {"name": 300, "strength": 100, "dose": 100, "route": 100,
                             "frequency": 200, "duration": 100, "quantity": 50,
                             "refills": 20, "instructions": 1000}
        def clean_section(value: Any, fields: dict[str, int]) -> dict[str, str | None] | None:
            if value is None:
                return None
            if not isinstance(value, dict):
                raise ServiceError("Enter diagnosis and medication using the structured fields.")
            cleaned = {}
            for field, limit in fields.items():
                raw = value.get(field)
                if raw is not None and not isinstance(raw, (str, int, float)):
                    raise ServiceError("Structured diagnosis and medication fields must be text or numbers.")
                text = str(raw).strip() if raw is not None else ""
                if len(text) > limit:
                    raise ServiceError("A diagnosis or medication field is too long.")
                cleaned[field] = text or None
            return cleaned if any(cleaned.values()) else None

        diagnosis_record = clean_section(diagnosis, diagnosis_fields)
        if not diagnosis_record or not diagnosis_record["name"]:
            raise ServiceError("Enter a diagnosis name before saving the clinician visit.")
        if medications is None:
            medication_records = None
        else:
            if not isinstance(medications, list) or len(medications) > 20:
                raise ServiceError("Add up to 20 medication entries.")
            medication_records = []
            for entry in medications:
                cleaned = clean_section(entry, medication_fields)
                if cleaned:
                    required_medication_fields = [field for field in medication_fields if field != "instructions"]
                    if not all(cleaned[field] for field in required_medication_fields):
                        raise ServiceError("Complete all medication fields except optional instructions before saving the clinician visit.")
                    medication_records.append(cleaned)
            medication_records = medication_records or None
        if test_results is None:
            test_records = []
        elif not isinstance(test_results, list) or len(test_results) > 20:
            raise ServiceError("Add up to 20 test result entries.")
        else:
            test_records = []
            for entry in test_results:
                if not isinstance(entry, dict):
                    raise ServiceError("Enter test results using the structured fields.")
                cleaned = {}
                for field, limit in (("test_name", 300), ("result", 5000),
                                     ("result_date", 10), ("notes", 2000)):
                    raw = entry.get(field)
                    if raw is not None and not isinstance(raw, (str, int, float)):
                        raise ServiceError("Test result fields must be text or numbers.")
                    value = str(raw).strip() if raw is not None else ""
                    if len(value) > limit:
                        raise ServiceError("A test result field is too long.")
                    cleaned[field] = value
                if not any(cleaned.values()):
                    continue
                if not cleaned["test_name"] or not cleaned["result"]:
                    raise ServiceError("Complete the test name and result, or leave the form blank.")
                if cleaned["result_date"]:
                    try:
                        date.fromisoformat(cleaned["result_date"])
                    except ValueError as error:
                        raise ServiceError("Choose a valid test result date.") from error
                test_records.append(cleaned)
        diagnosis_text = ""
        if diagnosis_record:
            diagnosis_text = diagnosis_record["name"] or ""
            if diagnosis_record["icd10_code"]:
                diagnosis_text += (" · " if diagnosis_text else "") + "ICD-10 " + diagnosis_record["icd10_code"]
            if diagnosis_record["notes"]:
                diagnosis_text += ("\n" if diagnosis_text else "") + diagnosis_record["notes"]
        def medication_summary(entry: dict[str, str | None]) -> str:
            summary = entry["name"] or "Medication details"
            metadata = []
            if entry["strength"]: metadata.append(entry["strength"])
            if entry["dose"]: metadata.append("Dose " + entry["dose"])
            if entry["route"]: metadata.append(entry["route"])
            if entry["frequency"]: metadata.append(entry["frequency"])
            if entry["duration"]: metadata.append("for " + entry["duration"])
            if entry["quantity"]: metadata.append("Qty " + entry["quantity"])
            if entry["refills"]: metadata.append("Refills " + entry["refills"])
            if entry["instructions"]: metadata.append(entry["instructions"])
            return summary + ((" · " + " · ".join(metadata)) if metadata else "")
        medication_text = "\n".join(medication_summary(entry) for entry in (medication_records or []))
        if len(diagnosis_text) > 10000 or len(medication_text) > 10000:
            raise ServiceError("Diagnosis and medication summaries must each be 10,000 characters or fewer.")
        diagnosis_json = json.dumps(diagnosis_record, ensure_ascii=False) if diagnosis_record else None
        medications_json = json.dumps(medication_records, ensure_ascii=False) if medication_records else None
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            appointment = db.execute(
                "SELECT id, patient_id, status FROM appointments WHERE id=? AND clinician_id=?",
                (appointment_id, actor["id"]),
            ).fetchone()
            if not appointment:
                raise ServiceError("Appointment is not assigned to you.", 403)
            if appointment["status"] != "checked_in":
                raise ServiceError("The appointment must be checked in before clinician documentation.")
            if not db.execute("SELECT 1 FROM rooming_records WHERE appointment_id=?",
                              (appointment_id,)).fetchone():
                raise ServiceError("Complete Triage before clinician documentation.")
            if db.execute("SELECT 1 FROM visit_checkouts WHERE appointment_id=?",
                          (appointment_id,)).fetchone():
                raise ServiceError("A checked-out visit cannot be edited.")
            now = _utc_now()
            db.execute(
                """INSERT INTO clinician_visits(
                       appointment_id, patient_id, clinician_id, history_reviewed,
                       assessment, note_text, diagnosis, medication, diagnosis_form, medications_form,
                       created_at, updated_at
                   ) VALUES (?, ?, ?, 1, '', '', ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(appointment_id) DO UPDATE SET
                       patient_id=excluded.patient_id, clinician_id=excluded.clinician_id,
                       history_reviewed=1, diagnosis=excluded.diagnosis,
                       medication=excluded.medication, diagnosis_form=excluded.diagnosis_form,
                       medications_form=excluded.medications_form, updated_at=excluded.updated_at""",
                (appointment_id, appointment["patient_id"], actor["id"], diagnosis_text, medication_text,
                 diagnosis_json, medications_json, now, now),
            )
            row = db.execute("SELECT * FROM clinician_visits WHERE appointment_id=?",
                             (appointment_id,)).fetchone()
            db.execute("DELETE FROM visit_test_results WHERE appointment_id=? AND clinician_id=?",
                       (appointment_id, actor["id"]))
            db.executemany(
                """INSERT INTO visit_test_results(
                       appointment_id, patient_id, clinician_id, test_name, result,
                       result_date, notes, created_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [(appointment_id, appointment["patient_id"], actor["id"], entry["test_name"],
                  entry["result"], entry["result_date"] or None, entry["notes"], now)
                 for entry in test_records],
            )
            self._audit(db, actor, "clinician_visit.saved", "appointment", appointment_id)
        return dict(row)

    def create_medication_order(self, actor: dict[str, Any] | None, appointment_id: int,
                                values: dict[str, Any]) -> dict[str, Any]:
        actor = self._actor(actor, "clinician")
        diagnosis = self._text(values, "diagnosis")[:10000]
        medication_value = values.get("medication")
        if isinstance(medication_value, dict):
            if not str(medication_value.get("name") or "").strip():
                raise ServiceError("Enter the medication name before saving the pharmacy order.")
            medication_parts = []
            for key in ("name", "strength", "dose", "route", "frequency", "duration", "quantity", "refills", "instructions"):
                value = medication_value.get(key)
                if value is not None and str(value).strip():
                    medication_parts.append(str(value).strip())
            medication = " · ".join(medication_parts)
        else:
            medication = self._text(values, "medication")
        pharmacy_name = self._text(values, "pharmacy_name")
        address_line1 = self._text(values, "address_line1")
        address_line2 = self._text(values, "address_line2")
        city = self._text(values, "city")
        state = self._text(values, "state").upper()
        postal_code = self._text(values, "postal_code")
        if not medication:
            raise ServiceError("Enter medication details before saving the pharmacy order.")
        if not all((pharmacy_name, address_line1, city, state, postal_code)):
            raise ServiceError("Complete the pharmacy name and required U.S. address fields.")
        if len(medication) > 10000 or any(len(value) > limit for value, limit in (
            (pharmacy_name, 200), (address_line1, 200), (address_line2, 200), (city, 100),
        )):
            raise ServiceError("One or more medication order fields are too long.")
        if state not in _US_STATES:
            raise ServiceError("Choose a valid U.S. state.")
        if not re.fullmatch(r"\d{5}(?:-\d{4})?", postal_code):
            raise ServiceError("Enter a 5-digit ZIP code or ZIP+4.")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            appointment = db.execute(
                "SELECT id, patient_id, status FROM appointments WHERE id=? AND clinician_id=?",
                (appointment_id, actor["id"]),
            ).fetchone()
            if not appointment:
                raise ServiceError("Appointment is not assigned to you.", 403)
            if appointment["status"] != "checked_in":
                raise ServiceError("The appointment must be checked in before saving a medication order.")
            if not db.execute("SELECT 1 FROM rooming_records WHERE appointment_id=?",
                              (appointment_id,)).fetchone():
                raise ServiceError("Complete Triage before saving a medication order.")
            if db.execute("SELECT 1 FROM visit_checkouts WHERE appointment_id=?",
                          (appointment_id,)).fetchone():
                raise ServiceError("A checked-out visit cannot receive a medication order.")
            saved_visit = db.execute(
                "SELECT medications_form FROM clinician_visits WHERE appointment_id=? AND clinician_id=?",
                (appointment_id, actor["id"]),
            ).fetchone()
            if not saved_visit:
                raise ServiceError("Save the clinician visit before sending a medication order.")
            if isinstance(medication_value, dict):
                try:
                    saved_medications = json.loads(saved_visit["medications_form"] or "[]")
                except (TypeError, json.JSONDecodeError):
                    saved_medications = []
                if not isinstance(saved_medications, list):
                    saved_medications = []
                requested = {
                    key: (str(medication_value.get(key)).strip() or None)
                    if medication_value.get(key) is not None else None
                    for key in ("name", "strength", "dose", "route", "frequency", "duration",
                                "quantity", "refills", "instructions")
                }
                if not any(isinstance(entry, dict) and all(entry.get(key) == value for key, value in requested.items())
                           for entry in saved_medications):
                    raise ServiceError("Save the clinician visit again before sending these medication details.")
            now = _utc_now()
            cursor = db.execute(
                """INSERT INTO medication_orders(
                       appointment_id, patient_id, clinician_id, diagnosis, medication,
                       pharmacy_name, address_line1, address_line2, city, state, postal_code, created_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (appointment_id, appointment["patient_id"], actor["id"], diagnosis, medication,
                 pharmacy_name, address_line1, address_line2, city, state, postal_code, now),
            )
            order_id = cursor.lastrowid
            self._audit(db, actor, "medication_order.saved", "appointment", appointment_id)
            row = db.execute("SELECT id, diagnosis, medication, pharmacy_name, address_line1, address_line2, "
                             "city, state, postal_code, status, created_at FROM medication_orders WHERE id=?",
                             (order_id,)).fetchone()
        return dict(row)
