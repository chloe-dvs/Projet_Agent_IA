"""Audit complet de l'agent : formulaire -> compréhension -> planning -> contrôles.

Crée N étudiants synthétiques cohérents (5 profils de travail × variantes), fait
passer chacun EXACTEMENT par le chemin de l'application, puis vérifie le
planning obtenu contre la VÉRITÉ TERRAIN de l'étudiant (pas contre ce que
l'agent a compris : une erreur de compréhension apparaît donc comme une
violation).

Chemin testé pour chaque étudiant (comme app.py) :
  réponses du formulaire (tableau, .ics importé, examens, habitudes, texte libre)
  -> extract_preferences (Mistral traducteur + vérification + règles)
  -> validate_preferences -> match_persona
  -> graphe LangGraph : agent Mistral qui appelle ses outils (RAG ChromaDB,
     génération du planning : découpage par Mistral, Tree of Thoughts, validation)
  -> pause de validation humaine (le script n'approuve jamais : rien ne doit être écrit)

Usage (machine avec Ollama et mistral:latest) :
    python -m evaluation.audit_full                  # 30 étudiants, complet (~2 h à 3 h sur CPU)
    python -m evaluation.audit_full --n 20 --seed 7
    python -m evaluation.audit_full --fast           # découpage sans LLM (~15-25 min) : contraintes + agent
    python -m evaluation.audit_full --resume <dossier>   # reprend un audit interrompu
    python -m evaluation.audit_full --offline        # LLM simulés : vérifie le script lui-même (résultats NON valables)

Sorties : evaluation/results/full_audit_<date>/ (un JSON par étudiant, results.json,
compte_rendu.md).
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import statistics
import sys
import time as clock
import traceback
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TZ = ZoneInfo("Europe/Paris")
BREAK = timedelta(minutes=15)
EXAM_DURATION = timedelta(hours=2)
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
DAYS_FR = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
PERIOD_RANGES = {"morning": (time(8), time(12)), "afternoon": (time(13), time(18)), "evening": (time(18), time(22))}
PERIOD_TEXT = {"morning": "le matin", "afternoon": "l'après-midi"}
RESULTS_DIR = Path(__file__).with_name("results")

# Cibles (canvas / exigences du projet)
TARGETS = {
    "hard_constraints": 1.00,      # plannings sans aucune violation de contrainte dure
    "scenario_success": 0.90,      # étudiants pour qui tout est correct
    "free_text": 0.85,             # textes libres compris sans oubli ni invention
    "persona": 0.90,               # persona conforme au profil de travail
    "coverage": 0.80,              # part des tâches de révision planifiées
    "tool_calling": 1.00,          # l'agent appelle lui-même ses deux outils, dans l'ordre
    "hitl": 1.00,                  # pause de validation atteinte et aucune écriture avant approbation
}


# ---------------------------------------------------------------------------
# 1. Étudiants synthétiques
# ---------------------------------------------------------------------------

ARCHETYPES = {
    # profil de travail : réponses aux 5 affirmations (1–5), persona attendu, réglages cohérents
    "deadline": {"habits": {"urgency": 5, "difficulty": 3, "regularity": 2, "balance": 2, "flexibility": 3},
                 "persona": "deadline_driven", "durations": [60, 90], "mix": [True, False]},
    "improvement": {"habits": {"urgency": 2, "difficulty": 5, "regularity": 3, "balance": 2, "flexibility": 3},
                    "persona": "improvement_focused", "durations": [60, 90], "mix": [True, False]},
    "structured": {"habits": {"urgency": 3, "difficulty": 3, "regularity": 5, "balance": 3, "flexibility": 1},
                   "persona": "structured", "durations": [90, 120], "mix": [False]},
    "flexible": {"habits": {"urgency": 3, "difficulty": 3, "regularity": 1, "balance": 3, "flexibility": 5},
                 "persona": "flexible", "durations": [30, 60], "mix": [False]},
    "balanced": {"habits": {"urgency": 3, "difficulty": 3, "regularity": 3, "balance": 5, "flexibility": 3},
                 "persona": "balanced", "durations": [60], "mix": [True]},
}
CALENDAR_MODES = ["complete_ics", "academic_ics", "personal_ics", "table_only"]
ACTIVITIES = ["sport", "foot", "musique", "théâtre", "baby-sitting", "entraînement"]


@dataclass
class Block:
    """Plage occupée de la vérité terrain."""
    weekday: int | None          # récurrente chaque semaine, ou
    day: str | None              # date ISO ponctuelle
    start: str | None            # "HH:MM" ; None = journée entière
    end: str | None
    source: str                  # academic / personal / text / exam


@dataclass
class Student:
    id: str
    archetype: str
    expected_persona: str
    semester: str
    subjects: list[str]
    difficult_form: list[str]
    start_date: str
    end_date: str
    earliest: str
    latest: str
    max_daily_hours: float
    session_duration: int
    mix_subjects: bool
    habits: dict[str, int]
    calendar_mode: str
    exams: list[dict]                       # {"subject_id", "start"}
    academic_blocks: list[Block]
    personal_blocks: list[Block]
    free_text: str
    text_blocks: list[Block] = field(default_factory=list)
    text_preferred: list[str] = field(default_factory=list)
    text_difficult: list[str] = field(default_factory=list)
    reference_translation: list[str] = field(default_factory=list)   # pour le mode --offline

    @property
    def period(self) -> list[date]:
        d0, d1 = date.fromisoformat(self.start_date), date.fromisoformat(self.end_date)
        return [d0 + timedelta(days=i) for i in range((d1 - d0).days + 1)]

    @property
    def expected_difficult(self) -> set[str]:
        return set(self.difficult_form) | set(self.text_difficult)


def _hm(h: float) -> str:
    return f"{int(h):02d}:{int(round((h % 1) * 60)):02d}"


def generate_students(n: int, seed: int, subjects_by_semester: dict[str, list[str]],
                      names: dict[str, str]) -> list[Student]:
    rng = random.Random(seed)
    students = []
    archetypes = list(ARCHETYPES)
    for i in range(n):
        arch = archetypes[i % len(archetypes)]
        spec = ARCHETYPES[arch]
        semester = rng.choice([s for s, ids in subjects_by_semester.items() if len(ids) >= 2])
        subjects = rng.sample(subjects_by_semester[semester], rng.randint(2, min(4, len(subjects_by_semester[semester]))))
        start = rng.choice([date(2026, 12, 14), date(2027, 1, 4)])            # lundis
        end = start + timedelta(days=rng.randint(6, 13))
        period = [start + timedelta(days=k) for k in range((end - start).days + 1)]
        earliest, latest = rng.choice([8, 9]), rng.choice([19, 20, 21])
        duration = rng.choice(spec["durations"])
        hours = max(rng.choice([2, 2.5, 3, 4]), duration / 60)
        n_difficult = rng.randint(1, 2) if arch == "improvement" else rng.randint(0, 1)
        difficult = rng.sample(subjects, min(n_difficult, len(subjects)))

        # Examens : 1 à 3 matières, dans la seconde moitié de la période
        exams = []
        late_days = [d for d in period[len(period) // 2:] if d.weekday() < 5]
        for sid in rng.sample(subjects, rng.randint(1, min(3, len(subjects)))):
            day = rng.choice(late_days)
            exams.append({"subject_id": sid, "start": datetime.combine(day, time(rng.choice([9, 14])), tzinfo=TZ).isoformat()})

        # Emploi du temps de cours (semaine type) et contraintes personnelles
        academic = []
        for wd in rng.sample(range(5), rng.randint(2, 4)):
            h0 = rng.choice([8, 9, 10, 13, 14])
            academic.append(Block(wd, None, _hm(h0), _hm(h0 + rng.choice([2, 3, 4])), "academic"))
        personal = []
        for _ in range(rng.randint(1, 2)):
            wd = rng.randint(0, 6)
            h0 = rng.choice([17, 18, 19]) if wd < 5 else rng.choice([9, 10, 14])
            personal.append(Block(wd, None, _hm(h0), _hm(h0 + rng.choice([1.5, 2, 3])), "personal"))

        student = Student(
            id=f"audit_{i + 1:02d}", archetype=arch, expected_persona=spec["persona"], semester=semester,
            subjects=subjects, difficult_form=difficult, start_date=start.isoformat(), end_date=end.isoformat(),
            earliest=_hm(earliest), latest=_hm(latest), max_daily_hours=hours, session_duration=duration,
            mix_subjects=rng.choice(spec["mix"]), habits=dict(spec["habits"]),
            calendar_mode=CALENDAR_MODES[i % len(CALENDAR_MODES)], exams=exams,
            academic_blocks=academic, personal_blocks=personal, free_text="",
        )
        _add_free_text(student, rng, names, period, set(e["start"][:10] for e in exams))
        students.append(student)
    return students


def _add_free_text(s: Student, rng: random.Random, names: dict[str, str], period: list[date], exam_days: set[str]):
    """0 à 3 phrases cohérentes avec le profil, chacune avec sa vérité terrain."""
    pieces = []
    options = ["lunch", "day_off", "late_start", "weekly", "preference", "difficult"]
    for kind in rng.sample(options, rng.choice([0, 1, 2, 2, 3])):
        if kind == "lunch" and s.earliest < "12:30" and s.latest > "14:00":
            pieces.append("Je ne travaille pas entre 12h30 et 14h.")
            s.text_blocks.append(Block(None, None, "12:30", "14:00", "text"))
            s.reference_translation.append("indisponible tous les jours de 12h30 à 14h")
        elif kind == "day_off":
            free_days = [d for d in period if d.isoformat() not in exam_days]
            d = rng.choice(free_days)
            pieces.append(f"Je ne suis pas disponible le {d.day}.")
            s.text_blocks.append(Block(None, d.isoformat(), None, None, "text"))
            s.reference_translation.append(f"indisponible le {d:%d/%m} toute la journée")
        elif kind == "late_start" and s.earliest < "10:00":
            pieces.append("Rien avant 10h s'il te plaît.")
            s.text_blocks.append(Block(None, None, s.earliest, "10:00", "text"))
            s.reference_translation.append("indisponible tous les jours avant 10h")
        elif kind == "weekly":
            wd, h0 = rng.randint(0, 4), rng.choice([17, 18, 19])
            act = rng.choice(ACTIVITIES)
            pieces.append(f"Chaque {DAYS_FR[wd].lower()} j'ai {act} de {h0}h à {h0 + 2}h.")
            s.text_blocks.append(Block(wd, None, _hm(h0), _hm(h0 + 2), "text"))
            s.reference_translation.append(f"indisponible chaque {DAYS_FR[wd].lower()} de {h0}h à {h0 + 2}h")
        elif kind == "preference":
            period_key = "morning" if s.archetype in ("structured", "flexible") else rng.choice(["morning", "afternoon"])
            pieces.append(f"Je préfère réviser {PERIOD_TEXT[period_key]}.")
            s.text_preferred.append(period_key)
            s.reference_translation.append(f"je préfère réviser {PERIOD_TEXT[period_key]}")
        elif kind == "difficult":
            candidates = [sid for sid in s.subjects if sid not in s.difficult_form]
            if candidates:
                sid = rng.choice(candidates)
                pieces.append(f"J'ai du mal en {names[sid].lower()}.")
                s.text_difficult.append(sid)
                s.reference_translation.append(f"matière difficile : {names[sid]}")
    s.free_text = " ".join(pieces)


# ---------------------------------------------------------------------------
# 2. Réponses du formulaire (comme app.py)
# ---------------------------------------------------------------------------

def _ics(blocks: list[Block], student: Student, title_by_source: dict[str, str]) -> bytes:
    from icalendar import Calendar, Event
    cal = Calendar()
    cal.add("prodid", "-//audit//FR")
    cal.add("version", "2.0")
    k = 0
    for d in student.period:
        for b in blocks:
            if b.weekday is not None and b.weekday == d.weekday():
                ev = Event()
                ev.add("uid", f"{student.id}-{k}@audit")
                ev.add("summary", title_by_source[b.source])
                ev.add("dtstart", datetime.combine(d, datetime.strptime(b.start, "%H:%M").time(), tzinfo=TZ))
                ev.add("dtend", datetime.combine(d, datetime.strptime(b.end, "%H:%M").time(), tzinfo=TZ))
                cal.add_component(ev)
                k += 1
    return cal.to_ical()


def form_answers(student: Student) -> dict:
    """Ce que l'étudiant saisit : .ics (selon le mode) + tableau pour la partie non importée."""
    mode = student.calendar_mode
    titles = {"academic": "Cours", "personal": "Activité"}
    if mode == "complete_ics":
        ics_blocks, table_blocks, kind, approx = student.academic_blocks + student.personal_blocks, [], "complete", None
    elif mode == "academic_ics":
        ics_blocks, table_blocks, kind, approx = student.academic_blocks, student.personal_blocks, "academic", "personal"
    elif mode == "personal_ics":
        ics_blocks, table_blocks, kind, approx = student.personal_blocks, student.academic_blocks, "personal", "academic"
    else:
        ics_blocks, table_blocks, kind, approx = [], student.academic_blocks + student.personal_blocks, None, "complete"
    rows = [{"Jour": DAYS_FR[b.weekday], "Début": b.start, "Fin": b.end, "Supprimer": False} for b in table_blocks]
    return {"ics": _ics(ics_blocks, student, titles) if ics_blocks else None, "calendar_kind": kind,
            "approx_kind": approx, "rows": rows}


