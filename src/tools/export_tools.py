from pathlib import Path
from datetime import datetime, timezone
from icalendar import Calendar, Event
from src.memory.student_memory import save_student_profile, _student_dir


def export_ics(schedule, academic):
    if not schedule.approved or not schedule.validation.is_valid:
        raise ValueError('Approval required')
    cal = Calendar()
    cal.add('prodid', '-//Course Planning Tutor//GRP04//')
    cal.add('version', '2.0')
    for session in schedule.sessions:
        event = Event()
        event.add('uid', f'{schedule.student_id}-{session.id}-{session.start.isoformat()}@course-planner')
        event.add('dtstamp', datetime.now(timezone.utc))
        event.add('dtstart', session.start)
        event.add('dtend', session.end)
        event.add('summary', academic.subjects[session.subject_id].name)
        event.add('description', session.objective)
        cal.add_component(event)
    return cal.to_ical()


def save_approved(profile, schedule, academic):
    content = export_ics(schedule, academic)
    folder = _student_dir(profile.student_id)
    save_student_profile(profile.student_id, profile)
    (folder / 'schedule.json').write_text(schedule.model_dump_json(indent=2), encoding='utf-8')
    (folder / 'schedule.ics').write_bytes(content)
