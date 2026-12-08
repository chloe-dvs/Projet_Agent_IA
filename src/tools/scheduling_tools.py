import json
from typing import Any

from langchain_core.tools import tool

from src.planning.task_decomposition import decompose_tasks, split_long_tasks
from src.planning.tree_of_thoughts import TreeOfThoughtsPlanner, summarize_tot_trace
from src.schemas import (
    AcademicData,
    RevisionTask,
    StudentPreferences,
    StudentProfile,
    StudyPersona,
    StudySchedule,
)
from src.progress import report_progress
from src.tools.calendar_tools import (
    calculate_available_slots,
    merge_busy_intervals,
    parse_calendar,
)

DEFAULT_PERSONA = StudyPersona(
    id="balanced",
    name="Balanced",
    description="Équilibre matières et charge",
    weights={
        "urgency": 0.20,
        "difficulty": 0.20,
        "regularity": 0.15,
        "balance": 0.35,
        "flexibility": 0.10,
    },
)


def run_planning_pipeline(
    profile: StudentProfile,
    academic_data: AcademicData,
    rag_contexts: dict[str, str],
    previous_schedule: StudySchedule | None = None,
    existing_tasks: list[RevisionTask] | None = None,
    use_llm: bool = True,
) -> dict[str, Any]:
    """Exécute le pipeline complet P3 (calendrier -> tâches -> ToT -> validation)."""
    prefs = profile.preferences
    persona = profile.persona or DEFAULT_PERSONA

    # 1. Replanning : isoler les séances déjà terminées
    completed_sessions = []
    completed_task_ids: set[str] = set()
    if previous_schedule is not None:
        completed_sessions = [
            s for s in previous_schedule.sessions if s.status == "completed"
        ]
        completed_task_ids = {s.task_id for s in completed_sessions}

    # 2. Calendrier importé + fusion des indisponibilités + créneaux libres
    report_progress(0.28, "Calcul des créneaux libres…")
    calendar_events = (
        parse_calendar(
            prefs.calendar_path,
            prefs.start_date,
            prefs.end_date,
            source=prefs.calendar_kind or "personal",
        )
        if prefs.calendar_path
        else []
    )
    busy_intervals = merge_busy_intervals(
        academic_events=academic_data.timetable,
        exams=academic_data.exams,
        personal_events=calendar_events,
        preferences=prefs,
    )
    slots = calculate_available_slots(busy_intervals, prefs)

    # 3. Décomposition des tâches (ou réutilisation des tâches restantes)
    if existing_tasks is not None:
        tasks = [t for t in existing_tasks if t.id not in completed_task_ids]
    else:
        raw_tasks = decompose_tasks(
            subjects=list(academic_data.subjects.values()),
            rag_contexts=rag_contexts,
            exams=academic_data.exams,
            preferences=prefs,
            completed_task_ids=completed_task_ids,
            use_llm=use_llm,
        )
        tasks = split_long_tasks(raw_tasks, prefs.session_duration)

    # 4. Exploration Tree of Thoughts + validation Python + scoring
    report_progress(0.82, "Exploration des plannings possibles (Tree of Thoughts)…")
    planner = TreeOfThoughtsPlanner()
    best_schedule, tot_nodes = planner.search(
        student_id=profile.student_id,
        tasks=tasks,
        slots=slots,
        persona=persona,
        preferences=prefs,
        exams=academic_data.exams,
        busy_intervals=busy_intervals,
        fixed_sessions=completed_sessions,
    )

    report_progress(0.95, "Validation du planning…")
    return {
        "schedule": best_schedule,
        "tasks": tasks,
        "available_slots": slots,
        "tot_summary": summarize_tot_trace(tot_nodes),
    }


@tool
def calculate_available_slots_tool(
    preferences_json: str,
    academic_data_json: str,
) -> str:
    """Calcule les créneaux de révision libres à partir des préférences étudiantes
    (JSON StudentPreferences) et des données académiques (JSON AcademicData)."""
    prefs = StudentPreferences.model_validate_json(preferences_json)
    academic = AcademicData.model_validate_json(academic_data_json)
    calendar_events = (
        parse_calendar(
            prefs.calendar_path,
            prefs.start_date,
            prefs.end_date,
            source=prefs.calendar_kind or "personal",
        )
        if prefs.calendar_path
        else []
    )
    busy = merge_busy_intervals(academic.timetable, academic.exams, calendar_events, prefs)
    slots = calculate_available_slots(busy, prefs)
    return json.dumps(
        {
            "slots_count": len(slots),
            "total_free_minutes": sum(s.minutes for s in slots),
            "slots": [s.model_dump(mode="json") for s in slots],
        },
        ensure_ascii=False,
    )


@tool
def generate_candidates_tool(
    profile_json: str,
    academic_data_json: str,
    rag_contexts_json: str = "{}",
) -> str:
    """Génère le meilleur planning faisable via Tree of Thoughts à partir du profil
    étudiant (JSON StudentProfile), des données académiques (JSON AcademicData) et
    des extraits RAG par matière (JSON dict)."""
    profile = StudentProfile.model_validate_json(profile_json)
    academic = AcademicData.model_validate_json(academic_data_json)
    rag_contexts: dict[str, str] = json.loads(rag_contexts_json)

    result = run_planning_pipeline(
        profile=profile,
        academic_data=academic,
        rag_contexts=rag_contexts,
        use_llm=True,
    )
    schedule: StudySchedule = result["schedule"]
    return json.dumps(
        {
            "schedule": schedule.model_dump(mode="json"),
            "tot_summary": result["tot_summary"],
        },
        ensure_ascii=False,
    )