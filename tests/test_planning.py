from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from src.planning.tree_of_thoughts import TreeOfThoughtsPlanner, summarize_tot_trace
from src.schemas import (
    Exam,
    RevisionTask,
    StudentPreferences,
    StudyPersona,
)
from src.tools.calendar_tools import calculate_available_slots
from src.planning.task_decomposition import decompose_tasks, split_long_tasks
from src.schemas import AcademicData, Module, StudentProfile
from src.tools.scheduling_tools import run_planning_pipeline

TZ = ZoneInfo("Europe/Paris")


def _make_persona(name: str = "Balanced") -> StudyPersona:
    weights_map = {
        "Balanced": {
            "urgency": 0.20,
            "difficulty": 0.20,
            "regularity": 0.15,
            "balance": 0.35,
            "flexibility": 0.10,
        },
        "Deadline-Driven": {
            "urgency": 0.50,
            "difficulty": 0.20,
            "regularity": 0.10,
            "balance": 0.10,
            "flexibility": 0.10,
        },
    }
    return StudyPersona(
        id=name.lower(),
        name=name,
        description=f"Persona {name}",
        weights=weights_map[name],
    )


def _make_prefs(**overrides) -> StudentPreferences:
    defaults = {
        "selected_modules": ["BAYES", "IA"],
        "start_date": date(2026, 12, 2),
        "end_date": date(2026, 12, 4),
        "max_daily_hours": 3.0,
        "earliest_time": time(9, 0),
        "latest_time": time(18, 0),
        "session_duration": 60,
        "allow_weekend": True,
        "mastery_levels": {"BAYES": 2, "IA": 4},
    }
    defaults.update(overrides)
    return StudentPreferences(**defaults)


def test_t07_max_daily_hours_respected():
    """T07 : Aucune journée ne doit dépasser max_daily_hours (3h = 180 min)."""
    prefs = _make_prefs(start_date=date(2026, 12, 2), end_date=date(2026, 12, 3), max_daily_hours=2.0)
    slots = calculate_available_slots([], prefs)
    tasks = [
        RevisionTask(id=f"t{i}", module_id="BAYES", title=f"Tâche {i}", objective="Obj", estimated_duration=60, priority=0.8)
        for i in range(4)
    ]

    planner = TreeOfThoughtsPlanner(beam_width=3)
    schedule, nodes = planner.search(
        student_id="student_001",
        tasks=tasks,
        slots=slots,
        persona=_make_persona("Balanced"),
        preferences=prefs,
        exams=[],
        busy_intervals=[],
    )

    assert schedule.validation.is_valid
    assert len(schedule.sessions) == 4
    assert schedule.unscheduled_tasks == []
    # 2h max/jour sur 2 jours => 2 séances par jour maximum
    day_counts = {}
    for s in schedule.sessions:
        day_counts[s.start.date()] = day_counts.get(s.start.date(), 0) + 1
    assert all(count <= 2 for count in day_counts.values())
    assert summarize_tot_trace(nodes)["total_pruned"] > 0


def test_t08_imminent_exam_scheduled_before_exam():
    """T08 : Toutes les révisions d'un module ont lieu avant son examen."""
    prefs = _make_prefs(start_date=date(2026, 12, 2), end_date=date(2026, 12, 5))
    exam_dt = datetime(2026, 12, 3, 14, 0, tzinfo=TZ)
    exams = [Exam(module_id="BAYES", start=exam_dt, end=datetime(2026, 12, 3, 16, 0, tzinfo=TZ))]
    busy = [(exam_dt, datetime(2026, 12, 3, 16, 0, tzinfo=TZ))]
    slots = calculate_available_slots(busy, prefs)

    tasks = [
        RevisionTask(id="b1", module_id="BAYES", title="Prior/Posterior", objective="Maîtriser Bayes", estimated_duration=60, priority=0.9, deadline=exam_dt),
        RevisionTask(id="b2", module_id="BAYES", title="Gibbs", objective="Exos Gibbs", estimated_duration=60, priority=0.8, deadline=exam_dt),
        RevisionTask(id="i1", module_id="IA", title="RAG", objective="Réviser RAG", estimated_duration=60, priority=0.6),
    ]

    planner = TreeOfThoughtsPlanner()
    schedule, _ = planner.search(
        student_id="student_001",
        tasks=tasks,
        slots=slots,
        persona=_make_persona("Deadline-Driven"),
        preferences=prefs,
        exams=exams,
        busy_intervals=busy,
    )

    assert schedule.validation.is_valid
    bayes_sessions = [s for s in schedule.sessions if s.module_id == "BAYES"]
    assert len(bayes_sessions) == 2
    assert all(s.end <= exam_dt for s in bayes_sessions)


