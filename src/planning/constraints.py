from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from src.schemas import (
    Exam,
    StudentPreferences,
    StudySession,
    ValidationReport,
)

TZ = ZoneInfo("Europe/Paris")

# Pause minimale entre une séance de révision et toute autre occupation
# (autre séance, cours, indisponibilité, examen).
MIN_BREAK = timedelta(minutes=15)


def _norm(dt: datetime) -> datetime:
    return dt.replace(tzinfo=TZ) if dt.tzinfo is None else dt.astimezone(TZ)


def _overlaps(start_a: datetime, end_a: datetime, start_b: datetime, end_b: datetime) -> bool:
    return start_a < end_b and start_b < end_a


def build_exams_by_subject(exams: list[Exam]) -> dict[str, datetime]:
    """Associe chaque subject_id à la date de son examen le plus proche."""
    exams_by_subject: dict[str, datetime] = {}
    for exam in exams:
        exam_start = _norm(exam.start)
        for sid in exam.subject_ids:
            if sid not in exams_by_subject or exam_start < exams_by_subject[sid]:
                exams_by_subject[sid] = exam_start
    return exams_by_subject


def can_place_session(
    candidate: StudySession,
    existing_sessions: list[StudySession],
    busy_intervals: list[tuple[datetime, datetime]],
    preferences: StudentPreferences,
    exams_by_subject: dict[str, datetime],
) -> tuple[bool, str | None]:
    """Vérifie si une séance candidate respecte toutes les contraintes strictes."""
    start = _norm(candidate.start)
    end = _norm(candidate.end)

    if end <= start:
        return False, "Durée de séance nulle ou négative."

    # 1. Respect du week-end
    if not preferences.allow_weekend and start.weekday() >= 5:
        return False, f"Séance placée le week-end ({start.date()})."

    # 2. Respect des horaires autorisés
    if start.time() < preferences.earliest_time or end.time() > preferences.latest_time:
        return False, f"Hors plage horaire autorisée ({start.time()}-{end.time()})."

    # 3. Révision strictement avant l'examen de la matière
    exam_start = exams_by_subject.get(candidate.subject_id)
    if exam_start is not None and end > exam_start:
        return False, f"Séance après l'examen de {candidate.subject_id}."

    # 4. Aucun chevauchement avec les indisponibilités / cours / examens,
    #    pause de MIN_BREAK comprise avant et après
    for busy_start, busy_end in busy_intervals:
        if _overlaps(start - MIN_BREAK, end + MIN_BREAK, _norm(busy_start), _norm(busy_end)):
            return False, f"Moins de 15 min de pause avec un créneau occupé ({busy_start} - {busy_end})."

    # 5. Aucun chevauchement avec les séances déjà planifiées + max quotidien
    day_minutes = int((end - start).total_seconds() // 60)
    for session in existing_sessions:
        s_start = _norm(session.start)
        s_end = _norm(session.end)
        if _overlaps(start - MIN_BREAK, end + MIN_BREAK, s_start, s_end):
            return False, f"Moins de 15 min de pause avec la séance {session.id}."
        if s_start.date() == start.date():
            day_minutes += int((s_end - s_start).total_seconds() // 60)

    max_minutes = int(preferences.max_daily_hours * 60)
    if day_minutes > max_minutes:
        return False, f"Dépassement du maximum quotidien ({day_minutes} > {max_minutes} min)."

    return True, None


def validate_schedule(
    sessions: list[StudySession],
    busy_intervals: list[tuple[datetime, datetime]],
    preferences: StudentPreferences,
    exams: list[Exam],
) -> ValidationReport:
    """Audit complet des contraintes strictes sur un planning."""
    violations: list[str] = []
    exams_by_subject = build_exams_by_subject(exams)
    daily_minutes: dict = defaultdict(int)

    sorted_sessions = sorted(sessions, key=lambda s: _norm(s.start))

    for i, session in enumerate(sorted_sessions):
        start = _norm(session.start)
        end = _norm(session.end)
        duration_min = int((end - start).total_seconds() // 60)
        daily_minutes[start.date()] += duration_min

        if not preferences.allow_weekend and start.weekday() >= 5:
            violations.append(f"[{session.id}] Séance placée le week-end ({start.date()}).")

        if start.time() < preferences.earliest_time or end.time() > preferences.latest_time:
            violations.append(f"[{session.id}] Hors horaires autorisés ({start.time()}-{end.time()}).")

        exam_start = exams_by_subject.get(session.subject_id)
        if exam_start is not None and end > exam_start:
            violations.append(f"[{session.id}] Séance après la date d'examen de {session.subject_id}.")

        for busy_start, busy_end in busy_intervals:
            if _overlaps(start - MIN_BREAK, end + MIN_BREAK, _norm(busy_start), _norm(busy_end)):
                violations.append(f"[{session.id}] Chevauchement ou moins de 15 min de pause avec un événement occupé.")
                break

        if i > 0:
            prev_end = _norm(sorted_sessions[i - 1].end)
            if start < prev_end + MIN_BREAK:
                violations.append(
                    f"[{session.id}] Chevauchement ou moins de 15 min de pause avec la séance précédente "
                    f"({sorted_sessions[i - 1].id})."
                )

    max_minutes = int(preferences.max_daily_hours * 60)
    for day, total_min in daily_minutes.items():
        if total_min > max_minutes:
            violations.append(f"[{day}] Charge quotidienne excessive ({total_min} min > {max_minutes} min).")

    return ValidationReport(is_valid=len(violations) == 0, violations=violations)