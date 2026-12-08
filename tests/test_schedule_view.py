from datetime import date, time

from src.schemas import StudentPreferences, Unavailability
from src.ui.preferences_form import rows_to_unavailability
from src.ui.schedule_view import busy_blocks_by_day

ICS = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//FR
BEGIN:VEVENT
UID:1@test
DTSTART;TZID=Europe/Paris:20261214T080000
DTEND;TZID=Europe/Paris:20261214T120000
RRULE:FREQ=WEEKLY;COUNT=2
SUMMARY:CM Analyse multicritere
END:VEVENT
END:VCALENDAR
"""


def test_blocks_show_imported_courses_and_estimated_personal(tmp_path):
    path = tmp_path / "cours.ics"
    path.write_bytes(ICS)
    table, _ = rows_to_unavailability([{"Jour": "Mardi", "Début": "18:00", "Fin": "20:00"}], "personal")
    prefs = StudentPreferences(
        selected_subjects=["A"], start_date=date(2026, 12, 14), end_date=date(2026, 12, 20),
        calendar_path=str(path), calendar_kind="academic",
        unavailability=table + [Unavailability(start_date=date(2026, 12, 19), reason="mariage")],
    )
    blocks = busy_blocks_by_day(prefs)

    monday = blocks[date(2026, 12, 14)]
    assert [(b.label, b.detail, b.start.time(), b.estimated) for b in monday] == [
        ("Cours", "CM Analyse multicritere", time(8), False)]
    tuesday = blocks[date(2026, 12, 15)]
    assert [(b.label, b.start.time(), b.end.time(), b.estimated) for b in tuesday] == [
        ("Perso (estimation)", time(18), time(20), True)]
    saturday = blocks[date(2026, 12, 19)]
    assert saturday[0].all_day and saturday[0].detail == "mariage" and saturday[0].label == "Perso"
    assert date(2026, 12, 21) not in blocks        # 2e occurrence du cours : hors période
