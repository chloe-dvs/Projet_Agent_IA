from collections import defaultdict
from datetime import datetime
from statistics import pstdev
from zoneinfo import ZoneInfo

from src.schemas import (
    PERIOD_HOURS,
    AvailableSlot,
    Exam,
    RevisionTask,
    StudentPreferences,
    StudyPersona,
    StudySession,
)

TZ = ZoneInfo("Europe/Paris")


def _norm(dt: datetime) -> datetime:
    return dt.replace(tzinfo=TZ) if dt.tzinfo is None else dt.astimezone(TZ)

def _in_preferred_period(session: StudySession, periods: list[str]) -> bool:
    start = _norm(session.start).time()
    return any(PERIOD_HOURS[p][0] <= start < PERIOD_HOURS[p][1] for p in periods)

def score_schedule(
    sessions: list[StudySession],
    all_tasks: list[RevisionTask],
    persona: StudyPersona,
    preferences: StudentPreferences,
    exams: list[Exam],
    available_slots: list[AvailableSlot] | None = None,
) -> tuple[float, dict[str, float]]:
    """Calcule le score global S(P) ∈ [0, 1] et le détail des sous-scores."""
    if not sessions or not all_tasks:
        return 0.0, {
            "coverage": 0.0,
            "urgency": 0.0,
            "difficulty": 0.0,
            "regularity": 0.0,
            "balance": 0.0,
            "flexibility": 0.0,
            "preferred_share": 0.0,
        }

    # 0. Taux de couverture (minutes planifiées / minutes totales demandées)
    total_required_min = sum(t.estimated_duration for t in all_tasks)
    session_durations = [
        int((_norm(s.end) - _norm(s.start)).total_seconds() // 60) for s in sessions
    ]
    scheduled_min = sum(session_durations)
    coverage = min(1.0, scheduled_min / max(1, total_required_min))

    # Indexe l'examen le plus proche par matière (Exam.subject_ids est une liste)
    exams_by_subject: dict[str, datetime] = {}
    for exam in exams:
        exam_start = _norm(exam.start)
        for sid in exam.subject_ids:
            if sid not in exams_by_subject or exam_start < exams_by_subject[sid]:
                exams_by_subject[sid] = exam_start

    # 1. Urgence U(P) : position des séances par rapport à l'examen de la matière,
    #    selon la réponse à « Je préfère travailler au plus proche d'un examen » (1–5) :
    #      5 -> récompense les séances au plus près de l'examen,
    #      1 -> récompense les séances le plus tôt possible (anticipation),
    #      3 ou pas de réponse -> neutre (0,5 pour toutes les séances).
    #    closeness = 1 juste avant l'examen, 0 au tout début de la période.
    period_start = datetime.combine(preferences.start_date, preferences.earliest_time, tzinfo=TZ)
    urgency_answer = preferences.habits.get("urgency", 3)
    direction = (urgency_answer - 3) / 2          # -1 (au plus tôt) … +1 (au plus près)
    urgency_scores: list[float] = []
    for s in sessions:
        exam_dt = exams_by_subject.get(s.subject_id)
        if exam_dt and exam_dt > period_start:
            total_span = (exam_dt - period_start).total_seconds()
            remaining = max(0.0, (exam_dt - _norm(s.end)).total_seconds())
            closeness = 1.0 - min(1.0, remaining / total_span)
            urgency_scores.append(0.5 + direction * (closeness - 0.5))
        else:
            urgency_scores.append(0.5)
    u_score = sum(urgency_scores) / len(urgency_scores)

    # 2. Difficulté D(P) : favorise le temps consacré aux matières dans difficult_subjects
    difficult_set = set(preferences.difficult_subjects)
    if not difficult_set:
        d_score = 0.5
    else:
        weighted_diff = sum(
            dur * (1.0 if s.subject_id in difficult_set else 0.2)
            for s, dur in zip(sessions, session_durations)
        )
        d_score = weighted_diff / max(1, scheduled_min)

    # 3. Régularité R(P) : respect de session_duration + faible variance de charge quotidienne
    duration_matches = [
        1.0
        - min(
            1.0,
            abs(dur - preferences.session_duration) / max(1, preferences.session_duration),
        )
        for dur in session_durations
    ]
    daily_loads: dict = defaultdict(float)
    for s, dur in zip(sessions, session_durations):
        daily_loads[_norm(s.start).date()] += dur
    loads = list(daily_loads.values())
    max_daily_min = preferences.max_daily_hours * 60
    spread_penalty = (pstdev(loads) / max(1.0, max_daily_min)) if len(loads) > 1 else 0.0
    r_score = max(
        0.0,
        0.5 * (sum(duration_matches) / len(duration_matches))
        + 0.5 * (1.0 - min(1.0, spread_penalty)),
    )

    # 4. Équilibre B(P) : répartition homogène entre les matières sélectionnées
    subject_minutes: dict[str, float] = defaultdict(float)
    for s, dur in zip(sessions, session_durations):
        subject_minutes[s.subject_id] += dur
    n_subjects = max(1, len(preferences.selected_subjects))
    ideal_share = 1.0 / n_subjects
    total_sched = max(1.0, sum(subject_minutes.values()))
    imbalance = sum(
        abs((subject_minutes.get(sid, 0.0) / total_sched) - ideal_share)
        for sid in preferences.selected_subjects
    )
    b_score = max(0.0, 1.0 - 0.5 * imbalance)

    # 5. Flexibilité F(P) : marge libre conservée sur la capacité disponible
    if available_slots:
        total_free_min = sum(slot.minutes for slot in available_slots)
        free_ratio = max(0.0, (total_free_min - scheduled_min) / max(1, total_free_min))
        f_score = min(1.0, 0.4 + 0.6 * free_ratio)
    else:
        f_score = 0.7

    # Clés garanties par StudyPersona (PERSONA_CRITERIA, somme = 1)
    w = persona.weights
    weighted_quality = (
        w["urgency"] * u_score
        + w["difficulty"] * d_score
        + w["regularity"] * r_score
        + w["balance"] * b_score
        + w["flexibility"] * f_score
    )
    final_score = round(coverage * (0.35 + 0.65 * weighted_quality), 4)

    if not preferences.mix_subjects:
        subjects_by_day: dict = defaultdict(set)
        for s in sessions:
            subjects_by_day[_norm(s.start).date()].add(s.subject_id)
        mixed_days = sum(1 for subs in subjects_by_day.values() if len(subs) > 1)
        if mixed_days > 0:
            final_score = round(max(0.0, final_score - 0.05 * mixed_days), 4)

    preferred_share = 0.0
    
    if preferences.preferred_periods and scheduled_min > 0:
        preferred_min = sum(
            dur
            for s, dur in zip(sessions, session_durations)
            if _in_preferred_period(s, preferences.preferred_periods)
        )
        preferred_share = preferred_min / scheduled_min
        final_score = round(min(1.0, final_score + 0.05 * preferred_share), 4)

    details = {
        "coverage": round(coverage, 4),
        "urgency": round(u_score, 4),
        "difficulty": round(d_score, 4),
        "regularity": round(r_score, 4),
        "balance": round(b_score, 4),
        "flexibility": round(f_score, 4),
        "preferred_share": round(preferred_share, 4),
    }
    return final_score, details