# ---------------------------------------------------------------------------
# 3. Exécution d'un étudiant
# ---------------------------------------------------------------------------

def run_student(student: Student, base, names: dict[str, str], graph, work_dir: Path) -> dict:
    from src.personas.matching import derive_style, match_persona
    from src.schemas import Exam, StudentPreferences, StudentProfile
    from src.tools.preference_tools import extract_preferences, validate_preferences
    from src.ui.preferences_form import rows_to_unavailability, save_calendar_file

    out: dict = {"id": student.id, "archetype": student.archetype, "calendar_mode": student.calendar_mode,
                 "free_text": student.free_text, "subjects": student.subjects}
    timings: dict[str, float] = {}
    t0 = clock.perf_counter()
    try:
        answers = form_answers(student)
        unav, errors = (rows_to_unavailability(answers["rows"], answers["approx_kind"])
                        if answers["approx_kind"] else ([], []))
        if errors:
            raise ValueError("; ".join(errors))
        calendar_path = save_calendar_file(answers["ics"], student.id, base_dir=work_dir) if answers["ics"] else None
        priority, style = derive_style(student.habits)
        prefs = StudentPreferences(
            selected_subjects=student.subjects, difficult_subjects=student.difficult_form,
            start_date=date.fromisoformat(student.start_date), end_date=date.fromisoformat(student.end_date),
            max_daily_hours=student.max_daily_hours, earliest_time=student.earliest, latest_time=student.latest,
            session_duration=student.session_duration, mix_subjects=student.mix_subjects, priority=priority,
            organization_style=style, unavailability=unav, habits=student.habits,
            calendar_path=calendar_path, calendar_kind=answers["calendar_kind"])
        exams = [Exam(subject_ids=[e["subject_id"]], start=datetime.fromisoformat(e["start"])) for e in student.exams]
        academic = base.model_copy(update={"exams": exams})

        t = clock.perf_counter()
        extracted = extract_preferences(student.free_text, prefs, names)
        timings["texte_libre"] = clock.perf_counter() - t
        out["extraction"] = {"understood": extracted.understood, "questions": extracted.clarification_questions,
                             "translation": extracted.translation, "rejected": extracted.rejected,
                             "llm_constraints": extracted.llm_constraints, "rule_constraints": extracted.rule_constraints}
        prefs = extracted.preferences
        out["understood_profile"] = {"difficult": list(prefs.difficult_subjects),
                                     "preferred": list(prefs.preferred_periods)}
        report = validate_preferences(prefs, academic)
        if not report.is_valid:
            raise ValueError("Préférences invalides : " + "; ".join(report.violations))
        profile = StudentProfile(student_id=student.id, preferences=prefs, persona=match_persona(prefs))
        out["persona"] = profile.persona.id

        # Graphe LangGraph, en flux, comme app.py (chronométrage par étape)
        config = {"configurable": {"thread_id": str(uuid4())}}
        marks: dict[str, float] = {}
        start_graph = clock.perf_counter()
        final = None
        for mode, chunk in graph.stream({"profile": profile, "academic": academic}, config,
                                        stream_mode=["custom", "values"]):
            if mode == "custom" and "label" in chunk:
                for key, prefix in (("rag", "Recherche"), ("slots", "Calcul des créneaux"), ("decomp", "Découpage"),
                                    ("tot", "Exploration"), ("validation", "Validation"), ("done", "Planning prêt")):
                    if chunk["label"].startswith(prefix) and key not in marks:
                        marks[key] = clock.perf_counter() - start_graph
            elif mode == "values":
                final = chunk
        total_graph = clock.perf_counter() - start_graph
        timings["agent_et_rag"] = marks.get("slots", total_graph)
        if "decomp" in marks and "tot" in marks:
            timings["decoupage"] = marks["tot"] - marks["decomp"]
        if "tot" in marks:
            timings["tree_of_thoughts"] = marks.get("validation", total_graph) - marks["tot"]
        timings["graphe_total"] = total_graph

        out["error"] = (final or {}).get("error", "")
        out["trace"] = (final or {}).get("trace", [])
        out["interrupt"] = bool(final and final.get("__interrupt__"))
        out["written_before_approval"] = any(
            (ROOT / "data" / "students" / student.id / name).exists() for name in ("schedule.json", "schedule.ics"))
        schedule = (final or {}).get("schedule")
        if schedule is not None:
            out["schedule"] = {
                "sessions": [{"subject_id": x.subject_id, "start": x.start.astimezone(TZ).isoformat(),
                              "end": x.end.astimezone(TZ).isoformat()} for x in schedule.sessions],
                "unscheduled": list(schedule.unscheduled_tasks), "valid": schedule.validation.is_valid,
                "violations": list(schedule.validation.violations), "score": schedule.score,
            }
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"
        out["traceback"] = traceback.format_exc(limit=4)
    timings["total"] = clock.perf_counter() - t0
    out["timings_s"] = {k: round(v, 1) for k, v in timings.items()}
    out["checks"] = evaluate(student, out)
    return out


