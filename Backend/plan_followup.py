"""Follow-up and referral plan item operations."""
from __future__ import annotations
from datetime import date
from typing import Any
from .service import ServiceError, _utc_now

class PlanFollowupOperations:
    def add_plan_item(self, actor: dict[str, Any] | None, appointment_id: int, kind: str,
                      summary: str, due_date: str | None = None) -> dict[str, Any]:
        actor = self._actor(actor, "clinician")
        kind = kind.strip() if isinstance(kind, str) else ""
        summary = summary.strip() if isinstance(summary, str) else ""
        due_date = due_date.strip() if isinstance(due_date, str) else ""
        if kind not in {"follow_up", "referral"}:
            raise ServiceError("Choose follow-up or referral.")
        if not summary or len(summary) > 2000:
            raise ServiceError("Enter a summary of up to 2000 characters.")
        if due_date:
            try:
                date.fromisoformat(due_date)
            except ValueError:
                raise ServiceError("Enter a valid follow-up date.")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            appointment = db.execute(
                "SELECT id, patient_id, status FROM appointments WHERE id=? AND clinician_id=?",
                (appointment_id, actor["id"]),
            ).fetchone()
            if not appointment:
                raise ServiceError("Appointment is not assigned to you.", 403)
            if appointment["status"] != "checked_in":
                raise ServiceError("Plan items can only be added during an active checked-in visit.")
            if not db.execute("SELECT 1 FROM clinician_visits WHERE appointment_id=?",
                              (appointment_id,)).fetchone():
                raise ServiceError("Save the clinician visit before adding follow-up items.")
            if db.execute("SELECT 1 FROM visit_checkouts WHERE appointment_id=?",
                          (appointment_id,)).fetchone():
                raise ServiceError("A checked-out visit cannot be changed.")
            cursor = db.execute(
                """INSERT INTO visit_plan_items(
                       appointment_id, patient_id, clinician_id, kind, summary, due_date, created_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (appointment_id, appointment["patient_id"], actor["id"], kind, summary,
                 due_date or None, _utc_now()),
            )
            row = db.execute("SELECT * FROM visit_plan_items WHERE id=?", (cursor.lastrowid,)).fetchone()
            self._audit(db, actor, f"visit_plan.{kind}.created", "appointment", appointment_id)
        return dict(row)

    def list_plan_items(self, actor: dict[str, Any] | None, appointment_id: int) -> list[dict[str, Any]]:
        actor = self._actor(actor, "clinician", "receptionist")
        with self._connect() as db:
            appointment = db.execute(
                "SELECT id, clinician_id FROM appointments WHERE id=?", (appointment_id,)
            ).fetchone()
            if not appointment:
                raise ServiceError("Appointment not found.", 404)
            if actor["role"] == "clinician" and appointment["clinician_id"] != actor["id"]:
                raise ServiceError("Appointment is not assigned to you.", 403)
            rows = db.execute("SELECT * FROM visit_plan_items WHERE appointment_id=? ORDER BY id",
                              (appointment_id,)).fetchall()
            self._audit(db, actor, "visit_plan.viewed", "appointment", appointment_id)
        return [dict(row) for row in rows]
