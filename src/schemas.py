"""Contrats de données communs — Course Planning Tutor (GRP04).

Conventions (valables pour tout le projet) :
- Durées : en MINUTES (int), sauf `max_daily_hours` (heures, float) côté formulaire.
- Dates/heures : datetime "aware" en Europe/Paris. Un datetime naïf reçu est
  interprété comme heure de Paris et converti automatiquement.
- Identifiants de modules : ceux de modules.json (P1), en MAJUSCULES (ex. "BAYES").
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

class Module(BaseModel):
    id: str
    name: str
    programme: str = "2IA"
    coefficient: Optional[float] = Field(default=None, gt=0)
    chapters: list[str] = Field(default_factory=list)
    learning_objectives: list[str] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.strip().upper()


class Exam(_TimedModel):
    module_id: str
    start: datetime
    end: Optional[datetime] = None

    @field_validator("module_id")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.strip().upper()


class CalendarEvent(_TimedModel):
    title: str
    start: datetime
    end: datetime
    source: Literal["academic", "personal", "manual"]


class AcademicData(BaseModel):
    modules: list[Module]
    exams: list[Exam] = Field(default_factory=list)
    timetable: list[CalendarEvent] = Field(default_factory=list)

    @model_validator(mode="after")
    def _exams_known_modules(self):
        known = {m.id for m in self.modules}
        unknown = {e.module_id for e in self.exams} - known
        if unknown:
            raise ValueError(f"Examens pour des modules inconnus : {sorted(unknown)}")
        return self


# ---------------------------------------------------------------------------
# P2 — Préférences et personas
# ---------------------------------------------------------------------------

Weekday = Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class Unavailability(BaseModel):
    """Indisponibilité ponctuelle, sur plusieurs jours ou récurrente.

    - Ponctuelle journée entière : start_date seul.
    - Plusieurs jours : start_date + end_date.
    - Créneau horaire : all_day=False + start_time/end_time.
    - Récurrente (ex. sport le mardi 18h-20h) : weekday + all_day=False + horaires ;
      s'applique chaque semaine entre start_date et end_date (par défaut : toute la période).
    """

    start_date: Optional[date] = None
    end_date: Optional[date] = None
    weekday: Optional[Weekday] = None
    all_day: bool = True
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    reason: str = ""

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
                raise ValueError("end_time doit être après start_time")
        return self


class StudentPreferences(BaseModel):
    """Tout ce que l'étudiant a indiqué (formulaire + texte libre extrait).

    Le texte libre est EXTRAIT dans les champs structurés (indisponibilités,
    niveaux…) ; `additional_preferences` conserve seulement le texte brut.
    """

    programme: str = "2IA"
    selected_modules: list[str] = Field(min_length=1)
    start_date: date
    end_date: date
    max_daily_hours: float = Field(default=3, gt=0, le=12)
    earliest_time: time = time(8, 0)
    latest_time: time = time(21, 0)
    session_duration: int = 60  # minutes, parmi SESSION_DURATIONS
    allow_weekend: bool = True
    organization_style: Literal["structured", "flexible"] = "flexible"
    priority: Literal["deadline", "weakness", "balanced"] = "balanced"
    unavailability: list[Unavailability] = Field(default_factory=list)
    personal_calendar_path: Optional[str] = None
    additional_preferences: str = ""
    mastery_levels: dict[str, int] = Field(default_factory=dict)  # module_id -> 1..5

    @field_validator("selected_modules")
    @classmethod
    def _modules(cls, v: list[str]) -> list[str]:
        ids = [m.strip().upper() for m in v]
        if len(set(ids)) != len(ids):
            raise ValueError("Modules en double dans selected_modules")
        return ids

    @field_validator("mastery_levels")
    @classmethod
    def _mastery(cls, v: dict[str, int]) -> dict[str, int]:
        out = {k.strip().upper(): lvl for k, lvl in v.items()}
        bad = {k: lvl for k, lvl in out.items() if not 1 <= lvl <= 5}
        if bad:
            raise ValueError(f"Niveaux hors de l'échelle 1–5 : {bad}")
        return out

    @field_validator("session_duration")
    @classmethod
    def _duration(cls, v: int) -> int:
        if v not in SESSION_DURATIONS:
            raise ValueError(f"session_duration doit valoir {SESSION_DURATIONS} (minutes)")
        return v

    @model_validator(mode="after")
    def _cross(self):
        if self.end_date < self.start_date:
            raise ValueError("end_date doit être >= start_date")
        if self.latest_time <= self.earliest_time:
            raise ValueError("latest_time doit être après earliest_time")
        if self.max_daily_hours * 60 < self.session_duration:
            raise ValueError("max_daily_hours trop faible pour une seule séance")
        unknown = set(self.mastery_levels) - set(self.selected_modules)
        if unknown:
            raise ValueError(f"Niveaux pour des modules non sélectionnés : {sorted(unknown)}")
        for u in self.unavailability:
            if u.start_date and not (self.start_date <= u.start_date <= self.end_date):
                raise ValueError(f"Indisponibilité hors période : {u.start_date}")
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
    module_id: str
    title: str
    objective: str  # objectif vérifiable
    estimated_duration: int = Field(gt=0)  # minutes
    priority: float = Field(ge=0, le=1)
    deadline: Optional[datetime] = None

    @field_validator("deadline")
    @classmethod
    def _tz(cls, v):
        return _to_paris(v) if v else v


class AvailableSlot(_TimedModel):
    start: datetime
    end: datetime

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


class StudySession(_TimedModel):
    id: str
    task_id: str
    module_id: str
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