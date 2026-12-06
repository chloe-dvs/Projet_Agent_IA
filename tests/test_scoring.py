from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from src.planning.scoring import score_schedule
from src.schemas import (
    AvailableSlot,
    Exam,
    RevisionTask,
    StudentPreferences,
    StudyPersona,
    StudySession,
)

TZ = ZoneInfo("Europe/Paris")

PERSONAS = {
    "Balanced": StudyPersona(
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
    ),
    "Deadline-Driven": StudyPersona(
        id="deadline_driven",
        name="Deadline-Driven",
        description="Examens imminents",
        weights={
            "urgency": 0.50,
            "difficulty": 0.20,
            "regularity": 0.10,
            "balance": 0.10,
            "flexibility": 0.10,
        },
    ),
    "Improvement-Focused": StudyPersona(
        id="improvement_focused",
        name="Improvement-Focused",
        description="Notions les moins maîtrisées",
        weights={
            "urgency": 0.20,
            "difficulty": 0.50,
            "regularity": 0.10,
            "balance": 0.10,
            "flexibility": 0.10,
        },
    ),
    "Structured": StudyPersona(
        id="structured",
        name="Structured",
        description="Horaires fixes et réguliers",
        weights={
            "urgency": 0.20,
            "difficulty": 0.15,
            "regularity": 0.40,
            "balance": 0.15,
            "flexibility": 0.10,
        },
    ),
}


def _make_prefs(**overrides) -> StudentPreferences:
    defaults = {
        "selected_modules": ["BAYES", "IA"],
        "start_date": date(2026, 12, 2),
        "end_date": date(2026, 12, 5),
        "max_daily_hours": 3.0,
        "earliest_time": time(8, 0),
        "latest_time": time(20, 0),
        "session_duration": 60,
        "allow_weekend": True,
        "mastery_levels": {"BAYES": 3, "IA": 3},
    }
    defaults.update(overrides)
    return StudentPreferences(**defaults)


def _make_task(task_id: str, module_id: str = "BAYES", duration: int = 60) -> RevisionTask:
    return RevisionTask(
        id=task_id,
        module_id=module_id,
        title=f"Tâche {task_id}",
        objective=f"Objectif {task_id}",
        estimated_duration=duration,
        priority=0.8,
    )


def _make_session(
    session_id: str,
    task_id: str,
    module_id: str,
    start: datetime,
    end: datetime,
) -> StudySession:
    return StudySession(
        id=session_id,
        task_id=task_id,
        module_id=module_id,
        objective=f"Objectif {task_id}",
        start=start,
        end=end,
    )


def test_empty_schedule_scores_zero():
    """Un planning vide ne doit jamais être favorisé."""
    prefs = _make_prefs()
    tasks = [_make_task("t1", "BAYES")]

    score, details = score_schedule(
        sessions=[],
        all_tasks=tasks,
        persona=PERSONAS["Balanced"],
        preferences=prefs,
        exams=[],
    )

    assert score == 0.0
    assert details["coverage"] == 0.0


def test_higher_coverage_yields_higher_score():
    """Couvrir 100 % des tâches obtient un meilleur score que 50 %."""
    prefs = _make_prefs()
    tasks = [_make_task("t1", "BAYES", 60), _make_task("t2", "BAYES", 60)]

    s1 = _make_session(
        "s1", "t1", "BAYES",
        datetime(2026, 12, 2, 9, 0, tzinfo=TZ),
        datetime(2026, 12, 2, 10, 0, tzinfo=TZ),
    )
    s2 = _make_session(
        "s2", "t2", "BAYES",
        datetime(2026, 12, 3, 9, 0, tzinfo=TZ),
        datetime(2026, 12, 3, 10, 0, tzinfo=TZ),
    )

    partial_score, partial_details = score_schedule([s1], tasks, PERSONAS["Balanced"], prefs, [])
    full_score, full_details = score_schedule([s1, s2], tasks, PERSONAS["Balanced"], prefs, [])

    assert partial_details["coverage"] == 0.5
    assert full_details["coverage"] == 1.0
    assert full_score > partial_score


def test_urgency_favors_earlier_session_before_exam():
    """Placer une séance tôt avant l'examen augmente U(P) et le score Deadline-Driven."""
    prefs = _make_prefs()
    exam = Exam(module_id="BAYES", start=datetime(2026, 12, 5, 14, 0, tzinfo=TZ))
    tasks = [_make_task("t1", "BAYES", 60)]

    early = _make_session(
        "s_early", "t1", "BAYES",
        datetime(2026, 12, 2, 9, 0, tzinfo=TZ),
        datetime(2026, 12, 2, 10, 0, tzinfo=TZ),
    )
    late = _make_session(
        "s_late", "t1", "BAYES",
        datetime(2026, 12, 5, 10, 0, tzinfo=TZ),
        datetime(2026, 12, 5, 11, 0, tzinfo=TZ),
    )

    early_score, early_details = score_schedule([early], tasks, PERSONAS["Deadline-Driven"], prefs, [exam])
    late_score, late_details = score_schedule([late], tasks, PERSONAS["Deadline-Driven"], prefs, [exam])

    assert early_details["urgency"] > late_details["urgency"]
    assert early_score > late_score


