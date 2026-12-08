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
        "selected_subjects": ["BAYES", "IA"],
        "difficult_subjects": [],
        "start_date": date(2026, 12, 2),
        "end_date": date(2026, 12, 5),
        "max_daily_hours": 3.0,
        "earliest_time": time(8, 0),
        "latest_time": time(20, 0),
        "session_duration": 60,
        "allow_weekend": True,
    }
    defaults.update(overrides)
    return StudentPreferences(**defaults)


def _make_task(task_id: str, subject_id: str = "BAYES", duration: int = 60) -> RevisionTask:
    return RevisionTask(
        id=task_id,
        subject_id=subject_id,
        title=f"Tâche {task_id}",
        objective=f"Objectif {task_id}",
        estimated_duration=duration,
        priority=0.8,
    )


def _make_session(
    session_id: str,
    task_id: str,
    subject_id: str,
    start: datetime,
    end: datetime,
) -> StudySession:
    return StudySession(
        id=session_id,
        task_id=task_id,
        subject_id=subject_id,
        objective=f"Objectif {task_id}",
        start=start,
        end=end,
    )


def test_empty_schedule_scores_zero():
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


def test_urgency_favors_session_close_to_exam():
    """« Je préfère travailler au plus proche d'un examen » = 5 : plus la séance est
    proche de l'examen (tout en restant avant), meilleur est le sous-score d'urgence."""
    prefs = _make_prefs(habits={"urgency": 5})
    exam = Exam(subject_ids=["BAYES"], start=datetime(2026, 12, 5, 14, 0, tzinfo=TZ))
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

    assert late_details["urgency"] > early_details["urgency"]
    assert late_score > early_score


def test_difficulty_favors_difficult_subject():
    prefs = _make_prefs(difficult_subjects=["BAYES"])
    tasks = [_make_task("t1", "BAYES", 60), _make_task("t2", "IA", 60)]

    difficult_session = _make_session(
        "s_diff", "t1", "BAYES",
        datetime(2026, 12, 2, 9, 0, tzinfo=TZ),
        datetime(2026, 12, 2, 10, 0, tzinfo=TZ),
    )
    normal_session = _make_session(
        "s_norm", "t2", "IA",
        datetime(2026, 12, 2, 9, 0, tzinfo=TZ),
        datetime(2026, 12, 2, 10, 0, tzinfo=TZ),
    )

    diff_score, diff_details = score_schedule(
        [difficult_session], tasks, PERSONAS["Improvement-Focused"], prefs, []
    )
    norm_score, norm_details = score_schedule(
        [normal_session], tasks, PERSONAS["Improvement-Focused"], prefs, []
    )

    assert diff_details["difficulty"] > norm_details["difficulty"]
    assert diff_score > norm_score


def test_balance_favors_even_subject_distribution():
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
            datetime(2026, 12, 2, 9, 30, tzinfo=TZ),
        ),
        _make_session(
            "s2", "t2", "BAYES",
            datetime(2026, 12, 3, 9, 0, tzinfo=TZ),
            datetime(2026, 12, 3, 10, 30, tzinfo=TZ),
        ),
    ]

    reg_score, reg_details = score_schedule(regular_sessions, tasks, PERSONAS["Structured"], prefs, [])
    irreg_score, irreg_details = score_schedule(irregular_sessions, tasks, PERSONAS["Structured"], prefs, [])

    assert reg_details["regularity"] > irreg_details["regularity"]
    assert reg_score > irreg_score


def test_scores_and_subscores_stay_within_bounds():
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

def test_preferred_periods_bonus_favors_afternoon_and_stays_bounded():
    """À charge égale, un planning l'après-midi score mieux quand preferred_periods=['afternoon']."""
    prefs = _make_prefs(preferred_periods=["afternoon"])
    tasks = [_make_task("t1", "BAYES", 60)]

    morning_session = _make_session(
        "s_morning", "t1", "BAYES",
        datetime(2026, 12, 2, 9, 0, tzinfo=TZ),
        datetime(2026, 12, 2, 10, 0, tzinfo=TZ),
    )
    afternoon_session = _make_session(
        "s_afternoon", "t1", "BAYES",
        datetime(2026, 12, 2, 14, 0, tzinfo=TZ),
        datetime(2026, 12, 2, 15, 0, tzinfo=TZ),
    )

    morning_score, morning_details = score_schedule(
        [morning_session], tasks, PERSONAS["Balanced"], prefs, []
    )
    afternoon_score, afternoon_details = score_schedule(
        [afternoon_session], tasks, PERSONAS["Balanced"], prefs, []
    )

    assert afternoon_details["preferred_share"] == 1.0
    assert morning_details["preferred_share"] == 0.0
    assert afternoon_score > morning_score
    assert 0.0 <= afternoon_score <= 1.0


def _urgency_pair(answer):
    prefs = _make_prefs(habits={"urgency": answer})
    exam = Exam(subject_ids=["BAYES"], start=datetime(2026, 12, 5, 14, 0, tzinfo=TZ))
    tasks = [_make_task("t1", "BAYES", 60)]
    early = _make_session("e", "t1", "BAYES", datetime(2026, 12, 2, 9, 0, tzinfo=TZ), datetime(2026, 12, 2, 10, 0, tzinfo=TZ))
    late = _make_session("l", "t1", "BAYES", datetime(2026, 12, 5, 10, 0, tzinfo=TZ), datetime(2026, 12, 5, 11, 0, tzinfo=TZ))
    _, d_early = score_schedule([early], tasks, PERSONAS["Deadline-Driven"], prefs, [exam])
    _, d_late = score_schedule([late], tasks, PERSONAS["Deadline-Driven"], prefs, [exam])
    return d_early["urgency"], d_late["urgency"]


def test_urgency_answer_1_favors_anticipation():
    early, late = _urgency_pair(1)
    assert early > late


def test_urgency_answer_3_is_neutral():
    early, late = _urgency_pair(3)
    assert early == late == 0.5
