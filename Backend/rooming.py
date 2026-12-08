"""Rooming workflow operations for the synthetic clinic demo."""
from __future__ import annotations
import math
from datetime import datetime, timedelta
from typing import Any
from .service import ServiceError, _utc_now

_VITAL_FIELDS = ("systolic_bp", "diastolic_bp", "pulse", "temperature_c",
                 "respiratory_rate", "oxygen_saturation", "weight_kg")
ROOMING_OPENS_MINUTES_BEFORE = 120
ROOMING_CLOSES_MINUTES_AFTER = 120

class RoomingOperations:
    def _validate_rooming_window(self, starts_at: str) -> None:
        appointment_start = datetime.fromisoformat(starts_at)
        if appointment_start.tzinfo is not None:
            appointment_start = appointment_start.astimezone().replace(tzinfo=None)
        now = datetime.now()
        opens_at = appointment_start - timedelta(minutes=ROOMING_OPENS_MINUTES_BEFORE)
        closes_at = appointment_start + timedelta(minutes=ROOMING_CLOSES_MINUTES_AFTER)
        if now < opens_at:
            raise ServiceError("Rooming opens 2 hours before the scheduled appointment.")
        if now > closes_at:
            raise ServiceError("Rooming closes 2 hours after the scheduled appointment.")

    def record_rooming(self, actor: dict[str, Any] | None, appointment_id: int,
                       patient_id: int, values: dict[str, Any]) -> dict[str, Any]:
        actor = self._actor(actor, "receptionist")
        try:
            patient_id = int(patient_id)
        except (TypeError, ValueError):
            raise ServiceError("Confirm the patient attached to this appointment.")
        if values.get("patient_confirmed") is not True or values.get("appointment_confirmed") is not True:
            raise ServiceError("Confirm both the patient and appointment before rooming.")
        visit_reason = self._text(values, "visit_reason")
        if not visit_reason or len(visit_reason) > 1000:
            raise ServiceError("Enter the visit reason (up to 1000 characters).")
        vitals: dict[str, float | None] = {}
        for field in _VITAL_FIELDS:
            raw = values.get(field)
            if raw is None or (isinstance(raw, str) and not raw.strip()):
                vitals[field] = None
                continue
            if isinstance(raw, bool):
                raise ServiceError(f"Enter a valid value for {field.replace('_', ' ')}.")
            try:
                value = float(raw)
            except (TypeError, ValueError):
                raise ServiceError(f"Enter a valid value for {field.replace('_', ' ')}.")
            if not math.isfinite(value) or value < 0:
                raise ServiceError(f"Enter a non-negative finite value for {field.replace('_', ' ')}.")
            vitals[field] = value
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            appointment = db.execute(
                "SELECT id, patient_id, status, starts_at FROM appointments WHERE id=?", (appointment_id,)
            ).fetchone()
            if not appointment:
                raise ServiceError("Appointment not found.", 404)
            if appointment["patient_id"] != patient_id:
                raise ServiceError("The confirmed patient does not match this appointment.", 409)
            if appointment["status"] not in {"scheduled", "checked_in"}:
                raise ServiceError("Only an active appointment can be roomed.")
            if db.execute("SELECT 1 FROM visit_checkouts WHERE appointment_id=?", (appointment_id,)).fetchone():
                raise ServiceError("This visit has already been checked out.")
            if db.execute("SELECT 1 FROM clinician_visits WHERE appointment_id=?", (appointment_id,)).fetchone():
                raise ServiceError("Rooming cannot be changed after clinician documentation.")
            self._validate_rooming_window(appointment["starts_at"])
            db.execute(
                """INSERT INTO rooming_records(
                       appointment_id, patient_id, patient_confirmed, appointment_confirmed, visit_reason,
                       systolic_bp, diastolic_bp, pulse, temperature_c, respiratory_rate,
                       oxygen_saturation, weight_kg, recorded_by, recorded_at
                   ) VALUES (?, ?, 1, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(appointment_id) DO UPDATE SET
                       patient_id=excluded.patient_id, patient_confirmed=1, appointment_confirmed=1,
                       visit_reason=excluded.visit_reason, systolic_bp=excluded.systolic_bp,
                       diastolic_bp=excluded.diastolic_bp, pulse=excluded.pulse,
                       temperature_c=excluded.temperature_c, respiratory_rate=excluded.respiratory_rate,
                       oxygen_saturation=excluded.oxygen_saturation, weight_kg=excluded.weight_kg,
                       recorded_by=excluded.recorded_by, recorded_at=excluded.recorded_at""",
                (appointment_id, patient_id, visit_reason, *(vitals[field] for field in _VITAL_FIELDS),
                 actor["id"], _utc_now()),
            )
            if appointment["status"] == "scheduled":
                db.execute("UPDATE appointments SET status='checked_in' WHERE id=?", (appointment_id,))
            self._audit(db, actor, "rooming.saved", "appointment", appointment_id)
            row = db.execute("SELECT * FROM rooming_records WHERE appointment_id=?", (appointment_id,)).fetchone()
        return dict(row)
