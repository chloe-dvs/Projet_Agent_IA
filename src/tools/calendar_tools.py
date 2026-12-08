from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import recurring_ical_events
from icalendar import Calendar

from src.schemas import (
    AvailableSlot,
    CalendarEvent,
    Exam,
    StudentPreferences,
    Unavailability,
)

TZ = ZoneInfo("Europe/Paris")
DEFAULT_EXAM_DURATION = timedelta(hours=2)
MIN_SLOT_MINUTES = 30

WEEKDAY_MAP: dict[str, int] = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


def _normalize_dt(value: date | datetime) -> datetime:
    """Normalise une date ou un datetime (naïf ou aware) vers Europe/Paris."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=TZ)
        return value.astimezone(TZ)
    return datetime.combine(value, time.min, tzinfo=TZ)


def _expand_unavailability(
    unav: Unavailability,
    period_start: date,
    period_end: date,
) -> list[tuple[datetime, datetime]]:
    """Déplie une indisponibilité (ponctuelle, multi-jours ou récurrente) en intervalles."""
    range_start = unav.start_date or period_start
    if unav.end_date is not None:
        range_end = unav.end_date
    elif unav.weekday is not None:
        range_end = period_end
    else:
        range_end = range_start

    target_weekday = WEEKDAY_MAP[unav.weekday] if unav.weekday is not None else None
    intervals: list[tuple[datetime, datetime]] = []

    current_day = range_start
    while current_day <= range_end:
        if target_weekday is None or current_day.weekday() == target_weekday:
            if unav.all_day or unav.start_time is None or unav.end_time is None:
                start_dt = datetime.combine(current_day, time.min, tzinfo=TZ)
                end_dt = datetime.combine(current_day + timedelta(days=1), time.min, tzinfo=TZ)
            else:
                start_dt = datetime.combine(current_day, unav.start_time, tzinfo=TZ)
                end_dt = datetime.combine(current_day, unav.end_time, tzinfo=TZ)

            if end_dt > start_dt:
                intervals.append((start_dt, end_dt))

        current_day += timedelta(days=1)

    return intervals

CalendarSource = Literal["academic", "personal", "manual", "complete"]

def parse_calendar(
    file_path: str,
    start_date: date,
    end_date: date,
    source: CalendarSource = "personal",
) -> list[CalendarEvent]:
    """Parse un fichier .ics et retourne les événements sur [start_date, end_date]."""
    path = Path(file_path)
    if not file_path or not path.exists():
        return []

    with path.open("rb") as f:
        raw_bytes = f.read().replace(b"\r\r\n", b"\r\n")
        cal = Calendar.from_ical(raw_bytes)

    window_start = datetime.combine(start_date, time.min, tzinfo=TZ)
    window_end = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=TZ)

    expanded_events = recurring_ical_events.of(cal).between(window_start, window_end)
    parsed_events: list[CalendarEvent] = []

    for component in expanded_events:
        dtstart_prop = component.get("DTSTART")
        if dtstart_prop is None:
            continue

        raw_start = dtstart_prop.dt
        start_dt = _normalize_dt(raw_start)

        dtend_prop = component.get("DTEND")
        duration_prop = component.get("DURATION")

        if dtend_prop is not None:
            end_dt = _normalize_dt(dtend_prop.dt)
        elif duration_prop is not None:
            end_dt = start_dt + duration_prop.dt
        else:
            is_all_day = not isinstance(raw_start, datetime)
            end_dt = start_dt + (timedelta(days=1) if is_all_day else timedelta(hours=1))

        if end_dt <= start_dt:
            end_dt = start_dt + timedelta(days=1)

        summary = component.get("SUMMARY")
        title = str(summary) if summary else "Événement"
        parsed_events.append(
            CalendarEvent(
                title=title,
                start=start_dt,
                end=end_dt,
                source=source,
            )
        )

    parsed_events.sort(key=lambda e: e.start)
    return parsed_events


def merge_busy_intervals(
    academic_events: list[CalendarEvent],
    exams: list[Exam],
    personal_events: list[CalendarEvent],
    preferences: StudentPreferences,
) -> list[tuple[datetime, datetime]]:
    """Fusionne les intervalles occupés (EDT, examens, ICS personnel, indisponibilités)."""
    raw_intervals: list[tuple[datetime, datetime]] = []

    # 1. EDT académique + calendrier personnel
    for event in [*academic_events, *personal_events]:
        start_dt = _normalize_dt(event.start)
        end_dt = _normalize_dt(event.end)
        if end_dt > start_dt:
            raw_intervals.append((start_dt, end_dt))

    # 2. Examens (durée par défaut de 2h si end est None)
    for exam in exams:
        start_dt = _normalize_dt(exam.start)
        end_dt = (
            _normalize_dt(exam.end)
            if exam.end is not None
            else start_dt + DEFAULT_EXAM_DURATION
        )
        if end_dt > start_dt:
            raw_intervals.append((start_dt, end_dt))

    # 3. Indisponibilités (ponctuelles, multi-jours ou récurrentes)
    for unav in preferences.unavailability:
        raw_intervals.extend(
            _expand_unavailability(unav, preferences.start_date, preferences.end_date)
        )

    if not raw_intervals:
        return []

    raw_intervals.sort(key=lambda interval: (interval[0], interval[1]))
    merged: list[tuple[datetime, datetime]] = [raw_intervals[0]]

    for current_start, current_end in raw_intervals[1:]:
        last_start, last_end = merged[-1]
        if current_start <= last_end:
            merged[-1] = (last_start, max(last_end, current_end))
        else:
            merged.append((current_start, current_end))

    return merged


def calculate_available_slots(
    busy_intervals: list[tuple[datetime, datetime]],
    preferences: StudentPreferences,
) -> list[AvailableSlot]:
    """Calcule les créneaux libres à partir des intervalles occupés et des préférences."""
    available_slots: list[AvailableSlot] = []
    min_slot_delta = timedelta(minutes=min(MIN_SLOT_MINUTES, preferences.session_duration))

    current_day = preferences.start_date
    while current_day <= preferences.end_date:
        if not preferences.allow_weekend and current_day.weekday() >= 5:
            current_day += timedelta(days=1)
            continue

        day_start = datetime.combine(current_day, preferences.earliest_time, tzinfo=TZ)
        day_end = datetime.combine(current_day, preferences.latest_time, tzinfo=TZ)

        if day_end <= day_start:
            current_day += timedelta(days=1)
            continue

        cursor = day_start
        for busy_start, busy_end in busy_intervals:
            if busy_end <= day_start:
                continue
            if busy_start >= day_end:
                break

            clipped_start = max(busy_start, day_start)
            clipped_end = min(busy_end, day_end)

            if clipped_start > cursor and (clipped_start - cursor) >= min_slot_delta:
                available_slots.append(AvailableSlot(start=cursor, end=clipped_start))

            cursor = max(cursor, clipped_end)

        if day_end > cursor and (day_end - cursor) >= min_slot_delta:
            available_slots.append(AvailableSlot(start=cursor, end=day_end))

        current_day += timedelta(days=1)

    return available_slots