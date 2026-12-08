from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from time import monotonic
from typing import Literal
from zoneinfo import ZoneInfo

from src.planning.constraints import (
    MIN_BREAK,
    build_exams_by_subject,
    can_place_session,
    validate_schedule,
)
from src.planning.scoring import score_schedule
from src.schemas import (
    PERIOD_HOURS,
    AvailableSlot,
    Exam,
    RevisionTask,
    StudentPreferences,
    StudyPersona,
    StudySchedule,
    StudySession,
)

TZ = ZoneInfo("Europe/Paris")
StrategyName = Literal["deadline_first", "balanced", "weakness_first"]
STRATEGIES: tuple[StrategyName, ...] = ("deadline_first", "balanced", "weakness_first")


@dataclass
class ToTNode:
    """Représente un état partiel de planning dans l'arbre Tree of Thoughts."""

    node_id: str
    parent_id: str | None
    strategy: StrategyName
    depth: int
    sessions: list[StudySession]
    remaining_task_ids: list[str]
    unscheduled_task_ids: list[str] = field(default_factory=list)
    score: float = 0.0
    sub_scores: dict[str, float] = field(default_factory=dict)
    pruned: bool = False
    prune_reason: str | None = None


def _norm(dt: datetime) -> datetime:
    return dt.replace(tzinfo=TZ) if dt.tzinfo is None else dt.astimezone(TZ)

def _in_preferred_period(session: StudySession, periods: list[str]) -> bool:
    start = _norm(session.start).time()
    return any(PERIOD_HOURS[p][0] <= start < PERIOD_HOURS[p][1] for p in periods)

def _subtract_sessions_from_slots(
    slots: list[AvailableSlot],
    sessions: list[StudySession],
) -> list[tuple[datetime, datetime]]:
    """Retourne les sous-intervalles encore libres dans `slots` après placement de `sessions`."""
    occupied = sorted(
        ((_norm(s.start), _norm(s.end)) for s in sessions),
        key=lambda x: x[0],
    )
    free_intervals: list[tuple[datetime, datetime]] = []

    for slot in slots:
        cursor = _norm(slot.start)
        slot_end = _norm(slot.end)
        for occ_start, occ_end in occupied:
            if occ_end <= cursor:
                continue
            if occ_start >= slot_end:
                break
            if occ_start > cursor:
                free_intervals.append((cursor, min(occ_start, slot_end)))
            cursor = max(cursor, occ_end)
        if cursor < slot_end:
            free_intervals.append((cursor, slot_end))

    return free_intervals


