"""Weekday appointment slot generation using the clinic's local wall clock."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta


def _observed(day: date) -> date:
    if day.weekday() == 5:
        return day - timedelta(days=1)
    if day.weekday() == 6:
        return day + timedelta(days=1)
    return day


def _nth_weekday(year: int, month: int, weekday: int, occurrence: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (occurrence - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    last = date(year + (month == 12), 1 if month == 12 else month + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def us_federal_holidays(year: int) -> dict[date, str]:
    """Return observed U.S. federal holidays that close clinics for this year."""
    holidays: dict[date, str] = {}
    for actual_year in (year, year + 1):
        fixed = (
            (date(actual_year, 1, 1), "New Year's Day"),
            (date(actual_year, 6, 19), "Juneteenth National Independence Day"),
            (date(actual_year, 7, 4), "Independence Day"),
            (date(actual_year, 11, 11), "Veterans Day"),
            (date(actual_year, 12, 25), "Christmas Day"),
        )
        movable = (
            (_nth_weekday(actual_year, 1, 0, 3), "Birthday of Martin Luther King, Jr."),
            (_nth_weekday(actual_year, 2, 0, 3), "Washington's Birthday"),
            (_last_weekday(actual_year, 5, 0), "Memorial Day"),
            (_nth_weekday(actual_year, 9, 0, 1), "Labor Day"),
            (_nth_weekday(actual_year, 10, 0, 2), "Columbus Day"),
            (_nth_weekday(actual_year, 11, 3, 4), "Thanksgiving Day"),
        )
        for actual, name in (*fixed, *movable):
            observed = _observed(actual) if actual.weekday() < 5 or actual in {item[0] for item in fixed} else actual
            if observed.year == year:
                holidays[observed] = name
    return holidays


@dataclass(frozen=True)
class ClinicSchedule:
    opens_at: time = time(9, 0)
    closes_at: time = time(17, 0)
    slot_minutes: int = 30
    weekdays: tuple[int, ...] = (0, 1, 2, 3, 4)
    clinic_holidays: tuple[date, ...] = ()

    @classmethod
    def from_environment(cls) -> "ClinicSchedule":
        raw_holidays = os.environ.get("CLINIC_HOLIDAYS", "")
        try:
            clinic_holidays = tuple(sorted({date.fromisoformat(value.strip())
                                            for value in raw_holidays.split(",") if value.strip()}))
        except ValueError as error:
            raise ValueError("CLINIC_HOLIDAYS must be comma-separated dates in YYYY-MM-DD format.") from error
        return cls(
            opens_at=time.fromisoformat(os.environ.get("CLINIC_OPEN_TIME", "09:00")),
            closes_at=time.fromisoformat(os.environ.get("CLINIC_CLOSE_TIME", "17:00")),
            slot_minutes=int(os.environ.get("APPOINTMENT_MINUTES", "30")),
            clinic_holidays=clinic_holidays,
        )

    def __post_init__(self) -> None:
        if self.closes_at <= self.opens_at:
            raise ValueError("Clinic closing time must be after opening time.")
        if self.slot_minutes < 5 or self.slot_minutes > 240:
            raise ValueError("Appointment length must be between 5 and 240 minutes.")

    def holiday_dates(self, year: int) -> dict[date, str]:
        holidays = us_federal_holidays(year)
        holidays.update({day: "Clinic closure" for day in self.clinic_holidays if day.year == year})
        return holidays

    def closed_dates(self, year: int) -> list[str]:
        closed = {day.isoformat() for day in self.holiday_dates(year)}
        cursor = date(year, 1, 1)
        while cursor.year == year:
            if cursor.weekday() >= 5 or cursor.weekday() not in self.weekdays:
                closed.add(cursor.isoformat())
            cursor += timedelta(days=1)
        return sorted(closed)

    def is_open_date(self, slot_date: date) -> bool:
        return slot_date.weekday() < 5 and slot_date.weekday() in self.weekdays and slot_date not in self.holiday_dates(slot_date.year)

    def available_slots(
        self,
        slot_date: date,
        busy_starts: list[str],
        now: datetime | None = None,
    ) -> list[dict[str, str]]:
        if not self.is_open_date(slot_date):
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
