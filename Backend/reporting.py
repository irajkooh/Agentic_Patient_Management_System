"""Role-checked agent report generation and persistence."""
from __future__ import annotations

import json
import secrets
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from .service import ServiceError, _utc_now

_REPORT_ROLES = {
    "receptionist_activity": "receptionist",
    "triage": "medical_assistant",
    "clinician_visit": "clinician",
}
_REPORT_FIELDS = {
    "receptionist_activity": {"period_summary": str, "activity_totals": dict,
                               "notable_events": list, "follow_up_actions": list, "data_gaps": list},
    "triage": {"visit_summary": str, "visit_reason": str, "vitals": dict,
               "confirmation": dict, "handoff_notes": list, "data_gaps": list},
    "clinician_visit": {"visit_summary": str, "diagnosis": dict, "medications": list,
                        "pharmacy_orders": list, "follow_up_items": list, "data_gaps": list},
}
_RECEPTIONIST_OPERATIONAL_ACTIONS = {
    "appointment.created",
    "appointment.rescheduled",
    "appointment.cancelled",
    "appointment.checked_in",
    "visit.checkout_completed",
    "patient.created",
    "patient.updated",
    "patient.specialty_added",
    "visit_note.created",
}


class ReportOperations:
    def _report_role(self, actor: dict[str, Any] | None, report_type: str) -> dict[str, Any]:
        if report_type not in _REPORT_ROLES:
            raise ServiceError("Choose a supported report type.")
        return self._actor(actor, _REPORT_ROLES[report_type])

    def list_report_appointments(self, actor: dict[str, Any] | None,
                                 report_type: str) -> list[dict[str, Any]]:
        actor = self._report_role(actor, report_type)
        if report_type == "receptionist_activity":
            raise ServiceError("Activity reports use a date range.")
        with self._connect() as db:
            if report_type == "triage":
                rows = db.execute(
                    """SELECT a.id, a.starts_at, p.first_name, p.last_name, 1 AS has_rooming
                       FROM appointments a JOIN rooming_records r ON r.appointment_id=a.id
                       JOIN patients p ON p.id=a.patient_id ORDER BY a.starts_at DESC"""
                ).fetchall()
            else:
                rows = db.execute(
                    """SELECT a.id, a.starts_at, p.first_name, p.last_name, 1 AS has_clinician_visit
                       FROM appointments a JOIN clinician_visits v ON v.appointment_id=a.id
                       JOIN patients p ON p.id=a.patient_id
                       WHERE v.clinician_id=? ORDER BY a.starts_at DESC""",
                    (actor["id"],),
                ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _local_date_range(values: dict[str, Any]) -> tuple[str, str, str, str]:
        try:
            start_day = date.fromisoformat(str(values.get("period_start", "")))
            end_day = date.fromisoformat(str(values.get("period_end", "")))
        except ValueError:
            raise ServiceError("Choose a valid report start and end date.")
        if end_day < start_day:
            raise ServiceError("The report end date must be on or after the start date.")
        if (end_day - start_day).days > 365:
            raise ServiceError("Choose a report range of one year or less.")
        start_local = datetime.combine(start_day, time.min).astimezone()
        end_local = datetime.combine(end_day + timedelta(days=1), time.min).astimezone()
        return (start_day.isoformat(), end_day.isoformat(),
                start_local.astimezone(timezone.utc).isoformat(timespec="seconds"),
                end_local.astimezone(timezone.utc).isoformat(timespec="seconds"))

    def _report_context(self, actor: dict[str, Any], report_type: str,
                        values: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        if report_type == "receptionist_activity":
            start, end, start_utc, end_utc = self._local_date_range(values)
            actions = tuple(sorted(_RECEPTIONIST_OPERATIONAL_ACTIONS))
            action_slots = ",".join("?" for _ in actions)
            with self._connect() as db:
                query = (
                    "SELECT action, entity_type, created_at FROM audit_events "
                    "WHERE actor_id=? AND created_at>=? AND created_at<? "
                    f"AND action IN ({action_slots}) ORDER BY created_at"
                )
                rows = db.execute(
                    query,
                    (actor["id"], start_utc, end_utc, *actions),
                ).fetchall()
            events = [dict(row) for row in rows]
            totals = {"bookings": 0, "reschedules": 0, "cancellations": 0, "checkouts": 0, "other": 0}
            for event in events:
                action = event["action"]
                bucket = ("bookings" if action == "appointment.created" else
                          "reschedules" if action == "appointment.rescheduled" else
                          "cancellations" if action == "appointment.cancelled" else
                          "checkouts" if action == "visit.checkout_completed" else "other")
                totals[bucket] += 1
            scope = {"period_start": start, "period_end": end, "appointment_id": None,
                     "scope_key": f"activity:{start}:{end}"}
            return {"period_start": start, "period_end": end, "activity_totals": totals,
                    "events": events}, scope

        try:
            appointment_id = int(values.get("appointment_id"))
        except (TypeError, ValueError):
            raise ServiceError("Choose a valid appointment.")
        with self._connect() as db:
            appointment = db.execute(
                """SELECT a.id, a.clinician_id, a.starts_at, a.reason
                   FROM appointments a WHERE a.id=?""", (appointment_id,)
            ).fetchone()
            if not appointment:
                raise ServiceError("Appointment not found.", 404)
            if report_type == "triage":
                rooming = db.execute(
                    """SELECT visit_reason, patient_confirmed, appointment_confirmed,
                              systolic_bp, diastolic_bp, pulse, temperature_c,
                              respiratory_rate, oxygen_saturation, weight_kg, height_cm, recorded_at
                       FROM rooming_records WHERE appointment_id=?""", (appointment_id,)
                ).fetchone()
                if not rooming:
                    raise ServiceError("Save Triage before generating its report.")
                context = {"appointment_id": appointment_id, "appointment_date": appointment["starts_at"],
                           "visit_reason": rooming["visit_reason"],
                           "patient_confirmed": bool(rooming["patient_confirmed"]),
                           "appointment_confirmed": bool(rooming["appointment_confirmed"]),
                           "vitals": {key: rooming[key] for key in (
                               "systolic_bp", "diastolic_bp", "pulse", "temperature_c",
                               "respiratory_rate", "oxygen_saturation", "weight_kg", "height_cm")},
                           "recorded_at": rooming["recorded_at"]}
            elif report_type == "clinician_visit":
                if appointment["clinician_id"] != actor["id"]:
                    raise ServiceError("This visit is not assigned to you.", 403)
                visit = db.execute(
                    """SELECT diagnosis_form, medications_form, diagnosis, updated_at
                       FROM clinician_visits WHERE appointment_id=? AND clinician_id=?""",
                    (appointment_id, actor["id"]),
                ).fetchone()
                if not visit:
                    raise ServiceError("Save the clinician visit before generating its report.")
                try:
                    diagnosis = json.loads(visit["diagnosis_form"] or "null")
                    medications = json.loads(visit["medications_form"] or "[]")
                except json.JSONDecodeError:
                    diagnosis, medications = {"name": visit["diagnosis"] or None}, []
                if not isinstance(diagnosis, dict):
                    diagnosis = {"name": visit["diagnosis"] or None}
                if not isinstance(medications, list):
                    medications = []
                orders = db.execute(
                    """SELECT medication, pharmacy_name, city, state, postal_code, status, created_at
                       FROM medication_orders WHERE appointment_id=? AND clinician_id=? ORDER BY id""",
                    (appointment_id, actor["id"]),
                ).fetchall()
                plans = db.execute(
                    "SELECT kind, summary, due_date FROM visit_plan_items WHERE appointment_id=? AND clinician_id=? ORDER BY id",
                    (appointment_id, actor["id"]),
                ).fetchall()
                context = {"appointment_id": appointment_id, "appointment_date": appointment["starts_at"],
                           "diagnosis": diagnosis, "medications": medications,
                           "pharmacy_orders": [dict(row) for row in orders],
                           "follow_up_items": [dict(row) for row in plans],
                           "visit_updated_at": visit["updated_at"]}
            else:
                raise ServiceError("Choose a supported report type.")
        scope = {"period_start": None, "period_end": None, "appointment_id": appointment_id,
                 "scope_key": f"appointment:{appointment_id}"}
        return context, scope

    def generate_agent_report(self, actor: dict[str, Any] | None, report_type: str,
                              values: dict[str, Any], client: Any) -> dict[str, Any]:
        actor = self._report_role(actor, report_type)
        context, scope = self._report_context(actor, report_type, values)
        try:
            if report_type == "receptionist_activity":
                from Agents.availability_agent import run
            elif report_type == "triage":
                from Agents.triage_agent import run
            else:
                from Agents.clinician_visit_agent import run
        except ImportError as error:
            raise ServiceError(
                "Report agents need LangGraph. Restart the app from this project with "
                ".venv/bin/python -m Backend.server.",
                503,
            ) from error
        report = run(context, client)
        schema = _REPORT_FIELDS[report_type]
        for key, expected in schema.items():
            if not isinstance(report.get(key), expected):
                report[key] = {} if expected is dict else [] if expected is list else ""
        report = {key: report[key] for key in schema}
        if report_type == "receptionist_activity":
            report["activity_totals"] = context["activity_totals"]
            totals = context["activity_totals"]
            action_count = sum(totals.values())
            start_label = date.fromisoformat(scope["period_start"]).strftime("%B %d, %Y").replace(" 0", " ")
            end_label = date.fromisoformat(scope["period_end"]).strftime("%B %d, %Y").replace(" 0", " ")
            report["period_summary"] = (
                f"No receptionist operational actions were recorded from {start_label} "
                f"through {end_label}."
                if not action_count else
                f"Recorded {action_count} receptionist operational actions from {start_label} "
                f"through {end_label}: {totals['bookings']} booking{'s' if totals['bookings'] != 1 else ''}, "
                f"{totals['reschedules']} reschedule{'s' if totals['reschedules'] != 1 else ''}, "
                f"{totals['cancellations']} cancellation{'s' if totals['cancellations'] != 1 else ''}, "
                f"{totals['checkouts']} checkout{'s' if totals['checkouts'] != 1 else ''}, and "
                f"{totals['other']} other action{'s' if totals['other'] != 1 else ''}."
            )
            # Audit events are completed actions; they do not establish an
            # unresolved follow-up. Keep this field empty until one is recorded.
            report["follow_up_actions"] = []
            if not context["events"]:
                report["notable_events"] = []
                report["data_gaps"] = []
        elif report_type == "triage":
            report["visit_reason"] = context["visit_reason"]
            report["vitals"] = context["vitals"]
            report["confirmation"] = {"patient_confirmed": context["patient_confirmed"],
                                       "appointment_confirmed": context["appointment_confirmed"]}
        else:
            report["diagnosis"] = context["diagnosis"]
            report["medications"] = context["medications"]
            report["pharmacy_orders"] = context["pharmacy_orders"]
            report["follow_up_items"] = context["follow_up_items"]
        with self._connect() as db:
            self._audit(db, actor, "agent_report.generated", "agent_report", None)
        return {"report_type": report_type, **scope,
                "metadata": {"created_by": actor["display_name"], "generated_at": _utc_now()},
                "report": report}

    def save_agent_report(self, actor: dict[str, Any] | None, values: dict[str, Any]) -> dict[str, Any]:
        report_type = values.get("report_type")
        actor = self._report_role(actor, report_type)
        report = values.get("report")
        schema = _REPORT_FIELDS[report_type]
        if not isinstance(report, dict) or set(report) != set(schema):
            raise ServiceError("The report fields are incomplete or invalid.")
        for key, expected in schema.items():
            if not isinstance(report[key], expected):
                raise ServiceError(f"The report field {key} has the wrong data type.")
        if report_type == "receptionist_activity":
            totals = report["activity_totals"]
            expected_totals = {"bookings", "reschedules", "cancellations", "checkouts", "other"}
            if set(totals) != expected_totals or any(type(value) is not int or value < 0 for value in totals.values()):
                raise ServiceError("Activity totals must contain non-negative whole numbers for each category.")
        encoded = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
        if len(encoded) > 20000:
            raise ServiceError("Keep the report under 20,000 characters.")
        _, scope = self._report_context(actor, report_type, values)
        now = _utc_now()
        try:
            report_id = int(values["report_id"]) if values.get("report_id") is not None else None
        except (TypeError, ValueError):
            raise ServiceError("Choose a valid saved report to update.")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if report_id is not None:
                existing = db.execute(
                    """SELECT id FROM agent_reports
                       WHERE id=? AND created_by=? AND report_type=?""",
                    (report_id, actor["id"], report_type),
                ).fetchone()
                if not existing:
                    raise ServiceError("Saved report not found.", 404)
                db.execute(
                    """UPDATE agent_reports SET appointment_id=?, period_start=?, period_end=?,
                           report_json=?, updated_at=? WHERE id=? AND created_by=?""",
                    (scope["appointment_id"], scope["period_start"], scope["period_end"],
                     encoded, now, report_id, actor["id"]),
                )
            else:
                # Every new draft is a separate report, even when its date range
                # or visit matches another report by this creator.
                unique_scope = f"{scope['scope_key']}:{secrets.token_hex(12)}"
                cursor = db.execute(
                    """INSERT INTO agent_reports(report_type, created_by, appointment_id,
                           period_start, period_end, scope_key, report_json, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (report_type, actor["id"], scope["appointment_id"], scope["period_start"],
                     scope["period_end"], unique_scope, encoded, now, now),
                )
                report_id = cursor.lastrowid
            saved = db.execute(
                """SELECT id, report_type, appointment_id, period_start, period_end,
                          report_json, created_at, updated_at FROM agent_reports
                   WHERE id=? AND created_by=?""",
                (report_id, actor["id"]),
            ).fetchone()
            self._audit(db, actor, "agent_report.saved", "agent_report", saved["id"])
        result = dict(saved)
        result["report"] = json.loads(result.pop("report_json"))
        result["created_by"] = actor["display_name"]
        return result

    def list_agent_reports(self, actor: dict[str, Any] | None,
                           report_type: str | None = None) -> list[dict[str, Any]]:
        actor = self._actor(actor, "receptionist", "medical_assistant", "clinician")
        allowed = [kind for kind, role in _REPORT_ROLES.items() if role == actor["role"]]
        if report_type is not None:
            if report_type not in allowed:
                raise ServiceError("Your role cannot access this report type.", 403)
            allowed = [report_type]
        placeholders = ",".join("?" for _ in allowed)
        with self._connect() as db:
            rows = db.execute(
                f"""SELECT r.id, r.report_type, r.appointment_id, r.period_start, r.period_end,
                           r.report_json, r.created_at, r.updated_at, s.display_name AS created_by
                    FROM agent_reports r JOIN staff s ON s.id=r.created_by
                    WHERE r.created_by=? AND r.report_type IN ({placeholders}) ORDER BY r.updated_at DESC LIMIT 100""",
                (actor["id"], *allowed),
            ).fetchall()
        results = []
        for row in rows:
            item = dict(row)
            item["report"] = json.loads(item.pop("report_json"))
            results.append(item)
        return results

    def delete_agent_report(self, actor: dict[str, Any] | None, report_id: int) -> dict[str, Any]:
        actor = self._actor(actor, "receptionist", "medical_assistant", "clinician")
        with self._connect() as db:
            row = db.execute(
                "SELECT id, report_type FROM agent_reports WHERE id=? AND created_by=?",
                (report_id, actor["id"]),
            ).fetchone()
            if not row or _REPORT_ROLES.get(row["report_type"]) != actor["role"]:
                raise ServiceError("Saved report not found.", 404)
            db.execute("DELETE FROM agent_reports WHERE id=? AND created_by=?", (report_id, actor["id"]))
            self._audit(db, actor, "agent_report.deleted", "agent_report", report_id)
        return {"deleted": True, "id": report_id}

    def agent_workflow_mermaid(self) -> str:
        from Agents.workflow_graph import build_workflow_graph
        diagram = build_workflow_graph().get_graph().draw_mermaid()
        return diagram + (
            "\nclass availability,triage,clinician_visit,plan_followup,checkout process;"
            "\nclassDef process fill:#eaf4f2,stroke:#16837b,color:#173b38,line-height:1.2"
        )
