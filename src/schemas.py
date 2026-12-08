"""Contrats de données communs — Course Planning Tutor (GRP04).

Conventions (valables pour tout le projet) :
- Durées : en MINUTES (int), sauf `max_daily_hours` (heures, float) côté formulaire.
- Dates/heures : datetime "aware" en Europe/Paris. Un datetime naïf reçu est
  interprété comme heure de Paris et converti automatiquement.
- Hiérarchie académique (NE PAS CONFONDRE) :
    Module  (ex. "Advanced statistics")
      └── Subject = matière (ex. "Bayesian Statistics")   <- BRIQUE DE BASE
            └── SubjectDocument = support PDF (ex. "Ch. 3 — Gibbs Sampling")
  L'étudiant choisit des matières (Subject), jamais un module entier.
  Les tâches et séances portent sur une matière, éventuellement un document.
- Identifiants (module_id, subject_id, document_id) : ceux produits par la pipeline
  P1, normalisés en MAJUSCULES (ex. "BAYES").
- Pondérations de persona : clés fixes (PERSONA_CRITERIA), somme = 1.
"""

from datetime import date, datetime, time
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator, model_validator

TZ = ZoneInfo("Europe/Paris")

PERSONA_CRITERIA = ("urgency", "difficulty", "regularity", "balance", "flexibility")
SESSION_DURATIONS = (30, 60, 90, 120)


def _to_paris(dt: datetime) -> datetime:
    """Rend un datetime aware en Europe/Paris."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ)


class _TimedModel(BaseModel):
    """Base : normalise start/end en Europe/Paris et impose end > start."""

    @field_validator("start", "end", mode="after", check_fields=False)
    @classmethod
    def _tz(cls, v):
        return _to_paris(v) if isinstance(v, datetime) else v

    @model_validator(mode="after")
    def _order(self):
        start, end = getattr(self, "start", None), getattr(self, "end", None)
        if start is not None and end is not None and end <= start:
            raise ValueError(f"end ({end}) doit être après start ({start})")
        return self


# ---------------------------------------------------------------------------
# P1 — Données académiques
# ---------------------------------------------------------------------------

def _ids_upper(v: list[str]) -> list[str]:
    ids = [x.strip().upper() for x in v]
    if len(set(ids)) != len(ids):
        raise ValueError(f"Identifiants en double : {ids}")
    return ids


class SubjectDocument(BaseModel):
    """Un support de cours (PDF) d'une matière. Liste vide tant que P1 ne les récupère pas."""

    id: str
    subject_id: str
    title: str
    source_path: str                      # chemin dans data/raw/
    order: Optional[int] = Field(default=None, ge=0)  # ordre dans la matière

    @field_validator("id", "subject_id")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.strip().upper()


class Subject(BaseModel):
    """Une matière : brique de base choisie par l'étudiant. Champs issus des syllabus (P1)."""

    id: str
    module_id: str
    name: str
    ects: Optional[float] = Field(default=None, gt=0)
    summary: Optional[str] = None
    prerequisites: Optional[str] = None
    evaluation: Optional[str] = None
    teaching_method_and_organization: Optional[str] = None
    documents: list[SubjectDocument] = Field(default_factory=list)

    @field_validator("id", "module_id")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.strip().upper()

    @model_validator(mode="after")
    def _docs_belong(self):
        wrong = [d.id for d in self.documents if d.subject_id != self.id]
        if wrong:
            raise ValueError(f"Documents rattachés à une autre matière : {wrong}")
        return self


class Module(BaseModel):
    """Un module : regroupe plusieurs matières."""

    id: str
    module_name: str
    programme: str = "2IA"
    subjects: list[Subject] = Field(min_length=1)

    @field_validator("id")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.strip().upper()

    @model_validator(mode="after")
    def _subjects_belong(self):
        wrong = [sub.id for sub in self.subjects if sub.module_id != self.id]
        if wrong:
            raise ValueError(f"Matières rattachées à un autre module : {wrong}")
        return self


class Exam(_TimedModel):
    """Un examen. Il peut couvrir une ou plusieurs matières."""

    subject_ids: list[str] = Field(min_length=1)
    start: datetime
    end: Optional[datetime] = None
    title: str = ""

    @field_validator("subject_ids")
    @classmethod
    def _ids(cls, v: list[str]) -> list[str]:
        return _ids_upper(v)


class CalendarEvent(_TimedModel):
    title: str
    start: datetime
    end: datetime
    source: Literal["academic", "personal", "complete", "manual"]  # complete = cours + perso mélangés
    subject_id: Optional[str] = None      # renseigné pour un cours/TD/TP académique


