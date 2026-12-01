"""Scoring — implementation pending."""
from collections import defaultdict
from datetime import datetime
from statistics import pstdev
from zoneinfo import ZoneInfo

from src.schemas import (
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


def _get_weight(weights: dict[str, float], *keys: str, default: float = 0.2) -> float:
    """Supporte les clés FR ('Urgence') ou EN ('urgency') du profiles.json."""
    lowered = {k.lower(): v for k, v in weights.items()}
    for key in keys:
        if key.lower() in lowered:
            return lowered[key.lower()]
    return default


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
        }

    # 0. Taux de couverture (en minutes planifiées / minutes totales demandées)
    total_required_min = sum(t.estimated_duration for t in all_tasks)
    scheduled_min = sum(
        int((_norm(s.end) - _norm(s.start)).total_seconds() // 60) for s in sessions
    )
    coverage = min(1.0, scheduled_min / max(1, total_required_min))

    # 1. Urgence U(P) : récompense les séances placées tôt par rapport à l'examen
    exams_by_module = {e.module_id: _norm(e.start) for e in exams}
    period_start = datetime.combine(preferences.start_date, preferences.earliest_time, tzinfo=TZ)
    urgency_scores: list[float] = []
    for s in sessions:
        exam_dt = exams_by_module.get(s.module_id)
        if exam_dt and exam_dt > period_start:
            total_span = (exam_dt - period_start).total_seconds()
            remaining = max(0.0, (exam_dt - _norm(s.end)).total_seconds())
            urgency_scores.append(min(1.0, remaining / total_span))
        else:
            urgency_scores.append(0.5)
    u_score = sum(urgency_scores) / len(urgency_scores)

    # 2. Difficulté D(P) : favorise les modules à faible niveau de maîtrise (1 à 5)
    difficulty_scores: list[float] = []
    for s in sessions:
        mastery = preferences.mastery_levels.get(s.module_id, 3)
        weakness = (6 - max(1, min(5, mastery))) / 5.0  # maîtrise 1 -> 1.0, maîtrise 5 -> 0.2
        difficulty_scores.append(weakness)
    d_score = sum(difficulty_scores) / len(difficulty_scores)

    # 3. Régularité R(P) : respect de session_duration + faible variance de charge quotidienne
    duration_matches = [
        1.0
        - min(
            1.0,
            abs(((_norm(s.end) - _norm(s.start)).total_seconds() / 60) - preferences.session_duration)
            / max(1, preferences.session_duration),
        )
        for s in sessions
    ]
    daily_loads: dict = defaultdict(float)
    for s in sessions:
        daily_loads[_norm(s.start).date()] += (_norm(s.end) - _norm(s.start)).total_seconds() / 60
    loads = list(daily_loads.values())
    max_daily_min = preferences.max_daily_hours * 60
    spread_penalty = (pstdev(loads) / max(1.0, max_daily_min)) if len(loads) > 1 else 0.0
    r_score = max(0.0, 0.5 * (sum(duration_matches) / len(duration_matches)) + 0.5 * (1.0 - min(1.0, spread_penalty)))

    # 4. Équilibre B(P) : répartition homogène entre les modules sélectionnés
    module_minutes: dict[str, float] = defaultdict(float)
    for s in sessions:
        module_minutes[s.module_id] += (_norm(s.end) - _norm(s.start)).total_seconds() / 60
    n_modules = max(1, len(preferences.selected_modules))
    ideal_share = 1.0 / n_modules
    total_sched = max(1.0, sum(module_minutes.values()))
    imbalance = sum(
        abs((module_minutes.get(m, 0.0) / total_sched) - ideal_share)
        for m in preferences.selected_modules
    )
    b_score = max(0.0, 1.0 - 0.5 * imbalance)

    # 5. Flexibilité F(P) : marge libre conservée sur la capacité disponible
    if available_slots:
        total_free_min = sum(
            int((_norm(slot.end) - _norm(slot.start)).total_seconds() // 60)
            for slot in available_slots
        )
        free_ratio = max(0.0, (total_free_min - scheduled_min) / max(1, total_free_min))
        f_score = min(1.0, 0.4 + 0.6 * free_ratio)
    else:
        f_score = 0.7

    w = persona.weights
    wu = _get_weight(w, "Urgence", "urgency", default=0.20)
    wd = _get_weight(w, "Difficulté", "difficulty", default=0.20)
    wr = _get_weight(w, "Régularité", "regularity", default=0.20)
    wb = _get_weight(w, "Équilibre", "balance", default=0.20)
    wf = _get_weight(w, "Flexibilité", "flexibility", default=0.20)
    w_sum = max(1e-6, wu + wd + wr + wb + wf)

    weighted_quality = (wu * u_score + wd * d_score + wr * r_score + wb * b_score + wf * f_score) / w_sum
    # Combinaison avec la couverture (70 % couverture, 30 % qualité pondérée, ou produit pondéré)
    final_score = round(coverage * (0.35 + 0.65 * weighted_quality), 4)

    details = {
        "coverage": round(coverage, 4),
        "urgency": round(u_score, 4),
        "difficulty": round(d_score, 4),
        "regularity": round(r_score, 4),
        "balance": round(b_score, 4),
        "flexibility": round(f_score, 4),
    }
    return final_score, details