def test_difficulty_favors_low_mastery_module():
    """Réviser un module peu maîtrisé (1/5) score mieux que 5/5 sous Improvement-Focused."""
    prefs = _make_prefs(mastery_levels={"BAYES": 1, "IA": 5})
    tasks = [_make_task("t1", "BAYES", 60), _make_task("t2", "IA", 60)]

    weak_session = _make_session(
        "s_weak", "t1", "BAYES",
        datetime(2026, 12, 2, 9, 0, tzinfo=TZ),
        datetime(2026, 12, 2, 10, 0, tzinfo=TZ),
    )
    strong_session = _make_session(
        "s_strong", "t2", "IA",
        datetime(2026, 12, 2, 9, 0, tzinfo=TZ),
        datetime(2026, 12, 2, 10, 0, tzinfo=TZ),
    )

    weak_score, weak_details = score_schedule(
        [weak_session], tasks, PERSONAS["Improvement-Focused"], prefs, []
    )
    strong_score, strong_details = score_schedule(
        [strong_session], tasks, PERSONAS["Improvement-Focused"], prefs, []
    )

    assert weak_details["difficulty"] > strong_details["difficulty"]
    assert weak_score > strong_score


def test_balance_favors_even_module_distribution():
    """Répartir le temps entre les modules sélectionnés score mieux sous Balanced."""
    prefs = _make_prefs()
    tasks = [_make_task("t1", "BAYES", 60), _make_task("t2", "IA", 60)]

    balanced_sessions = [
        _make_session(
            "s1", "t1", "BAYES",
            datetime(2026, 12, 2, 9, 0, tzinfo=TZ),
            datetime(2026, 12, 2, 10, 0, tzinfo=TZ),
        ),
        _make_session(
            "s2", "t2", "IA",
            datetime(2026, 12, 3, 9, 0, tzinfo=TZ),
            datetime(2026, 12, 3, 10, 0, tzinfo=TZ),
        ),
    ]
    unbalanced_sessions = [
        _make_session(
            "s1", "t1", "BAYES",
            datetime(2026, 12, 2, 9, 0, tzinfo=TZ),
            datetime(2026, 12, 2, 10, 0, tzinfo=TZ),
        ),
        _make_session(
            "s2", "t2", "BAYES",
            datetime(2026, 12, 3, 9, 0, tzinfo=TZ),
            datetime(2026, 12, 3, 10, 0, tzinfo=TZ),
        ),
    ]

    bal_score, bal_details = score_schedule(balanced_sessions, tasks, PERSONAS["Balanced"], prefs, [])
    unbal_score, unbal_details = score_schedule(unbalanced_sessions, tasks, PERSONAS["Balanced"], prefs, [])

    assert bal_details["balance"] > unbal_details["balance"]
    assert bal_score > unbal_score


def test_regularity_favors_ideal_duration_and_even_daily_load():
    """Des séances de durée idéale réparties régulièrement scorent mieux sous Structured."""
    prefs = _make_prefs(session_duration=60)
    tasks = [_make_task("t1", "BAYES", 60), _make_task("t2", "BAYES", 60)]

    regular_sessions = [
        _make_session(
            "s1", "t1", "BAYES",
            datetime(2026, 12, 2, 9, 0, tzinfo=TZ),
            datetime(2026, 12, 2, 10, 0, tzinfo=TZ),
        ),
        _make_session(
            "s2", "t2", "BAYES",
            datetime(2026, 12, 3, 9, 0, tzinfo=TZ),
            datetime(2026, 12, 3, 10, 0, tzinfo=TZ),
        ),
    ]
    irregular_sessions = [
        _make_session(
            "s1", "t1", "BAYES",
            datetime(2026, 12, 2, 9, 0, tzinfo=TZ),
            datetime(2026, 12, 2, 9, 30, tzinfo=TZ),  # 30 min
        ),
        _make_session(
            "s2", "t2", "BAYES",
            datetime(2026, 12, 3, 9, 0, tzinfo=TZ),
            datetime(2026, 12, 3, 10, 30, tzinfo=TZ),  # 90 min
        ),
    ]

    reg_score, reg_details = score_schedule(regular_sessions, tasks, PERSONAS["Structured"], prefs, [])
    irreg_score, irreg_details = score_schedule(irregular_sessions, tasks, PERSONAS["Structured"], prefs, [])

    assert reg_details["regularity"] > irreg_details["regularity"]
    assert reg_score > irreg_score


def test_scores_and_subscores_stay_within_bounds():
    """Le score global et tous les sous-scores restent strictement dans [0, 1]."""
    prefs = _make_prefs()
    tasks = [_make_task("t1", "BAYES", 60)]
    slots = [
        AvailableSlot(
            start=datetime(2026, 12, 2, 8, 0, tzinfo=TZ),
            end=datetime(2026, 12, 2, 12, 0, tzinfo=TZ),
        )
    ]
    sessions = [
        _make_session(
            "s1", "t1", "BAYES",
            datetime(2026, 12, 2, 9, 0, tzinfo=TZ),
            datetime(2026, 12, 2, 10, 0, tzinfo=TZ),
        )
    ]

    score, details = score_schedule(
        sessions=sessions,
        all_tasks=tasks,
        persona=PERSONAS["Balanced"],
        preferences=prefs,
        exams=[],
        available_slots=slots,
    )

    assert 0.0 <= score <= 1.0
    assert all(0.0 <= value <= 1.0 for value in details.values())
