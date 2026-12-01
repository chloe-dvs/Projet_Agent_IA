from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import recurring_ical_events
from icalendar import Calendar

from src.schemas import AvailableSlot, CalendarEvent, Exam, StudentPreferences

TZ = ZoneInfo("Europe/Paris")
DEFAULT_EXAM_DURATION = timedelta(hours=2)
MIN_SLOT_MINUTES = 30


def _normalize_dt(value: date | datetime) -> datetime:
    """Normalise une date ou un datetime (naïf ou avec fuseau) vers Europe/Paris."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=TZ)
        return value.astimezone(TZ)
    # Cas d'un objet `date` pur (événement ICS journée entière)
    return datetime.combine(value, time.min, tzinfo=TZ)


def parse_personal_calendar(
    file_path: str,
    start_date: date,
    end_date: date,
) -> list[CalendarEvent]:
    """
    Parse a personal calendar file and return a list of CalendarEvent objects.

    Args:
        file_path (str): The path to the personal calendar file.
        start_date (date): The start date for filtering events.
        end_date (date): The end date for filtering events.

    Returns:
        list[CalendarEvent]: A list of CalendarEvent objects.
    """
    path = Path(file_path)
    if not file_path or not path.exists():
        return []

    with path.open("rb") as f:
        cal = Calendar.from_ical(f.read())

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
            # Si ni DTEND ni DURATION : 1 journée si événement all-day, sinon 1h par défaut
            is_all_day = not isinstance(raw_start, datetime)
            end_dt = start_dt + (timedelta(days=1) if is_all_day else timedelta(hours=1))

        if end_dt <= start_dt:
            end_dt = start_dt + timedelta(days=1)

        title = str(component.get("SUMMARY", "Événement personnel"))
        parsed_events.append(
            CalendarEvent(
                title=title,
                start=start_dt,
                end=end_dt,
                source="personal",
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
    """
    Merge busy intervals from academic events, exams, and personal events.

    Args:
        academic_events (list[CalendarEvent]): A list of academic calendar events.
        exams (list[Exam]): A list of exam events.
        personal_events (list[CalendarEvent]): A list of personal calendar events.
        preferences (StudentPreferences): Student preferences for scheduling.

    Returns:
        list[tuple[datetime, datetime]]: A list of merged busy intervals as tuples of start and end datetimes.
    """
    raw_intervals: list[tuple[datetime, datetime]] = []

    # 1. EDT académique + calendrier personnel
    for event in [*academic_events, *personal_events]:
        start_dt = _normalize_dt(event.start)
        end_dt = _normalize_dt(event.end)
        if end_dt > start_dt:
            raw_intervals.append((start_dt, end_dt))

    # 2. Examens (avec durée par défaut de 2h si end est None)
    for exam in exams:
        start_dt = _normalize_dt(exam.start)
        end_dt = (
            _normalize_dt(exam.end)
            if exam.end is not None
            else start_dt + DEFAULT_EXAM_DURATION
        )
        if end_dt > start_dt:
            raw_intervals.append((start_dt, end_dt))

    # 3. Indisponibilités ponctuelles saisies par l'étudiant
    for unav in preferences.unavailability:
        if unav.all_day or unav.start is None or unav.end is None:
            start_dt = datetime.combine(unav.date, time.min, tzinfo=TZ)
            end_dt = datetime.combine(unav.date + timedelta(days=1), time.min, tzinfo=TZ)
        else:
            start_dt = datetime.combine(unav.date, unav.start, tzinfo=TZ)
            end_dt = datetime.combine(unav.date, unav.end, tzinfo=TZ)

        if end_dt > start_dt:
            raw_intervals.append((start_dt, end_dt))

    if not raw_intervals:
        return []

    # Tri puis fusion des intervalles qui se chevauchent ou se touchent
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
    """
    Calculate available time slots based on busy intervals and student preferences.

    Args:
        busy_intervals (list[tuple[datetime, datetime]]): A list of merged busy intervals.
        preferences (StudentPreferences): Student preferences for scheduling.

    Returns:
        list[AvailableSlot]: A list of available time slots as AvailableSlot objects.
    """
    available_slots: list[AvailableSlot] = []
    min_slot_delta = timedelta(minutes=min(MIN_SLOT_MINUTES, preferences.session_duration))

    current_day = preferences.start_date
    while current_day <= preferences.end_date:
        # Respect de la contrainte week-end (5 = samedi, 6 = dimanche)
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
            # Ignorer les intervalles hors de la journée courante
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