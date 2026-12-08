"""Weekday appointment slot generation using the clinic's local wall clock."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta


@dataclass(frozen=True)
class ClinicSchedule:
    opens_at: time = time(9, 0)
    closes_at: time = time(17, 0)
    slot_minutes: int = 30
    weekdays: tuple[int, ...] = (0, 1, 2, 3, 4)

    @classmethod
    def from_environment(cls) -> "ClinicSchedule":
        return cls(
            opens_at=time.fromisoformat(os.environ.get("CLINIC_OPEN_TIME", "09:00")),
            closes_at=time.fromisoformat(os.environ.get("CLINIC_CLOSE_TIME", "17:00")),
            slot_minutes=int(os.environ.get("APPOINTMENT_MINUTES", "30")),
        )

    def __post_init__(self) -> None:
        if self.closes_at <= self.opens_at:
            raise ValueError("Clinic closing time must be after opening time.")
        if self.slot_minutes < 5 or self.slot_minutes > 240:
            raise ValueError("Appointment length must be between 5 and 240 minutes.")

    def available_slots(
        self,
        slot_date: date,
        busy_starts: list[str],
        now: datetime | None = None,
    ) -> list[dict[str, str]]:
        if slot_date.weekday() not in self.weekdays:
            return []
        now = now or datetime.now()
        if now.tzinfo is not None:
            now = now.astimezone().replace(tzinfo=None)
        interval = timedelta(minutes=self.slot_minutes)
        busy = []
        for value in busy_starts:
            try:
                busy_start = datetime.fromisoformat(value)
            except ValueError:
                continue
            if busy_start.tzinfo is not None:
                busy_start = busy_start.astimezone().replace(tzinfo=None)
            busy.append(busy_start)

        slots = []
        candidate = datetime.combine(slot_date, self.opens_at)
        closing = datetime.combine(slot_date, self.closes_at)
        while candidate + interval <= closing:
            candidate_end = candidate + interval
            overlaps = any(candidate < occupied + interval and candidate_end > occupied for occupied in busy)
            if candidate > now and not overlaps:
                slots.append({
                    "starts_at": candidate.isoformat(timespec="minutes"),
                    "label": candidate.strftime("%I:%M %p").lstrip("0"),
                })
            candidate += interval
        return slots
