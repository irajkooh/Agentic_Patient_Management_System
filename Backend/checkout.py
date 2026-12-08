"""Receptionist checkout operations."""
from __future__ import annotations
from typing import Any
from .service import ServiceError, _utc_now

class CheckoutOperations:
    def complete_checkout(self, actor: dict[str, Any] | None, appointment_id: int,
                          instructions: str) -> dict[str, Any]:
        actor = self._actor(actor, "receptionist")
        instructions = instructions.strip() if isinstance(instructions, str) else ""
        if len(instructions) > 10000:
            raise ServiceError("Checkout instructions must be shorter than 10,000 characters.")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            appointment = db.execute(
                "SELECT id, patient_id, status FROM appointments WHERE id=?", (appointment_id,)
            ).fetchone()
            if not appointment:
                raise ServiceError("Appointment not found.", 404)
            if appointment["status"] != "checked_in":
                raise ServiceError("Only checked-in visits can be checked out.")
            if not db.execute("SELECT 1 FROM rooming_records WHERE appointment_id=?",
                              (appointment_id,)).fetchone():
                raise ServiceError("Complete rooming before checkout.")
            if not db.execute("SELECT 1 FROM clinician_visits WHERE appointment_id=?",
                              (appointment_id,)).fetchone():
                raise ServiceError("Complete the clinician visit before checkout.")
            if db.execute("SELECT 1 FROM visit_checkouts WHERE appointment_id=?",
                          (appointment_id,)).fetchone():
                raise ServiceError("This visit has already been checked out.")
            db.execute(
                """INSERT INTO visit_checkouts(appointment_id, patient_id, completed_by, instructions, completed_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (appointment_id, appointment["patient_id"], actor["id"], instructions, _utc_now()),
            )
            self._audit(db, actor, "visit.checkout_completed", "appointment", appointment_id)
            row = db.execute(
                """SELECT c.*, p.first_name, p.last_name, a.starts_at
                   FROM visit_checkouts c JOIN patients p ON p.id=c.patient_id
                   JOIN appointments a ON a.id=c.appointment_id WHERE c.appointment_id=?""",
                (appointment_id,),
            ).fetchone()
        return dict(row)