def test_t09_insufficient_time_reports_unscheduled_tasks():
    """T09 : Si le temps est insuffisant, les tâches restantes sont listées dans unscheduled_tasks."""
    prefs = _make_prefs(
        start_date=date(2026, 12, 2),
        end_date=date(2026, 12, 2),
        max_daily_hours=2.0,  # 2h dispo au total
    )
    slots = calculate_available_slots([], prefs)
    tasks = [
        RevisionTask(id=f"t{i}", module_id="BAYES", title=f"Chapitre {i}", objective="Réviser", estimated_duration=60, priority=0.8)
        for i in range(4)  # 4h demandées
    ]

    planner = TreeOfThoughtsPlanner()
    schedule, _ = planner.search(
        student_id="student_001",
        tasks=tasks,
        slots=slots,
        persona=_make_persona("Balanced"),
        preferences=prefs,
        exams=[],
        busy_intervals=[],
    )

    assert schedule.validation.is_valid
    assert len(schedule.sessions) == 2
    assert len(schedule.unscheduled_tasks) == 2

def test_task_decomposition_fallback_and_split():
    prefs = _make_prefs(session_duration=60)
    modules = [
        Module(
            id="BAYES",
            name="Bayesian Statistics",
            chapters=["Prior & Posterior", "Gibbs Sampling"],
        )
    ]
    tasks = decompose_tasks(
        modules=modules,
        rag_contexts={},
        exams=[],
        preferences=prefs,
        use_llm=False,  # teste le fallback déterministe sans appeler Ollama
    )
    assert len(tasks) == 2

    long_task = RevisionTask(
        id="long_1",
        module_id="BAYES",
        title="Exercices complets",
        objective="Faire toute la fiche",
        estimated_duration=120,
        priority=0.8,
    )
    parts = split_long_tasks([long_task], session_duration=60)
    assert len(parts) == 2
    assert all(p.estimated_duration == 60 for p in parts)


def test_t13_replanning_keeps_completed_sessions():
    """T13 : Une séance terminée est conservée, les autres sont replanifiées."""
    prefs = _make_prefs(start_date=date(2026, 12, 2), end_date=date(2026, 12, 4))
    profile = StudentProfile(
        student_id="student_001",
        preferences=prefs,
        persona=_make_persona("Balanced"),
    )
    academic = AcademicData(
        modules=[
            Module(id="BAYES", name="Bayesian Statistics", chapters=["Prior", "Gibbs"]),
            Module(id="IA", name="Agentic AI", chapters=["RAG"]),
        ]
    )

    first_run = run_planning_pipeline(profile, academic, rag_contexts={}, use_llm=False)
    schedule_v1 = first_run["schedule"]
    assert schedule_v1.validation.is_valid
    assert len(schedule_v1.sessions) == 3

    # L'étudiant termine la 1re séance, mais manque la 2e
    schedule_v1.sessions[0].status = "completed"
    schedule_v1.sessions[1].status = "missed"
    completed_id = schedule_v1.sessions[0].id

    second_run = run_planning_pipeline(
        profile=profile,
        academic_data=academic,
        rag_contexts={},
        previous_schedule=schedule_v1,
        existing_tasks=first_run["tasks"],
        use_llm=False,
    )
    schedule_v2 = second_run["schedule"]
    assert schedule_v2.validation.is_valid
    assert any(s.id == completed_id and s.status == "completed" for s in schedule_v2.sessions)
    assert len(schedule_v2.sessions) == 3