class AcademicData(BaseModel):
    """Sortie de la pipeline P1 (offline), après approbation du groupe."""

    modules: list[Module]
    exams: list[Exam] = Field(default_factory=list)
    timetable: list[CalendarEvent] = Field(default_factory=list)

    @property
    def subjects(self) -> dict[str, Subject]:
        return {sub.id: sub for m in self.modules for sub in m.subjects}

    @model_validator(mode="after")
    def _references(self):
        known = set(self.subjects)
        n_subjects = sum(len(m.subjects) for m in self.modules)
        if len(known) != n_subjects:
            raise ValueError("Identifiants de matières en double entre modules")
        unknown = {cid for e in self.exams for cid in e.subject_ids} - known
        unknown |= {ev.subject_id for ev in self.timetable if ev.subject_id} - known
        if unknown:
            raise ValueError(f"Références à des matières inconnues : {sorted(unknown)}")
        return self


# ---------------------------------------------------------------------------
# P2 — Préférences et personas
# ---------------------------------------------------------------------------

Weekday = Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

# Ce que contient un emploi du temps (fichier importé ou plages estimées)
CalendarKind = Literal["academic", "personal", "complete"]

# Moments de la journée (texte libre : « je préfère l'après-midi », « jamais le soir »)
DayPeriod = Literal["morning", "afternoon", "evening"]
PERIOD_HOURS: dict[str, tuple[time, time]] = {
    "morning": (time(8, 0), time(12, 0)),
    "afternoon": (time(13, 0), time(18, 0)),
    "evening": (time(18, 0), time(22, 0)),
}


class Unavailability(BaseModel):
    """Indisponibilité ponctuelle, sur plusieurs jours ou récurrente.

    - Ponctuelle journée entière : start_date seul.
    - Plusieurs jours : start_date + end_date.
    - Créneau horaire : all_day=False + start_time/end_time.
    - Récurrente (ex. sport le mardi 18h-20h) : weekday + all_day=False + horaires ;
      s'applique chaque semaine entre start_date et end_date (par défaut : toute la période).

    `kind` dit ce que l'indisponibilité représente : un cours (academic), une
    contrainte personnelle (personal) ou les deux confondus (complete). Les plages
    saisies dans le tableau du formulaire sont des ESTIMATIONS de la partie de
    l'emploi du temps qui n'a pas été importée.
    """

    start_date: Optional[date] = None
    end_date: Optional[date] = None
    weekday: Optional[Weekday] = None
    all_day: bool = True
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    reason: str = ""
    kind: CalendarKind = "personal"

    @model_validator(mode="after")
    def _check(self):
        if self.start_date is None and self.weekday is None:
            raise ValueError("Indiquer start_date (ponctuelle) ou weekday (récurrente)")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date doit être >= start_date")
        if self.all_day:
            if self.start_time or self.end_time:
                raise ValueError("all_day=True : ne pas renseigner start_time/end_time")
        else:
            if self.start_time is None or self.end_time is None:
                raise ValueError("all_day=False : start_time et end_time obligatoires")
            if self.end_time <= self.start_time:
                raise ValueError("Une plage indisponible doit finir après son heure de début.")
        return self


class StudentPreferences(BaseModel):
    """Tout ce que l'étudiant a indiqué (formulaire + texte libre extrait).

    Le texte libre est EXTRAIT dans les champs structurés (indisponibilités,
    niveaux…) ; `additional_preferences` conserve seulement le texte brut.
    """

    programme: str = "2IA"
    selected_subjects: list[str] = Field(min_length=1)    # ids de matières (Subject)
    difficult_subjects: list[str] = Field(default_factory=list)  # sous-ensemble de selected_subjects
    start_date: date
    end_date: date
    max_daily_hours: float = Field(default=3, gt=0, le=12)
    earliest_time: time = time(8, 0)
    latest_time: time = time(21, 0)
    session_duration: int = 60  # minutes, parmi SESSION_DURATIONS
    mix_subjects: bool = True    # Par JOURNÉE : True = alterner les matières, False = une seule matière par jour (regrouper)
    allow_weekend: bool = True  # plus demandé dans le formulaire (toujours True)
    organization_style: Literal["structured", "flexible"] = "flexible"
    priority: Literal["deadline", "weakness", "balanced"] = "balanced"
    # organization_style et priority ne sont plus demandés : ils sont déduits
    # des réponses `habits` (voir personas/matching.derive_style).
    unavailability: list[Unavailability] = Field(default_factory=list)
    # Emploi du temps importé : UN seul fichier .ics, étiqueté par calendar_kind
    # (cours seuls, perso seul, ou complet). La partie manquante est estimée par
    # des Unavailability récurrentes portant le `kind` correspondant.
    calendar_path: Optional[str] = None
    calendar_kind: Optional[CalendarKind] = None
    additional_preferences: str = ""
    # Réponses aux questions d'habitudes (1 = pas du tout, 5 = tout à fait),
    # une par critère de PERSONA_CRITERIA. Sert uniquement au matching de persona.
    habits: dict[str, int] = Field(default_factory=dict)
    # Moments PRÉFÉRÉS pour réviser (préférence douce, pas une contrainte) :
    # le planning doit les favoriser sans interdire le reste. Plages horaires
    # correspondantes : PERIOD_HOURS. Les moments REFUSÉS (« jamais le soir »)
    # deviennent, eux, des Unavailability récurrentes.
    preferred_periods: list[DayPeriod] = Field(default_factory=list)

    @field_validator("habits")
    @classmethod
    def _habits(cls, v: dict[str, int]) -> dict[str, int]:
        unknown = set(v) - set(PERSONA_CRITERIA)
        if unknown:
            raise ValueError(f"Critères d'habitudes inconnus : {sorted(unknown)}")
        bad = {k: x for k, x in v.items() if not 1 <= x <= 5}
        if bad:
            raise ValueError(f"Les réponses aux affirmations vont de 1 à 5 : {bad}")
        return v

    @field_validator("selected_subjects", "difficult_subjects")
    @classmethod
    def _subjects(cls, v: list[str]) -> list[str]:
        return _ids_upper(v)

    @field_validator("session_duration")
    @classmethod
    def _duration(cls, v: int) -> int:
        if v not in SESSION_DURATIONS:
            raise ValueError(f"La durée d'une séance doit être de {', '.join(map(str, SESSION_DURATIONS))} minutes.")
        return v

    @model_validator(mode="after")
    def _cross(self):
        if (self.calendar_path is None) != (self.calendar_kind is None):
            raise ValueError("Emploi du temps : importe le fichier .ics ET indique ce qu'il contient (cours, personnel ou les deux).")
        if self.end_date < self.start_date:
            raise ValueError("La date de fin des révisions doit être après la date de début.")
        if self.latest_time <= self.earliest_time:
            raise ValueError("L'heure de fin au plus tard doit être après l'heure de début au plus tôt.")
        if self.max_daily_hours * 60 < self.session_duration:
            raise ValueError(
                f"Avec {format(self.max_daily_hours, 'g').replace('.', ',')} h maximum par jour, une séance de {self.session_duration} min "
                "ne rentre pas : augmente les heures par jour ou choisis des séances plus courtes.")
        unknown = set(self.difficult_subjects) - set(self.selected_subjects)
        if unknown:
            raise ValueError(f"Une matière difficile doit aussi faire partie des matières à réviser : {sorted(unknown)}")
        for u in self.unavailability:
            if u.start_date and not (self.start_date <= u.start_date <= self.end_date):
                raise ValueError(f"L'indisponibilité du {u.start_date:%d/%m/%Y} est en dehors de la période de révision.")
        return self


