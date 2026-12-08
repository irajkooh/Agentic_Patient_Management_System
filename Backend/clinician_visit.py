"""Clinician history review and encounter documentation operations."""
from __future__ import annotations
from typing import Any
from .service import ServiceError, _utc_now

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
                          'Assessment: ' || v.assessment || char(10) || char(10) || v.note_text AS text,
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
                          r.temperature_c, r.respiratory_rate, r.oxygen_saturation, r.weight_kg,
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
        }

    def save_clinician_visit(self, actor: dict[str, Any] | None, appointment_id: int,
                             history_reviewed: Any, assessment: str, note_text: str) -> dict[str, Any]:
        actor = self._actor(actor, "clinician")
        if history_reviewed is not True:
            raise ServiceError("Confirm that you reviewed the patient history.")
        assessment = assessment.strip() if isinstance(assessment, str) else ""
        note_text = note_text.strip() if isinstance(note_text, str) else ""
        if not assessment or not note_text:
            raise ServiceError("Assessment and encounter note are required.")
        if len(assessment) > 10000 or len(note_text) > 20000:
            raise ServiceError("Assessment and note must be shorter than 20,000 characters.")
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
                raise ServiceError("Complete rooming before clinician documentation.")
            if db.execute("SELECT 1 FROM visit_checkouts WHERE appointment_id=?",
                          (appointment_id,)).fetchone():
                raise ServiceError("A checked-out visit cannot be edited.")
            now = _utc_now()
            db.execute(
                """INSERT INTO clinician_visits(
                       appointment_id, patient_id, clinician_id, history_reviewed, assessment, note_text,
                       created_at, updated_at
                   ) VALUES (?, ?, ?, 1, ?, ?, ?, ?)
                   ON CONFLICT(appointment_id) DO UPDATE SET
                       patient_id=excluded.patient_id, clinician_id=excluded.clinician_id,
                       history_reviewed=1, assessment=excluded.assessment, note_text=excluded.note_text,
                       updated_at=excluded.updated_at""",
                (appointment_id, appointment["patient_id"], actor["id"], assessment, note_text, now, now),
            )
            row = db.execute("SELECT * FROM clinician_visits WHERE appointment_id=?",
                             (appointment_id,)).fetchone()
            self._audit(db, actor, "clinician_visit.saved", "appointment", appointment_id)
        return dict(row)