class TreeOfThoughtsPlanner:
    """Moteur Tree of Thoughts (beam search borné) pour générer le meilleur planning faisable."""

    def __init__(
        self,
        beam_width: int = 3,
        max_depth: int = 30,
        max_seconds: float = 5.0,
        max_candidates_per_task: int = 4,
    ) -> None:
        self.beam_width = beam_width
        self.max_depth = max_depth
        self.max_seconds = max_seconds
        self.max_candidates_per_task = max_candidates_per_task
        self._node_counter = 0

    def _next_id(self, prefix: str) -> str:
        self._node_counter += 1
        return f"{prefix}_{self._node_counter}"

    def order_tasks(
        self,
        tasks: list[RevisionTask],
        strategy: StrategyName,
        difficult_subjects: list[str],
    ) -> list[RevisionTask]:
        """Ordonne les tâches selon la stratégie de la branche."""
        far_future = datetime(2099, 12, 31, 23, 59, tzinfo=TZ)
        difficult_set = set(difficult_subjects)

        if strategy == "deadline_first":
            return sorted(
                tasks,
                key=lambda t: (_norm(t.deadline) if t.deadline else far_future, -t.priority),
            )

        if strategy == "weakness_first":
            return sorted(
                tasks,
                key=lambda t: (
                    0 if t.subject_id in difficult_set else 1,
                    _norm(t.deadline) if t.deadline else far_future,
                    -t.priority,
                ),
            )

        # strategy == "balanced" : round-robin entre les matières
        by_subject: dict[str, list[RevisionTask]] = defaultdict(list)
        for task in sorted(
            tasks,
            key=lambda t: (_norm(t.deadline) if t.deadline else far_future, -t.priority),
        ):
            by_subject[task.subject_id].append(task)

        ordered: list[RevisionTask] = []
        subject_ids = sorted(by_subject.keys())
        while any(by_subject[sid] for sid in subject_ids):
            for sid in subject_ids:
                if by_subject[sid]:
                    ordered.append(by_subject[sid].pop(0))
        return ordered

    def _find_candidate_placements(
        self,
        task: RevisionTask,
        existing_sessions: list[StudySession],
        slots: list[AvailableSlot],
        busy_intervals: list[tuple[datetime, datetime]],
        preferences: StudentPreferences,
        exams_by_subject: dict[str, datetime],
    ) -> list[StudySession]:
        """Propose jusqu'à `max_candidates_per_task` placements valides et variés pour une tâche."""
        free_intervals = _subtract_sessions_from_slots(slots, existing_sessions)
        duration = timedelta(minutes=task.estimated_duration)

        daily_load: dict = defaultdict(int)
        subjects_per_day: dict = defaultdict(set)
        for s in existing_sessions:
            day = _norm(s.start).date()
            daily_load[day] += int((_norm(s.end) - _norm(s.start)).total_seconds() // 60)
            subjects_per_day[day].add(s.subject_id)

        valid_candidates: list[StudySession] = []
        for free_start, free_end in free_intervals:
            if (free_end - free_start) < duration:
                continue

            # Départs à tester dans cet intervalle libre : au plus tôt et au plus tard
            # (avec ou sans la pause de MIN_BREAK : can_place_session tranche),
            # plus le début des plages préférées si renseignées
            candidate_starts: list[datetime] = []
            for start_dt in (free_start, free_start + MIN_BREAK,
                             free_end - duration, free_end - MIN_BREAK - duration):
                if free_start <= start_dt and start_dt + duration <= free_end and start_dt not in candidate_starts:
                    candidate_starts.append(start_dt)
            if preferences.preferred_periods:
                for period in preferences.preferred_periods:
                    p_start_time, p_end_time = PERIOD_HOURS[period]
                    p_start = datetime.combine(free_start.date(), p_start_time, tzinfo=TZ)
                    p_end = datetime.combine(free_start.date(), p_end_time, tzinfo=TZ)
                    for eff_start in (max(free_start, p_start), max(free_start + MIN_BREAK, p_start)):
                        if (
                            eff_start < p_end
                            and eff_start + duration <= free_end
                            and eff_start not in candidate_starts
                        ):
                            candidate_starts.append(eff_start)

            for start_dt in candidate_starts:
                cand = StudySession(
                    id=self._next_id("sess"),
                    task_id=task.id,
                    subject_id=task.subject_id,
                    document_id=task.document_id,
                    objective=task.objective,
                    start=start_dt,
                    end=start_dt + duration,
                )
                ok, _ = can_place_session(
                    cand, existing_sessions, busy_intervals, preferences, exams_by_subject
                )
                if ok:
                    valid_candidates.append(cand)

        if not valid_candidates:
            return []

        # Préférence mix_subjects=False : privilégier les jours vides ou dédiés à la même matière
        if not preferences.mix_subjects:
            unmixed_candidates = [
                c
                for c in valid_candidates
                if not subjects_per_day[c.start.date()]
                or subjects_per_day[c.start.date()] == {task.subject_id}
            ]
            candidate_pool = unmixed_candidates if unmixed_candidates else valid_candidates
        else:
            candidate_pool = valid_candidates

        # Préférence douce preferred_periods : placer en tête les créneaux dans les moments préférés
        if preferences.preferred_periods:
            candidate_pool = sorted(
                candidate_pool,
                key=lambda c: not _in_preferred_period(c, preferences.preferred_periods),
            )

        chosen: list[StudySession] = []
        seen_starts: set[datetime] = set()

        def _add_if_new(session: StudySession) -> None:
            if session.start not in seen_starts and len(chosen) < self.max_candidates_per_task:
                seen_starts.add(session.start)
                chosen.append(session)

        # 1. Au plus tôt (dans l'ordre de candidate_pool, donc période préférée d'abord)
        _add_if_new(candidate_pool[0])

        # 2. Jour le moins chargé (en préservant l'ordre de candidate_pool en cas d'égalité)
        _, least_loaded = min(
            enumerate(candidate_pool),
            key=lambda item: (daily_load[item[1].start.date()], item[0]),
        )
        _add_if_new(least_loaded)

        # 3. Heuristique adaptée à mix_subjects
        if preferences.mix_subjects:
            preferred_days = [
                c for c in candidate_pool if task.subject_id not in subjects_per_day[c.start.date()]
            ]
        else:
            preferred_days = [
                c for c in candidate_pool if subjects_per_day[c.start.date()] == {task.subject_id}
            ]

        if preferred_days:
            _add_if_new(preferred_days[0])
        elif len(candidate_pool) > 1:
            _add_if_new(candidate_pool[-1])

        # 4. Au plus tard avant l'examen de la matière (urgence : réviser au plus près
        #    de l'examen). Le score, pondéré par le persona, départage les branches.
        if task.subject_id in exams_by_subject:
            _add_if_new(max(candidate_pool, key=lambda c: c.start))

        return chosen

    def expand_node(
        self,
        node: ToTNode,
        tasks_by_id: dict[str, RevisionTask],
        slots: list[AvailableSlot],
        busy_intervals: list[tuple[datetime, datetime]],
        preferences: StudentPreferences,
        exams_by_subject: dict[str, datetime],
    ) -> list[ToTNode]:
        """Étend un nœud en tentant de placer la prochaine tâche de sa file."""
        if not node.remaining_task_ids:
            return [node]

        next_task_id = node.remaining_task_ids[0]
        rest_ids = node.remaining_task_ids[1:]
        task = tasks_by_id[next_task_id]

        placements = self._find_candidate_placements(
            task=task,
            existing_sessions=node.sessions,
            slots=slots,
            busy_intervals=busy_intervals,
            preferences=preferences,
            exams_by_subject=exams_by_subject,
        )

        if not placements:
            return [
                ToTNode(
                    node_id=self._next_id("node"),
                    parent_id=node.node_id,
                    strategy=node.strategy,
                    depth=node.depth + 1,
                    sessions=list(node.sessions),
                    remaining_task_ids=rest_ids,
                    unscheduled_task_ids=[*node.unscheduled_task_ids, task.id],
                )
            ]

        return [
            ToTNode(
                node_id=self._next_id("node"),
                parent_id=node.node_id,
                strategy=node.strategy,
                depth=node.depth + 1,
                sessions=[*node.sessions, session],
                remaining_task_ids=rest_ids,
                unscheduled_task_ids=list(node.unscheduled_task_ids),
            )
            for session in placements
        ]

    def search(
        self,
        student_id: str,
        tasks: list[RevisionTask],
        slots: list[AvailableSlot],
        persona: StudyPersona,
        preferences: StudentPreferences,
        exams: list[Exam],
        busy_intervals: list[tuple[datetime, datetime]],
        fixed_sessions: list[StudySession] | None = None,
    ) -> tuple[StudySchedule, list[ToTNode]]:
        """Exécute le beam search ToT et retourne (meilleur StudySchedule, trace des nœuds)."""
        self._node_counter = 0
        start_time = monotonic()
        tasks_by_id = {t.id: t for t in tasks}
        exams_by_subject = build_exams_by_subject(exams)
        base_sessions = list(fixed_sessions or [])

        active_nodes: list[ToTNode] = []
        all_nodes: list[ToTNode] = []
        for strategy in STRATEGIES:
            ordered = self.order_tasks(tasks, strategy, preferences.difficult_subjects)
            root = ToTNode(
                node_id=self._next_id("root"),
                parent_id=None,
                strategy=strategy,
                depth=0,
                sessions=list(base_sessions),
                remaining_task_ids=[t.id for t in ordered],
            )
            active_nodes.append(root)
            all_nodes.append(root)

        depth = 0
        while (
            active_nodes
            and any(n.remaining_task_ids for n in active_nodes)
            and depth < self.max_depth
            and (monotonic() - start_time) < self.max_seconds
        ):
            next_level: list[ToTNode] = []
            for node in active_nodes:
                children = self.expand_node(
                    node=node,
                    tasks_by_id=tasks_by_id,
                    slots=slots,
                    busy_intervals=busy_intervals,
                    preferences=preferences,
                    exams_by_subject=exams_by_subject,
                )
                for child in children:
                    child.score, child.sub_scores = score_schedule(
                        sessions=child.sessions,
                        all_tasks=tasks,
                        persona=persona,
                        preferences=preferences,
                        exams=exams,
                        available_slots=slots,
                    )
                next_level.extend(children)

            next_level.sort(key=lambda n: (n.score, len(n.sessions)), reverse=True)

            kept = next_level[: self.beam_width]
            for p_node in next_level[self.beam_width :]:
                p_node.pruned = True
                p_node.prune_reason = "Élagué par beam search (score inférieur)"

            all_nodes.extend(next_level)
            active_nodes = kept
            depth += 1

        best_node = max(active_nodes, key=lambda n: (n.score, len(n.sessions)))
        sorted_sessions = sorted(best_node.sessions, key=lambda s: _norm(s.start))
        unscheduled = [*best_node.unscheduled_task_ids, *best_node.remaining_task_ids]
        report = validate_schedule(sorted_sessions, busy_intervals, preferences, exams)

        best_schedule = StudySchedule(
            student_id=student_id,
            sessions=sorted_sessions,
            score=best_node.score,
            unscheduled_tasks=unscheduled,
            validation=report,
            approved=False,
        )
        return best_schedule, all_nodes


def summarize_tot_trace(nodes: list[ToTNode]) -> dict:
    """Produit un résumé léger de l'exploration ToT (utile pour Streamlit et les logs)."""
    by_strategy: dict[str, dict] = {}
    for strategy in STRATEGIES:
        strat_nodes = [n for n in nodes if n.strategy == strategy and n.depth > 0]
        by_strategy[strategy] = {
            "explored": len(strat_nodes),
            "pruned": sum(1 for n in strat_nodes if n.pruned),
            "best_score": max((n.score for n in strat_nodes), default=0.0),
        }
    return {
        "total_nodes": len(nodes),
        "total_pruned": sum(1 for n in nodes if n.pruned),
        "strategies": by_strategy,
    }


def generate_candidates(
    student_id: str,
    tasks: list[RevisionTask],
    slots: list[AvailableSlot],
    persona: StudyPersona,
    preferences: StudentPreferences,
    exams: list[Exam],
    busy_intervals: list[tuple[datetime, datetime]],
    fixed_sessions: list[StudySession] | None = None,
) -> tuple[list[StudySchedule], list[ToTNode]]:
    """Génère le meilleur planning via ToT et retourne (candidats, trace complète)."""
    planner = TreeOfThoughtsPlanner()
    best_schedule, all_nodes = planner.search(
        student_id=student_id,
        tasks=tasks,
        slots=slots,
        persona=persona,
        preferences=preferences,
        exams=exams,
        busy_intervals=busy_intervals,
        fixed_sessions=fixed_sessions,
    )
    return [best_schedule], all_nodes


def select_best_schedule(candidates: list[StudySchedule]) -> StudySchedule:
    """Sélectionne le meilleur planning valide parmi les candidats."""
    valid = [c for c in candidates if c.validation.is_valid]
    pool = valid if valid else candidates
    return max(pool, key=lambda c: (c.score, len(c.sessions)))