class StudyPersona(BaseModel):
    id: str
    name: str
    description: str
    weights: dict[str, float]  # clés = PERSONA_CRITERIA, somme = 1

    @field_validator("weights")
    @classmethod
    def _weights(cls, v: dict[str, float]) -> dict[str, float]:
        if set(v) != set(PERSONA_CRITERIA):
            raise ValueError(f"Clés attendues : {PERSONA_CRITERIA}")
        if any(w < 0 for w in v.values()):
            raise ValueError("Pondérations négatives interdites")
        if abs(sum(v.values()) - 1) > 1e-6:
            raise ValueError(f"La somme des pondérations doit valoir 1 (actuel : {sum(v.values())})")
        return v


class StudentProfile(BaseModel):
    student_id: str
    preferences: StudentPreferences
    persona: Optional[StudyPersona] = None


class StudentFeedback(BaseModel):
    session_id: str
    completion_status: Literal["completed", "partial", "missed"]
    objective_achieved: bool
    difficulty: int = Field(ge=1, le=5)
    comment: str = ""


# ---------------------------------------------------------------------------
# P3 — Planning
# ---------------------------------------------------------------------------

class RevisionTask(BaseModel):
    id: str
    subject_id: str
    document_id: Optional[str] = None     # support PDF visé, selon l'avancement
    title: str
    objective: str  # objectif vérifiable
    estimated_duration: int = Field(gt=0)  # minutes
    priority: float = Field(ge=0, le=1)
    deadline: Optional[datetime] = None

    @field_validator("deadline")
    @classmethod
    def _tz(cls, v):
        return _to_paris(v) if v else v

    @field_validator("subject_id", "document_id")
    @classmethod
    def _upper(cls, v):
        return v.strip().upper() if v else v


class AvailableSlot(_TimedModel):
    start: datetime
    end: datetime

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


class StudySession(_TimedModel):
    id: str
    task_id: str
    subject_id: str
    document_id: Optional[str] = None
    objective: str
    start: datetime
    end: datetime
    status: Literal["pending", "completed", "partial", "missed"] = "pending"


class ValidationReport(BaseModel):
    is_valid: bool
    violations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _coherent(self):
        if self.is_valid and self.violations:
            raise ValueError("is_valid=True alors que des violations sont listées")
        return self


class StudySchedule(BaseModel):
    student_id: str
    sessions: list[StudySession]
    score: float = Field(ge=0, le=1)
    unscheduled_tasks: list[str] = Field(default_factory=list)  # ids de RevisionTask
    validation: ValidationReport
    approved: bool = False

    @model_validator(mode="after")
    def _approved_needs_valid(self):
        if self.approved and not self.validation.is_valid:
            raise ValueError("Un planning invalide ne peut pas être approuvé")
        return self