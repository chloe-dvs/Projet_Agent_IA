from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from src.schemas import (
    CalendarEvent,
    Exam,
    StudentPreferences,
    Unavailability,
)
from src.tools.calendar_tools import (
    calculate_available_slots,
    merge_busy_intervals,
    parse_calendar,
)

TZ = ZoneInfo("Europe/Paris")


def _make_preferences(**overrides) -> StudentPreferences:
    defaults = {
        "selected_subjects": ["BAYES"],
        "start_date": date(2026, 12, 2),
        "end_date": date(2026, 12, 2),
        "earliest_time": time(8, 0),
        "latest_time": time(22, 0),
        "session_duration": 60,
        "allow_weekend": True,
    }
    defaults.update(overrides)
    return StudentPreferences(**defaults)


def test_parse_calendar_with_recurrence(tmp_path: Path):
    ics_content = "\r\n".join([
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//GRP04//CoursePlanningTutor//FR",
        "BEGIN:VEVENT",
        "SUMMARY:Entraînement sport",
        "DTSTART:20261201T180000",
        "DTEND:20261201T190000",
        "RRULE:FREQ=WEEKLY;COUNT=2",
        "END:VEVENT",
        "END:VCALENDAR",
    ])
    ics_file = tmp_path / "perso.ics"
    ics_file.write_text(ics_content, encoding="utf-8")

    events = parse_calendar(
        str(ics_file),
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 10),
    )

    assert len(events) == 2
    assert events[0].title == "Entraînement sport"
    assert events[0].start == datetime(2026, 12, 1, 18, 0, tzinfo=TZ)
    assert events[1].start == datetime(2026, 12, 8, 18, 0, tzinfo=TZ)


def test_merge_busy_intervals_and_recurring_unavailability():
    prefs = _make_preferences(
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 9),
        unavailability=[
            Unavailability(
                start_date=date(2026, 12, 2),
                all_day=False,
                start_time=time(12, 0),
                end_time=time(13, 30),
                reason="Déjeuner",
            ),
            Unavailability(
                weekday="tuesday",
                all_day=False,
                start_time=time(18, 0),
                end_time=time(20, 0),
                reason="Sport hebdomadaire",
            ),
        ],
    )
    academic = [
        CalendarEvent(
            title="Cours IA",
            start=datetime(2026, 12, 2, 10, 0, tzinfo=TZ),
            end=datetime(2026, 12, 2, 12, 30, tzinfo=TZ),
            source="academic",
        )
    ]
    exams = [
        Exam(subject_ids=["BAYES"], start=datetime(2026, 12, 2, 15, 0, tzinfo=TZ), end=None)
    ]

    merged = merge_busy_intervals(academic, exams, [], prefs)

    assert merged == [
        (datetime(2026, 12, 1, 18, 0, tzinfo=TZ), datetime(2026, 12, 1, 20, 0, tzinfo=TZ)),
        (datetime(2026, 12, 2, 10, 0, tzinfo=TZ), datetime(2026, 12, 2, 13, 30, tzinfo=TZ)),
        (datetime(2026, 12, 2, 15, 0, tzinfo=TZ), datetime(2026, 12, 2, 17, 0, tzinfo=TZ)),
        (datetime(2026, 12, 8, 18, 0, tzinfo=TZ), datetime(2026, 12, 8, 20, 0, tzinfo=TZ)),
    ]


def test_calculate_available_slots_doc_example():
    prefs = _make_preferences()
    academic = [
        CalendarEvent(
            title="Cours",
            start=datetime(2026, 12, 2, 8, 0, tzinfo=TZ),
            end=datetime(2026, 12, 2, 16, 0, tzinfo=TZ),
            source="academic",
        )
    ]
    personal = [
        CalendarEvent(
            title="Rendez-vous",
            start=datetime(2026, 12, 2, 16, 0, tzinfo=TZ),
            end=datetime(2026, 12, 2, 17, 0, tzinfo=TZ),
            source="personal",
        ),
        CalendarEvent(
            title="Sport",
            start=datetime(2026, 12, 2, 18, 0, tzinfo=TZ),
            end=datetime(2026, 12, 2, 19, 0, tzinfo=TZ),
            source="personal",
        ),
    ]

    busy = merge_busy_intervals(academic, [], personal, prefs)
    slots = calculate_available_slots(busy, prefs)

    assert len(slots) == 2
    assert (slots[0].start, slots[0].end) == (
        datetime(2026, 12, 2, 17, 0, tzinfo=TZ),
        datetime(2026, 12, 2, 18, 0, tzinfo=TZ),
    )
    assert slots[0].minutes == 60
    assert (slots[1].start, slots[1].end) == (
        datetime(2026, 12, 2, 19, 0, tzinfo=TZ),
        datetime(2026, 12, 2, 22, 0, tzinfo=TZ),
    )
    assert slots[1].minutes == 180


def test_weekend_excluded():
    prefs = _make_preferences(
        start_date=date(2026, 12, 5),
        end_date=date(2026, 12, 6),
        allow_weekend=False,
    )

    slots = calculate_available_slots([], prefs)

    assert slots == []

def test_parse_calendar_with_complete_source(tmp_path: Path):
    ics_content = "\n".join([
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//GRP04//CoursePlanningTutor//FR",
        "BEGIN:VEVENT",
        "DTSTART:20261202T100000",
        "DTEND:20261202T120000",
        "END:VEVENT",
        "END:VCALENDAR",
    ])
    ics_file = tmp_path / "complet.ics"
    ics_file.write_text(ics_content, encoding="utf-8", newline="")

    events = parse_calendar(
        str(ics_file),
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 5),
        source="complete",
    )

    assert len(events) == 1
    assert events[0].source == "complete"
    assert events[0].title == "Événement"