"""Métriques d'évaluation affichées après chaque génération de planning.

- CVR (Feasibility)     = contrôles échoués / contrôles effectués × 100   → cible 0 %
- TCR (Completeness)    = tâches planifiées / tâches demandées × 100      → cible 100 % si possible
- PQS (Personalization) = C · (0,35 + 0,65 · Q), calculé par P3 (StudySchedule.score) → proche de 1
- Tool Calling Accuracy = appels attendus, dans l'ordre / appels effectués × 100
- Execution Time        = mesuré dans app.py autour du graphe
"""

from src.planning.constraints import _norm, build_exams_by_subject
from src.schemas import Exam, StudentPreferences, StudySchedule

EXPECTED_TOOLS = ["retrieve_academic_context", "generate_study_schedule"]


def count_constraint_checks(
    schedule: StudySchedule, preferences: StudentPreferences, exams: list[Exam]
) -> int:
    """Nombre de contrôles effectués par validate_schedule (constraints.py) sur ce planning."""
    exams_by_subject = build_exams_by_subject(exams)
    checks = 0
    for i, session in enumerate(sorted(schedule.sessions, key=lambda s: _norm(s.start))):
        checks += 0 if preferences.allow_weekend else 1   # week-end
        checks += 1                                       # horaires autorisés
        checks += 1 if session.subject_id in exams_by_subject else 0  # avant l'examen
        checks += 1                                       # pas de chevauchement avec un créneau occupé
        checks += 1 if i > 0 else 0                       # pause avec la séance précédente
    checks += len({_norm(s.start).date() for s in schedule.sessions})  # charge quotidienne
    return checks


def constraint_violation_rate(
    schedule: StudySchedule, preferences: StudentPreferences, exams: list[Exam]
) -> float:
    """CVR = contrôles échoués / contrôles effectués × 100."""
    total = count_constraint_checks(schedule, preferences, exams)
    return 100 * len(schedule.validation.violations) / total if total else 0.0


def task_completion_rate(schedule: StudySchedule) -> float:
    """TCR = tâches planifiées / tâches demandées × 100 (en nombre de tâches, comme le benchmark)."""
    unscheduled = set(schedule.unscheduled_tasks)
    scheduled = {s.task_id for s in schedule.sessions} - unscheduled
    required = scheduled | unscheduled
    return 100 * len(scheduled) / len(required) if required else 0.0


def tool_calling_accuracy(trace: list[str]) -> float:
    """Appels attendus, dans l'ordre / appels de tools effectués × 100."""
    calls = [t for t in trace if not t.startswith(("RAG:", "JSON fallback"))]
    correct = 0
    for name in calls:
        if correct < len(EXPECTED_TOOLS) and name == EXPECTED_TOOLS[correct]:
            correct += 1
    return 100 * correct / max(len(calls), len(EXPECTED_TOOLS))
