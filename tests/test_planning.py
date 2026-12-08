from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from src.planning.task_decomposition import decompose_tasks, split_long_tasks
from src.planning.tree_of_thoughts import TreeOfThoughtsPlanner, summarize_tot_trace
from src.schemas import (
    AcademicData,
    Exam,
    Module,
    RevisionTask,
    StudentPreferences,
    StudentProfile,
    StudyPersona,
    Subject,
    SubjectDocument,
)
from src.tools.calendar_tools import calculate_available_slots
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
        "selected_subjects": ["BAYES", "IA"],
        "difficult_subjects": ["BAYES"],
        "start_date": date(2026, 12, 2),
        "end_date": date(2026, 12, 4),
        "max_daily_hours": 3.0,
        "earliest_time": time(9, 0),
        "latest_time": time(18, 0),
        "session_duration": 60,
        "allow_weekend": True,
    }
    defaults.update(overrides)
    return StudentPreferences(**defaults)


def test_t07_max_daily_hours_respected():
    prefs = _make_prefs(start_date=date(2026, 12, 2), end_date=date(2026, 12, 3), max_daily_hours=2.0)
    slots = calculate_available_slots([], prefs)
    tasks = [
        RevisionTask(id=f"t{i}", subject_id="BAYES", title=f"Tâche {i}", objective="Obj", estimated_duration=60, priority=0.8)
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
    day_counts: dict = {}
    for s in schedule.sessions:
        day_counts[s.start.date()] = day_counts.get(s.start.date(), 0) + 1
    assert all(count <= 2 for count in day_counts.values())
    assert summarize_tot_trace(nodes)["total_pruned"] > 0


def test_t08_imminent_exam_scheduled_before_exam():
    prefs = _make_prefs(start_date=date(2026, 12, 2), end_date=date(2026, 12, 5))
    exam_dt = datetime(2026, 12, 3, 14, 0, tzinfo=TZ)
    exams = [Exam(subject_ids=["BAYES"], start=exam_dt, end=datetime(2026, 12, 3, 16, 0, tzinfo=TZ))]
    busy = [(exam_dt, datetime(2026, 12, 3, 16, 0, tzinfo=TZ))]
    slots = calculate_available_slots(busy, prefs)

    tasks = [
        RevisionTask(id="b1", subject_id="BAYES", title="Prior/Posterior", objective="Maîtriser Bayes", estimated_duration=60, priority=0.9, deadline=exam_dt),
        RevisionTask(id="b2", subject_id="BAYES", title="Gibbs", objective="Exos Gibbs", estimated_duration=60, priority=0.8, deadline=exam_dt),
        RevisionTask(id="i1", subject_id="IA", title="RAG", objective="Réviser RAG", estimated_duration=60, priority=0.6),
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
    bayes_sessions = [s for s in schedule.sessions if s.subject_id == "BAYES"]
    assert len(bayes_sessions) == 2
    assert all(s.end <= exam_dt for s in bayes_sessions)


def test_t09_insufficient_time_reports_unscheduled_tasks():
    prefs = _make_prefs(start_date=date(2026, 12, 2), end_date=date(2026, 12, 2), max_daily_hours=2.0)
    slots = calculate_available_slots([], prefs)
    tasks = [
        RevisionTask(id=f"t{i}", subject_id="BAYES", title=f"Chapitre {i}", objective="Réviser", estimated_duration=60, priority=0.8)
        for i in range(4)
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
    subject = Subject(
        id="BAYES",
        module_id="MOD_STAT",
        name="Bayesian Statistics",
        documents=[
            SubjectDocument(id="DOC_1", subject_id="BAYES", title="Prior & Posterior", source_path="data/raw/b1.pdf", order=1),
            SubjectDocument(id="DOC_2", subject_id="BAYES", title="Gibbs Sampling", source_path="data/raw/b2.pdf", order=2),
        ],
    )
    tasks = decompose_tasks(
        subjects=[subject],
        rag_contexts={},
        exams=[],
        preferences=prefs,
        use_llm=False,
    )
    assert len(tasks) == 2
    assert tasks[0].document_id == "DOC_1"

    long_task = RevisionTask(
        id="long_1",
        subject_id="BAYES",
        document_id="DOC_1",
        title="Exercices complets",
        objective="Faire toute la fiche",
        estimated_duration=120,
        priority=0.8,
    )
    parts = split_long_tasks([long_task], session_duration=60)
    assert len(parts) == 2
    assert all(p.estimated_duration == 60 and p.document_id == "DOC_1" for p in parts)


def test_t13_replanning_keeps_completed_sessions():
    prefs = _make_prefs(start_date=date(2026, 12, 2), end_date=date(2026, 12, 4))
    profile = StudentProfile(
        student_id="student_001",
        preferences=prefs,
        persona=_make_persona("Balanced"),
    )
    academic = AcademicData(
        modules=[
            Module(
                id="MOD_2IA",
                module_name="Core 2IA",
                subjects=[
                    Subject(
                        id="BAYES",
                        module_id="MOD_2IA",
                        name="Bayesian Statistics",
                        documents=[
                            SubjectDocument(id="B1", subject_id="BAYES", title="Prior", source_path="b1.pdf", order=1),
                            SubjectDocument(id="B2", subject_id="BAYES", title="Gibbs", source_path="b2.pdf", order=2),
                        ],
                    ),
                    Subject(
                        id="IA",
                        module_id="MOD_2IA",
                        name="Agentic AI",
                        documents=[
                            SubjectDocument(id="I1", subject_id="IA", title="RAG", source_path="i1.pdf", order=1),
                        ],
                    ),
                ],
            )
        ]
    )

    first_run = run_planning_pipeline(profile, academic, rag_contexts={}, use_llm=False)
    schedule_v1 = first_run["schedule"]
    assert schedule_v1.validation.is_valid
    assert len(schedule_v1.sessions) == 3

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

def test_mix_subjects_false_groups_one_subject_per_day():
    """Avec mix_subjects=False et assez de jours libres, aucune journée ne mélange deux matières."""
    prefs = _make_prefs(
        selected_subjects=["BAYES", "IA"],
        start_date=date(2026, 12, 2),
        end_date=date(2026, 12, 5),  # 4 jours libres
        max_daily_hours=3.0,
        mix_subjects=False,
    )
    slots = calculate_available_slots([], prefs)
    tasks = [
        RevisionTask(id="b1", subject_id="BAYES", title="Bayes 1", objective="Obj", estimated_duration=60, priority=0.8),
        RevisionTask(id="b2", subject_id="BAYES", title="Bayes 2", objective="Obj", estimated_duration=60, priority=0.8),
        RevisionTask(id="i1", subject_id="IA", title="IA 1", objective="Obj", estimated_duration=60, priority=0.8),
        RevisionTask(id="i2", subject_id="IA", title="IA 2", objective="Obj", estimated_duration=60, priority=0.8),
    ]

    planner = TreeOfThoughtsPlanner(beam_width=3)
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
    assert len(schedule.sessions) == 4
    assert schedule.unscheduled_tasks == []

    subjects_by_day: dict = {}
    for s in schedule.sessions:
        subjects_by_day.setdefault(s.start.date(), set()).add(s.subject_id)
    assert all(len(subs) == 1 for subs in subjects_by_day.values())


def test_mix_subjects_true_still_schedules_all_tasks():
    """Le même cas avec mix_subjects=True reste valide et planifie toutes les tâches."""
    prefs = _make_prefs(
        selected_subjects=["BAYES", "IA"],
        start_date=date(2026, 12, 2),
        end_date=date(2026, 12, 5),
        max_daily_hours=3.0,
        mix_subjects=True,
    )
    slots = calculate_available_slots([], prefs)
    tasks = [
        RevisionTask(id="b1", subject_id="BAYES", title="Bayes 1", objective="Obj", estimated_duration=60, priority=0.8),
        RevisionTask(id="b2", subject_id="BAYES", title="Bayes 2", objective="Obj", estimated_duration=60, priority=0.8),
        RevisionTask(id="i1", subject_id="IA", title="IA 1", objective="Obj", estimated_duration=60, priority=0.8),
        RevisionTask(id="i2", subject_id="IA", title="IA 2", objective="Obj", estimated_duration=60, priority=0.8),
    ]

    planner = TreeOfThoughtsPlanner(beam_width=3)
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
    assert len(schedule.sessions) == 4
    assert schedule.unscheduled_tasks == []

def test_preferred_periods_places_sessions_in_afternoon():
    """Avec preferred_periods=['afternoon'], les séances sont placées l'après-midi."""
    prefs_afternoon = _make_prefs(
        selected_subjects=["BAYES"],
        difficult_subjects=[],
        start_date=date(2026, 12, 2),
        end_date=date(2026, 12, 3),
        earliest_time=time(8, 0),
        latest_time=time(18, 0),
        max_daily_hours=2.0,
        preferred_periods=["afternoon"],
    )
    tasks = [
        RevisionTask(id="b1", subject_id="BAYES", title="Bayes 1", objective="Obj 1", estimated_duration=60, priority=0.8),
        RevisionTask(id="b2", subject_id="BAYES", title="Bayes 2", objective="Obj 2", estimated_duration=60, priority=0.8),
    ]

    slots = calculate_available_slots([], prefs_afternoon)
    schedule, _ = TreeOfThoughtsPlanner(beam_width=3).search(
        student_id="student_001",
        tasks=tasks,
        slots=slots,
        persona=_make_persona("Balanced"),
        preferences=prefs_afternoon,
        exams=[],
        busy_intervals=[],
    )

    assert schedule.validation.is_valid
    assert len(schedule.sessions) == 2
    assert all(time(13, 0) <= s.start.time() < time(18, 0) for s in schedule.sessions)

    # Sans preferred_periods, le comportement par défaut (au plus tôt le matin) est conservé
    prefs_default = prefs_afternoon.model_copy(update={"preferred_periods": []})
    schedule_default, _ = TreeOfThoughtsPlanner(beam_width=3).search(
        student_id="student_001",
        tasks=tasks,
        slots=slots,
        persona=_make_persona("Balanced"),
        preferences=prefs_default,
        exams=[],
        busy_intervals=[],
    )
    assert schedule_default.validation.is_valid
    assert schedule_default.sessions[0].start.time() == time(8, 0)


def test_preferred_periods_is_soft_when_unavailable():
    """preferred_periods=['evening'] sans créneau le soir : les tâches sont quand même planifiées."""
    prefs = _make_prefs(
        selected_subjects=["BAYES"],
        difficult_subjects=[],
        start_date=date(2026, 12, 2),
        end_date=date(2026, 12, 2),
        earliest_time=time(8, 0),
        latest_time=time(17, 0),  # aucun créneau >= 18h
        max_daily_hours=2.0,
        preferred_periods=["evening"],
    )
    tasks = [
        RevisionTask(id="b1", subject_id="BAYES", title="Bayes 1", objective="Obj 1", estimated_duration=60, priority=0.8),
        RevisionTask(id="b2", subject_id="BAYES", title="Bayes 2", objective="Obj 2", estimated_duration=60, priority=0.8),
    ]

    slots = calculate_available_slots([], prefs)
    schedule, _ = TreeOfThoughtsPlanner(beam_width=3).search(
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
    assert schedule.unscheduled_tasks == []

# --- Pause de 15 min et urgence « au plus proche de l'examen » -------------------

def _make_academic() -> AcademicData:
    return AcademicData(modules=[Module(id="MOD", module_name="Module", subjects=[
        Subject(id="BAYES", module_id="MOD", name="Bayesian Statistics"),
        Subject(id="IA", module_id="MOD", name="Intelligence artificielle"),
    ])])


def _session(sid, start, end, subject="BAYES"):
    from src.schemas import StudySession
    return StudySession(id=sid, task_id=sid, subject_id=subject, objective="o", start=start, end=end)


def test_break_required_between_sessions_and_busy_intervals():
    from src.planning.constraints import can_place_session
    prefs = _make_prefs()
    day = date(2026, 12, 2)
    at = lambda h, m=0: datetime.combine(day, time(h, m), tzinfo=TZ)
    existing = [_session("s1", at(9), at(10))]
    busy = [(at(14), at(16))]                       # un cours
    # Collée à la séance précédente : refusée ; 15 min après : acceptée
    assert not can_place_session(_session("c", at(10), at(11)), existing, busy, prefs, {})[0]
    assert can_place_session(_session("c", at(10, 15), at(11, 15)), existing, busy, prefs, {})[0]
    # Finit juste au début du cours : refusée ; 15 min avant : acceptée
    assert not can_place_session(_session("c", at(13), at(14)), existing, busy, prefs, {})[0]
    assert can_place_session(_session("c", at(12, 45), at(13, 45)), existing, busy, prefs, {})[0]
    # Commence à la fin du cours : refusée ; 15 min après : acceptée
    assert not can_place_session(_session("c", at(16), at(17)), existing, busy, prefs, {})[0]
    assert can_place_session(_session("c", at(16, 15), at(17, 15)), existing, busy, prefs, {})[0]


def test_generated_schedule_always_has_15_min_breaks():
    from src.schemas import Unavailability
    prefs = _make_prefs(
        max_daily_hours=6.0,
        unavailability=[Unavailability(weekday="wednesday", all_day=False, start_time=time(12), end_time=time(13))],
    )
    tasks = [RevisionTask(id=f"t{i}", subject_id="BAYES" if i % 2 else "IA", title="t", objective="o",
                          estimated_duration=60, priority=0.5) for i in range(10)]
    profile = StudentProfile(student_id="s", preferences=prefs, persona=_make_persona())
    result = run_planning_pipeline(profile, _make_academic(), {}, existing_tasks=tasks, use_llm=False)
    sessions = sorted(result["schedule"].sessions, key=lambda s: s.start)
    assert result["schedule"].validation.is_valid and sessions
    for a, b in zip(sessions, sessions[1:]):
        if a.start.date() == b.start.date():
            assert (b.start - a.end).total_seconds() >= 15 * 60
    noon = [s for s in sessions if s.start.weekday() == 2]
    for s in noon:   # mercredi : rien entre 11h45 et 13h15
        assert s.end.astimezone(TZ).time() <= time(11, 45) or s.start.astimezone(TZ).time() >= time(13, 15)


def test_urgency_5_places_sessions_close_to_exam():
    prefs = _make_prefs(start_date=date(2026, 12, 1), end_date=date(2026, 12, 14),
                        selected_subjects=["BAYES"], difficult_subjects=[], habits={"urgency": 5})
    exam = datetime(2026, 12, 12, 9, 0, tzinfo=TZ)
    tasks = [RevisionTask(id=f"t{i}", subject_id="BAYES", title="t", objective="o",
                          estimated_duration=60, priority=0.5, deadline=exam) for i in range(3)]
    academic = _make_academic().model_copy(update={"exams": [Exam(subject_ids=["BAYES"], start=exam)]})
    profile = StudentProfile(student_id="s", preferences=prefs, persona=_make_persona("Deadline-Driven"))
    sessions = run_planning_pipeline(profile, academic, {}, existing_tasks=tasks, use_llm=False)["schedule"].sessions
    assert len(sessions) == 3
    assert all((exam - s.end).days < 3 for s in sessions)     # dans les 3 derniers jours
    assert all(s.end <= exam for s in sessions)               # jamais après l'examen