# ---------------------------------------------------------------------------
# 4. Contrôles (sur la vérité terrain)
# ---------------------------------------------------------------------------

def _t(s: str) -> time:
    return datetime.strptime(s, "%H:%M").time()


def truth_intervals(student: Student) -> list[tuple[datetime, datetime, str]]:
    """Toutes les plages occupées réelles de l'étudiant (cours, perso, texte libre, examens)."""
    out = []
    window = (_t(student.earliest), _t(student.latest))
    for b in student.academic_blocks + student.personal_blocks + student.text_blocks:
        for d in student.period:
            if (b.weekday is not None and b.weekday == d.weekday()) or b.day == d.isoformat() \
                    or (b.weekday is None and b.day is None):
                a = _t(b.start) if b.start else window[0]
                z = _t(b.end) if b.end else window[1]
                out.append((datetime.combine(d, a, tzinfo=TZ), datetime.combine(d, z, tzinfo=TZ), b.source))
    for e in student.exams:
        start = datetime.fromisoformat(e["start"])
        out.append((start, start + EXAM_DURATION, "exam"))
    return out


def _in_period(dt: datetime, period: tuple[time, time]) -> bool:
    return period[0] <= dt.time() < period[1]


def evaluate(student: Student, out: dict) -> dict:
    checks: dict = {"violations": Counter(), "generated": False}
    sched = out.get("schedule")
    trace = out.get("trace", [])
    names = [t for t in trace if t in ("retrieve_academic_context", "generate_study_schedule")]
    checks["tools_ok"] = names[:2] == ["retrieve_academic_context", "generate_study_schedule"]
    checks["rag_used"] = any(str(t).startswith("RAG:") for t in trace)
    checks["persona_ok"] = out.get("persona") == student.expected_persona
    checks["hitl_ok"] = (not out.get("written_before_approval")) and (
        out.get("interrupt") or not (sched and sched["valid"] and sched["sessions"]))

    # Compréhension du texte libre (vérité terrain du texte uniquement)
    ext = out.get("extraction")
    if student.free_text and ext is not None:
        checks["free_text_ok"] = None   # complété après le planning (minutes)
    if not sched:
        checks["free_text_ok"] = False if student.free_text else None
        return _finalize(checks, student)
    checks["generated"] = bool(sched["sessions"])

    sessions = [(datetime.fromisoformat(x["start"]), datetime.fromisoformat(x["end"]), x["subject_id"])
                for x in sched["sessions"]]
    sessions.sort()
    lo, hi = _t(student.earliest), _t(student.latest)
    d0, d1 = date.fromisoformat(student.start_date), date.fromisoformat(student.end_date)
    busy = truth_intervals(student)
    load = defaultdict(int)
    for a, z, sid in sessions:
        load[a.date()] += int((z - a).total_seconds() // 60)
        if not (d0 <= a.date() <= d1):
            checks["violations"]["hors période"] += 1
        if a.time() < lo or z.time() > hi or z.date() != a.date():
            checks["violations"]["hors plage horaire"] += 1
        if sid not in student.subjects:
            checks["violations"]["matière non choisie"] += 1
        for bs, be, src in busy:
            if a < be and bs < z:
                checks["violations"][f"chevauche {_label(src)}"] += 1
            elif a < be + BREAK and bs < z + BREAK:
                checks["violations"]["pause de 15 min non respectée"] += 1
        for e in student.exams:
            if e["subject_id"] == sid and z > datetime.fromisoformat(e["start"]):
                checks["violations"]["révision après l'examen"] += 1
    for (a1, z1, _), (a2, _, _) in zip(sessions, sessions[1:]):
        if a2 < z1:
            checks["violations"]["séances qui se chevauchent"] += 1
        elif a2 < z1 + BREAK:
            checks["violations"]["pause de 15 min non respectée"] += 1
    for day, minutes in load.items():
        if minutes > student.max_daily_hours * 60:
            checks["violations"]["plafond quotidien dépassé"] += 1
    checks["hard_ok"] = checks["generated"] and not checks["violations"]
    checks["validator_agrees"] = sched["valid"] == (not checks["violations"])

    # Pertinence
    n_sched_tasks = len(sessions)
    n_unsched = len(sched["unscheduled"])
    checks["coverage"] = n_sched_tasks / (n_sched_tasks + n_unsched) if n_sched_tasks + n_unsched else 0.0
    minutes_by_subject = defaultdict(int)
    for a, z, sid in sessions:
        minutes_by_subject[sid] += int((z - a).total_seconds() // 60)
    checks["minutes_by_subject"] = dict(minutes_by_subject)
    diff = student.expected_difficult
    if diff and set(student.subjects) - diff:
        m_d = statistics.mean(minutes_by_subject.get(s, 0) for s in diff)
        m_n = statistics.mean(minutes_by_subject.get(s, 0) for s in set(student.subjects) - diff)
        checks["difficult_ratio"] = round(m_d / m_n, 2) if m_n else None
    exam_by_subject = {e["subject_id"]: datetime.fromisoformat(e["start"]) for e in student.exams}
    checks["days_before_exam"] = [round((exam_by_subject[sid] - z).total_seconds() / 86400, 2)
                                  for a, z, sid in sessions if sid in exam_by_subject]
    total_min = sum(minutes_by_subject.values()) or 1
    checks["period_share"] = {p: round(sum(int((z - a).total_seconds() // 60) for a, z, _ in sessions
                                           if _in_period(a, r)) / total_min, 3)
                              for p, r in PERIOD_RANGES.items()}
    by_day = defaultdict(set)
    for a, _, sid in sessions:
        by_day[a.date()].add(sid)
    checks["multi_subject_day_rate"] = round(sum(len(v) > 1 for v in by_day.values()) / len(by_day), 3) if by_day else None

    # Texte libre : plages du texte oubliées (une séance posée dessus) / préférences / matières
    if student.free_text:
        text_busy = [(a, z) for a, z, src in busy if src == "text"]
        missed = sum(1 for a, z, _ in sessions for bs, be in text_busy if a < be and bs < z)
        understood = out.get("understood_profile", {})
        prefs_ok = set(student.text_preferred) == set(understood.get("preferred", []))
        diff_ok = set(understood.get("difficult", [])) == student.expected_difficult
        checks["free_text_ok"] = missed == 0 and prefs_ok and diff_ok and not (out.get("extraction") or {}).get("questions")
        checks["free_text_detail"] = {"sessions_on_text_constraints": missed, "preferences_ok": prefs_ok,
                                      "difficult_ok": diff_ok}
    return _finalize(checks, student)


def _label(source: str) -> str:
    return {"academic": "un cours", "personal": "une activité perso", "text": "une contrainte du texte libre",
            "exam": "un examen"}[source]


def _finalize(checks: dict, student: Student) -> dict:
    checks["violations"] = dict(checks["violations"])
    checks["success"] = bool(checks.get("hard_ok") and checks.get("persona_ok") and checks.get("tools_ok")
                             and checks.get("hitl_ok") and checks.get("free_text_ok") is not False
                             and checks.get("coverage", 0) >= TARGETS["coverage"])
    return checks


# ---------------------------------------------------------------------------
# 5. Compte rendu
# ---------------------------------------------------------------------------

def _rate(values) -> float | None:
    values = [v for v in values if v is not None]
    return round(sum(bool(v) for v in values) / len(values), 3) if values else None


def _fmt(x, pct=True) -> str:
    if x is None:
        return "—"
    return f"{x:.0%}" if pct else f"{x}"


def _verdict(value, target) -> str:
    if value is None:
        return "—"
    return "✅" if value >= target else "❌"


def aggregate(students: list[Student], results: list[dict]) -> dict:
    by_id = {s.id: s for s in students}
    checks = [r["checks"] for r in results]
    timings = defaultdict(list)
    for r in results:
        for k, v in r.get("timings_s", {}).items():
            timings[k].append(v)

    urgency = defaultdict(list)
    for r in results:
        s = by_id[r["id"]]
        urgency[s.habits["urgency"]] += r["checks"].get("days_before_exam", [])
    pref_share = {"with": [], "without": []}
    for r in results:
        s, c = by_id[r["id"]], r["checks"]
        if "period_share" in c:
            for p in ("morning", "afternoon"):
                (pref_share["with"] if p in s.text_preferred else pref_share["without"]).append((p, c["period_share"][p]))
    mix = {True: [], False: []}
    for r in results:
        rate = r["checks"].get("multi_subject_day_rate")
        if rate is not None:
            mix[by_id[r["id"]].mix_subjects].append(rate)
    violations = Counter()
    for c in checks:
        violations.update(c.get("violations", {}))
    llm_c = sum((r.get("extraction") or {}).get("llm_constraints", 0) for r in results)
    rule_c = sum((r.get("extraction") or {}).get("rule_constraints", 0) for r in results)

    def pct(p):
        vals = sorted(v for v in timings.get(p, []))
        return {"moyenne": round(statistics.mean(vals), 1), "médiane": round(statistics.median(vals), 1),
                "p90": round(vals[int(0.9 * (len(vals) - 1))], 1)} if vals else None

    return {
        "n": len(results),
        "generated": _rate(c.get("generated") for c in checks),
        "hard_constraints": _rate(c.get("hard_ok") for c in checks),
        "scenario_success": _rate(c.get("success") for c in checks),
        "free_text": _rate(c.get("free_text_ok") for c in checks),
        "persona": _rate(c.get("persona_ok") for c in checks),
        "coverage": round(statistics.mean(c["coverage"] for c in checks if "coverage" in c), 3)
        if any("coverage" in c for c in checks) else None,
        "tool_calling": _rate(c.get("tools_ok") for c in checks),
        "rag": _rate(c.get("rag_used") for c in checks),
        "hitl": _rate(c.get("hitl_ok") for c in checks),
        "validator_agreement": _rate(c.get("validator_agrees") for c in checks if "validator_agrees" in c),
        "violations": dict(violations.most_common()),
        "difficult_ratio": [c["difficult_ratio"] for c in checks if c.get("difficult_ratio") is not None],
        "urgency_days_before_exam": {k: round(statistics.mean(v), 2) for k, v in sorted(urgency.items()) if v},
        "preferred_period_share": {
            "avec préférence": round(statistics.mean(v for _, v in pref_share["with"]), 3) if pref_share["with"] else None,
            "sans préférence": round(statistics.mean(v for _, v in pref_share["without"]), 3) if pref_share["without"] else None},
        "multi_subject_days": {"alterner": round(statistics.mean(mix[True]), 3) if mix[True] else None,
                               "une seule matière": round(statistics.mean(mix[False]), 3) if mix[False] else None},
        "llm_constraints": llm_c, "rule_constraints": rule_c,
        "llm_share": round(llm_c / (llm_c + rule_c), 3) if llm_c + rule_c else None,
        "timings": {k: pct(k) for k in ("texte_libre", "agent_et_rag", "decoupage", "tree_of_thoughts", "graphe_total", "total")},
        "errors": [{"id": r["id"], "error": r["error"]} for r in results if r.get("error")],
    }


def write_report(run_dir: Path, students: list[Student], results: list[dict], meta: dict) -> Path:
    agg = aggregate(students, results)
    (run_dir / "results.json").write_text(json.dumps({"meta": meta, "aggregate": agg, "students": results},
                                                     indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    by_id = {s.id: s for s in students}
    sim = meta.get("offline")
    L = []
    title = "Compte rendu d'évaluation — Course Planning Tutor (GRP04)"
    L += [f"# {title}", ""]
    if sim:
        L += ["> ⚠️ **SIMULATION** : LLM remplacés par des modèles simulés (`--offline`). Ce rapport sert à vérifier "
              "le script, **ses chiffres ne mesurent pas l'agent**.", ""]
    if meta.get("fast"):
        L += ["> Mode `--fast` : découpage en tâches sans LLM (gabarit). Les contraintes, la compréhension du "
              "formulaire et l'agent (outils, RAG, validation humaine) sont mesurés ; la qualité pédagogique du "
              "découpage ne l'est pas.", ""]
    L += [f"{meta['date']} · modèle `{meta['model']}` · {agg['n']} étudiants synthétiques · graine {meta['seed']} · "
          f"durée de l'audit {meta['duration_min']} min", ""]

    L += ["## 1. Résumé", "",
          "| Indicateur | Mesure | Cible | |", "|---|---:|---:|:-:|"]
    rows = [("Plannings sans aucune violation de contrainte dure", "hard_constraints"),
            ("Scénarios entièrement réussis", "scenario_success"),
            ("Textes libres correctement compris", "free_text"),
            ("Persona conforme au profil de travail", "persona"),
            ("Tâches de révision planifiées (couverture moyenne)", "coverage"),
            ("Agent : appel autonome des 2 outils, dans l'ordre", "tool_calling"),
            ("Validation humaine : pause atteinte, aucune écriture avant accord", "hitl")]
    for label, key in rows:
        L.append(f"| {label} | {_fmt(agg[key])} | {TARGETS[key]:.0%} | {_verdict(agg[key], TARGETS[key])} |")
    t = agg["timings"].get("total")
    L += ["", f"Temps moyen pour produire un planning : **{t['moyenne']} s** (médiane {t['médiane']} s, "
              f"90 % des étudiants en moins de {t['p90']} s)." if t else "", ""]

    L += ["## 2. Protocole", "",
          f"- **Jeu de test** : {agg['n']} étudiants synthétiques, générés de façon reproductible "
          f"(`python -m evaluation.audit_full --n {agg['n']} --seed {meta['seed']}`). Chacun a des réponses "
          "**cohérentes** avec un profil de travail (deadline, amélioration, structuré, flexible, équilibré) : "
          "habitudes, durée de séance, alternance des matières, matières difficiles, texte libre.",
          "- **Diversité** : " + ", ".join(f"{k} : {v}" for k, v in Counter(s.semester for s in students).items())
          + " · modes d'emploi du temps : " + ", ".join(f"{k} {v}" for k, v in Counter(s.calendar_mode for s in students).items())
          + f" · {sum(bool(s.free_text) for s in students)} textes libres · {sum(len(s.exams) for s in students)} examens.",
          "- **Chemin testé** : celui de l'application (formulaire → texte libre → persona → graphe LangGraph → "
          "agent Mistral avec ses outils → pause de validation). Le script n'approuve jamais.",
          "- **Contrôle indépendant** : chaque planning est vérifié contre la **vérité terrain** de l'étudiant "
          "(cours, activités, contraintes du texte libre, examens), et non contre ce que l'agent a compris. "
          "Une erreur de compréhension se traduit donc en violation mesurée.", ""]

    L += ["## 3. Exigences du projet et preuves", "",
          "| Exigence (kick-off) | Comment c'est vérifié | Résultat |", "|---|---|---|",
          f"| Jeu de test ≥ 10 scénarios avec résultats attendus | {agg['n']} étudiants + 70 phrases (audit texte libre) | ✅ |",
          "| Au moins une métrique mesurée | taux de respect des contraintes, réussite, couverture, latence | ✅ |",
          f"| Outil au-delà du RAG, appelé par l'agent | trace des appels : `retrieve_academic_context` puis `generate_study_schedule` | {_fmt(agg['tool_calling'])} des étudiants |",
          f"| RAG sur les syllabus | passages ChromaDB récupérés | {_fmt(agg['rag'])} des étudiants |",
          "| Contrôle explicite (LangGraph) | graphe generate → review (interrupt) → save | ✅ |",
          f"| Validation humaine avant écriture | pause atteinte, aucun fichier écrit sans accord | {_fmt(agg['hitl'])} |",
          "| Observabilité | traces d'outils, étapes chronométrées, ce rapport | ✅ |", ""]

    L += ["## 4. Précision", "", "### 4.1 Contraintes dures", "",
          f"- Plannings générés : {_fmt(agg['generated'])} · sans aucune violation : **{_fmt(agg['hard_constraints'])}**",
          f"- Accord entre le validateur interne de l'agent et ce contrôle indépendant : {_fmt(agg['validator_agreement'])}", ""]
    if agg["violations"]:
        L += ["| Violation | Occurrences |", "|---|---:|", *[f"| {k} | {v} |" for k, v in agg["violations"].items()], ""]
    else:
        L += ["Aucune violation relevée.", ""]
    L += ["### 4.2 Compréhension du formulaire", "",
          f"- Texte libre compris (aucune séance posée sur une contrainte du texte, préférences et matières retrouvées, "
          f"pas de question inutile) : **{_fmt(agg['free_text'])}**",
          f"- Contraintes du texte libre apportées par la traduction du LLM : {agg['llm_constraints']} · "
          f"complétées par les règles : {agg['rule_constraints']} (part du LLM : {_fmt(agg['llm_share'])})",
          f"- Persona conforme au profil de travail : **{_fmt(agg['persona'])}**", ""]
    L += ["### 4.3 Pertinence du planning", "",
          f"- Couverture moyenne (tâches planifiées / tâches demandées) : **{_fmt(agg['coverage'])}**",
          "- Matières difficiles : temps moyen par matière difficile ÷ temps par matière normale = "
          + (f"**{statistics.mean(agg['difficult_ratio']):.2f}** en moyenne (attendu > 1, sur {len(agg['difficult_ratio'])} étudiants)"
             if agg["difficult_ratio"] else "—"),
          "- Urgence (« je préfère travailler au plus proche d'un examen ») — jours moyens entre une séance et son examen : "
          + ", ".join(f"réponse {k} : {v} j" for k, v in agg["urgency_days_before_exam"].items())
          + " (attendu : plus la réponse est haute, plus c'est proche)",
          f"- Moments préférés : part du temps dans le moment choisi = {_fmt(agg['preferred_period_share']['avec préférence'])} "
          f"contre {_fmt(agg['preferred_period_share']['sans préférence'])} sans préférence",
          f"- « Une seule matière par jour » : jours à plusieurs matières = {_fmt(agg['multi_subject_days']['une seule matière'])} "
          f"contre {_fmt(agg['multi_subject_days']['alterner'])} pour ceux qui alternent", ""]

    L += ["## 5. Performance", "", "| Étape | Moyenne (s) | Médiane (s) | 90e centile (s) |", "|---|---:|---:|---:|"]
    labels = {"texte_libre": "Lecture du texte libre (Mistral)", "agent_et_rag": "Agent + recherche ChromaDB",
              "decoupage": "Découpage en tâches (Mistral)", "tree_of_thoughts": "Tree of Thoughts + validation",
              "graphe_total": "Graphe complet", "total": "Total par étudiant"}
    for k, label in labels.items():
        v = agg["timings"].get(k)
        if v:
            L.append(f"| {label} | {v['moyenne']} | {v['médiane']} | {v['p90']} |")
    L.append("")

    failed = [r for r in results if not r["checks"].get("success")]
    L += ["## 6. Échecs détaillés", ""]
    if not failed:
        L += ["Aucun.", ""]
    for r in failed:
        s, c = by_id[r["id"]], r["checks"]
        reasons = []
        if r.get("error"):
            reasons.append(f"erreur : `{r['error'][:160]}`")
        if c.get("violations"):
            reasons.append("violations : " + ", ".join(f"{k} ×{v}" for k, v in c["violations"].items()))
        if c.get("persona_ok") is False:
            reasons.append(f"persona {r.get('persona')} au lieu de {s.expected_persona}")
        if c.get("tools_ok") is False:
            reasons.append(f"outils : {r.get('trace')}")
        if c.get("hitl_ok") is False:
            reasons.append("validation humaine non respectée")
        if c.get("free_text_ok") is False:
            reasons.append(f"texte libre : {c.get('free_text_detail')} — « {s.free_text} » → "
                           f"{(r.get('extraction') or {}).get('understood')}")
        if c.get("coverage", 1) < TARGETS["coverage"]:
            reasons.append(f"couverture {c.get('coverage', 0):.0%}")
        L += [f"- **{r['id']}** ({s.archetype}, {s.calendar_mode}) : " + " ; ".join(reasons)]
    L += ["", "## 7. Limites", "",
          "- Étudiants **synthétiques** : cohérents et variés, mais écrits par l'équipe ; un test avec de vrais "
          "étudiants reste nécessaire.",
          "- Le persona attendu découle du profil de travail utilisé pour générer les réponses : la mesure vérifie "
          "la cohérence du matching, pas sa validité psychologique.",
          "- Les métriques pédagogiques (objectifs atteints, satisfaction, notes) ne sont pas mesurables avant usage réel.",
          "- Les temps dépendent de la machine qui fait tourner Mistral "
          f"({meta.get('machine') or 'non renseignée : utiliser --machine'}).",
          "- En mode `--fast`, le découpage sans LLM crée une tâche par matière : la répartition du temps entre "
          "matières difficiles et normales n'y est pas significative.", "",
          "## 8. Reproduire", "", "```bash",
          f"python -m evaluation.audit_full --n {agg['n']} --seed {meta['seed']}" + (" --fast" if meta.get("fast") else ""),
          "```", ""]
    path = run_dir / "compte_rendu.md"
    path.write_text("\n".join(L), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# 6. Mode --offline (vérification du script, sans Ollama)
# ---------------------------------------------------------------------------

def install_offline_models(students: list[Student]):
    """Remplace les LLM par des modèles simulés. Les résultats ne mesurent PAS l'agent."""
    import langchain_ollama
    from langchain_core.messages import AIMessage

    import src.agents.planning_agent as agent
    import src.tools.scheduling_tools as sched
    from src.tools.preference_tools import TranslatedPreferences

    translations = {s.free_text: s.reference_translation for s in students}

    class OfflineTranslator:
        def __init__(self, *a, **k):
            pass

        def with_structured_output(self, schema):
            return self

        def invoke(self, prompt):
            text = prompt.rsplit("Message : ", 1)[-1]
            return TranslatedPreferences(sentences=translations.get(text, []))

    class OfflineAgent:
        def __init__(self, *a, **k):
            self.step = 0

        def bind_tools(self, tools):
            return self

        def invoke(self, messages):
            name = ["retrieve_academic_context", "generate_study_schedule"][min(self.step, 1)]
            self.step += 1
            return AIMessage(content="", tool_calls=[{"name": name, "args": {}, "id": f"c{self.step}"}])

    langchain_ollama.ChatOllama = OfflineTranslator
    agent.ChatOllama = OfflineAgent
    original = sched.decompose_tasks

    def decompose_without_llm(*a, **k):
        k["use_llm"] = False
        return original(*a, **k)

    sched.decompose_tasks = decompose_without_llm


def install_fast_mode():
    import src.tools.scheduling_tools as sched
    original = sched.decompose_tasks

    def decompose_without_llm(*a, **k):
        k["use_llm"] = False
        return original(*a, **k)

    sched.decompose_tasks = decompose_without_llm


# ---------------------------------------------------------------------------
# Programme principal
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Audit complet de l'agent (formulaire → planning)")
    parser.add_argument("--n", type=int, default=30, help="nombre d'étudiants (20 à 50, défaut 30)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--fast", action="store_true", help="découpage sans LLM (bien plus rapide)")
    parser.add_argument("--offline", action="store_true", help="LLM simulés : vérifie le script (résultats non valables)")
    parser.add_argument("--resume", help="dossier d'un audit interrompu à reprendre")
    parser.add_argument("--machine", default="", help="description de la machine, pour le rapport")
    parser.add_argument("--out", help="dossier de sortie (défaut : evaluation/results/full_audit_<date>)")
    args = parser.parse_args(argv)
    if not 20 <= args.n <= 50:
        parser.error("--n doit être compris entre 20 et 50")

    from src.config import OLLAMA_MODEL, OLLAMA_PREFERENCES_MODEL
    from src.rag.academic_loader import load_academic_data
    from src.ui.preferences_form import subjects_by_semester

    base = load_academic_data()
    names = {sid: s.name for sid, s in base.subjects.items()}
    students = generate_students(args.n, args.seed, subjects_by_semester(list(base.subjects)), names)
    if args.offline:
        install_offline_models(students)
    elif args.fast:
        install_fast_mode()
    if args.offline:
        import logging
        logging.disable(logging.CRITICAL)     # pas de RAG ni de LLM : on coupe les traces d'erreur attendues
    from src.graphs.planning_graph import build_graph
    graph = build_graph()

    run_dir = Path(args.resume or args.out or RESULTS_DIR / f"full_audit_{datetime.now():%Y%m%d_%H%M}")
    (run_dir / "students").mkdir(parents=True, exist_ok=True)
    work_dir = run_dir / "calendars"
    (run_dir / "students.json").write_text(json.dumps([asdict(s) for s in students], indent=2, ensure_ascii=False),
                                           encoding="utf-8")
    model = "simulé" if args.offline else (OLLAMA_MODEL if OLLAMA_MODEL == OLLAMA_PREFERENCES_MODEL
                                            else f"{OLLAMA_MODEL} / texte libre {OLLAMA_PREFERENCES_MODEL}")
    started = clock.perf_counter()
    results, durations = [], []
    for i, student in enumerate(students, 1):
        cache = run_dir / "students" / f"{student.id}.json"
        if cache.exists():
            results.append(json.loads(cache.read_text(encoding="utf-8")))
            continue
        result = run_student(student, base, names, graph, work_dir)
        cache.write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        results.append(result)
        durations.append(result["timings_s"]["total"])
        remaining = (len(students) - i) * statistics.mean(durations)
        status = "OK " if result["checks"]["success"] else "ÉCHEC"
        print(f"[{i:02d}/{len(students)}] {student.id} {student.archetype:11s} {status} "
              f"{result['timings_s']['total']:6.1f}s  reste ~{remaining / 60:.0f} min  "
              f"{', '.join(result['checks'].get('violations', {}))}{' ' + result['error'][:60] if result.get('error') else ''}",
              flush=True)
    shutil.rmtree(work_dir, ignore_errors=True)

    meta = {"date": datetime.now().isoformat(timespec="minutes"), "model": model, "seed": args.seed,
            "n": args.n, "fast": args.fast, "offline": args.offline, "machine": args.machine,
            "duration_min": round((clock.perf_counter() - started) / 60, 1)}
    path = write_report(run_dir, students, results, meta)
    agg = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))["aggregate"]
    print(f"\nContraintes respectées : {_fmt(agg['hard_constraints'])} · scénarios réussis : "
          f"{_fmt(agg['scenario_success'])}\nCompte rendu : {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
