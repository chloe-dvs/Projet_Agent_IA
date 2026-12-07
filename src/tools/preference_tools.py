"""Outils préférences (P2) : validation et extraction du texte libre.

Répartition du travail :
- le LLM fait ce qui est flou : lire le texte libre et en sortir des contraintes ;
- Python fait ce qui doit être fiable : convertir les jours en dates exactes,
  retrouver les identifiants de matières, vérifier, et poser une question de
  clarification dès qu'il y a un doute (jamais de supposition silencieuse).
"""

import difflib
import unicodedata
from datetime import date, time, timedelta
from typing import Optional

from pydantic import BaseModel, Field, ValidationError

from src.schemas import AcademicData, StudentPreferences, Unavailability, ValidationReport

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WEEKDAYS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def validate_preferences(
    preferences: StudentPreferences,
    academic_data: Optional[AcademicData] = None,
) -> ValidationReport:
    """Contrôles qui dépassent le schéma : matières existantes, temps disponible.

    (Les contrôles internes — dates dans l'ordre, durées autorisées… — sont déjà
    faits par Pydantic à la création de StudentPreferences.)
    """
    violations: list[str] = []

    if academic_data is not None:
        known = academic_data.subjects
        unknown = [s for s in preferences.selected_subjects if s not in known]
        if unknown:
            violations.append(f"Matières inconnues de la base académique : {unknown}")

    days = [
        preferences.start_date + timedelta(days=i)
        for i in range((preferences.end_date - preferences.start_date).days + 1)
    ]
    if not preferences.allow_weekend:
        days = [d for d in days if d.weekday() < 5]
    blocked = {
        u.start_date + timedelta(days=i)
        for u in preferences.unavailability
        if u.all_day and u.start_date and u.weekday is None
        for i in range(((u.end_date or u.start_date) - u.start_date).days + 1)
    }
    blocked |= {
        d for d in days
        for u in preferences.unavailability
        if u.all_day and u.weekday == WEEKDAYS[d.weekday()]
    }
    free_days = [d for d in days if d not in blocked]
    if not free_days:
        violations.append("Aucun jour disponible sur la période (week-end et indisponibilités compris)")

    return ValidationReport(is_valid=not violations, violations=violations)


# ---------------------------------------------------------------------------
# Extraction du texte libre
# ---------------------------------------------------------------------------

class ExtractedUnavailability(BaseModel):
    """Ce que le LLM doit renvoyer pour une indisponibilité."""

    day: str = Field(description="Jour de la semaine en anglais (ex. 'saturday') ou date YYYY-MM-DD")
    end_day: Optional[str] = Field(default=None, description="Dernier jour si plusieurs jours (YYYY-MM-DD)")
    start_time: Optional[str] = Field(default=None, description="Heure de début HH:MM, vide si journée entière")
    end_time: Optional[str] = Field(default=None, description="Heure de fin HH:MM, vide si journée entière")
    recurring: bool = Field(default=False, description="True si cela revient chaque semaine")
    reason: str = ""


class ExtractedPreferences(BaseModel):
    """Sortie structurée demandée au LLM."""

    unavailability: list[ExtractedUnavailability] = Field(default_factory=list)
    difficult_subjects: list[str] = Field(default_factory=list, description="Matières citées comme difficiles ou à travailler davantage")
    ambiguities: list[str] = Field(default_factory=list, description="Points impossibles à interpréter avec certitude")


class PreferenceExtraction(BaseModel):
    """Résultat renvoyé au graphe : préférences mises à jour + questions éventuelles."""

    preferences: StudentPreferences
    clarification_questions: list[str] = Field(default_factory=list)

    @property
    def needs_clarification(self) -> bool:
        return bool(self.clarification_questions)


EXTRACTION_PROMPT = """Tu extrais des contraintes de révision à partir du message d'un étudiant.
Période de révision : du {start} au {end}.
Matières sélectionnées : {subjects}.

Règles :
- N'invente rien : si une information manque ou est ambiguë, ajoute-la dans "ambiguities".
- Jour cité sans date ("samedi") : mets le jour en anglais ("saturday").
- "chaque mardi", "tous les mardis", une activité régulière : recurring = true.
- Pas d'heure précisée : laisse start_time et end_time vides (journée entière).
- Une matière à "travailler davantage" ou "difficile" va dans difficult_subjects.

Message : {text}"""


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def _parse_time(value: Optional[str]) -> Optional[time]:
    if not value:
        return None
    value = value.strip().lower().replace("h", ":")
    if value.endswith(":"):
        value += "00"
    hours, _, minutes = value.partition(":")
    return time(int(hours), int(minutes or 0))


def _weekday_index(day: str) -> Optional[int]:
    day = _strip_accents(day.strip())
    if day in WEEKDAYS:
        return WEEKDAYS.index(day)
    if day in WEEKDAYS_FR:
        return WEEKDAYS_FR.index(day)
    return None


def _match_subject(name: str, subject_names: dict[str, str]) -> Optional[str]:
    """Retrouve l'id d'une matière à partir de ce que l'étudiant a écrit."""
    target = _strip_accents(name)
    candidates = {_strip_accents(sid): sid for sid in subject_names}
    candidates.update({_strip_accents(n): sid for sid, n in subject_names.items()})
    for key, sid in candidates.items():
        if target and (target in key or key in target):
            return sid
    close = difflib.get_close_matches(target, list(candidates), n=1, cutoff=0.6)
    return candidates[close[0]] if close else None


def _resolve_unavailability(
    item: ExtractedUnavailability, prefs: StudentPreferences, questions: list[str]
) -> Optional[Unavailability]:
    try:
        start_t, end_t = _parse_time(item.start_time), _parse_time(item.end_time)
    except ValueError:
        questions.append(f"Je n'ai pas compris les horaires « {item.start_time}–{item.end_time} » ({item.reason or item.day}). Peux-tu préciser ?")
        return None
    if (start_t is None) != (end_t is None):
        questions.append(f"Pour « {item.reason or item.day} », peux-tu donner l'heure de début ET de fin ?")
        return None
    hours = {"all_day": start_t is None, "start_time": start_t, "end_time": end_t, "reason": item.reason}

    idx = _weekday_index(item.day)
    if idx is not None and item.recurring:
        return Unavailability(weekday=WEEKDAYS[idx], **hours)
    if idx is not None:
        matches = [
            prefs.start_date + timedelta(days=i)
            for i in range((prefs.end_date - prefs.start_date).days + 1)
            if (prefs.start_date + timedelta(days=i)).weekday() == idx
        ]
        if len(matches) == 1:
            return Unavailability(start_date=matches[0], **hours)
        if not matches:
            questions.append(f"Il n'y a pas de {WEEKDAYS_FR[idx]} dans ta période de révision : de quel jour parles-tu ?")
        else:
            dates = ", ".join(d.strftime("%d/%m") for d in matches)
            questions.append(f"Plusieurs {WEEKDAYS_FR[idx]}s dans ta période ({dates}) : tous, ou un seul (lequel) ?")
        return None
    try:
        start_d = date.fromisoformat(item.day)
        end_d = date.fromisoformat(item.end_day) if item.end_day else None
        return Unavailability(start_date=start_d, end_date=end_d, **hours)
    except ValueError:
        questions.append(f"Je n'ai pas compris le jour « {item.day} ». Peux-tu donner la date exacte ?")
        return None


def apply_extraction(
    extracted: ExtractedPreferences,
    preferences: StudentPreferences,
    subject_names: dict[str, str],
) -> PreferenceExtraction:
    """Partie déterministe : transforme la sortie du LLM en préférences validées."""
    questions = list(extracted.ambiguities)
    new_unav = list(preferences.unavailability)
    for item in extracted.unavailability:
        resolved = _resolve_unavailability(item, preferences, questions)
        if resolved is not None:
            new_unav.append(resolved)

    difficult = list(preferences.difficult_subjects)
    for name in extracted.difficult_subjects:
        sid = _match_subject(name, subject_names)
        if sid is None:
            questions.append(f"Je ne trouve pas la matière « {name} ». Laquelle veux-tu dire ?")
        elif sid not in preferences.selected_subjects:
            questions.append(f"« {name} » n'est pas dans tes matières sélectionnées. Veux-tu l'ajouter ?")
        elif sid not in difficult:
            difficult.append(sid)

    data = preferences.model_dump()
    data.update(unavailability=new_unav, difficult_subjects=difficult)
    try:
        updated = StudentPreferences.model_validate(data)
    except ValidationError as err:
        questions.append(f"Certaines contraintes sont incohérentes : {err.errors()[0]['msg']}")
        updated = preferences
    return PreferenceExtraction(preferences=updated, clarification_questions=questions)


def extract_preferences(
    text: str,
    preferences: StudentPreferences,
    subject_names: dict[str, str],
    llm=None,
    max_attempts: int = 2,
) -> PreferenceExtraction:
    """Interface P2 : intègre le texte libre de l'étudiant à ses préférences.

    subject_names : {subject_id: nom lisible} des matières connues.
    llm : modèle LangChain (ChatOllama par défaut) ; injectable pour les tests.
    """
    preferences = preferences.model_copy(update={"additional_preferences": text})
    if not text.strip():
        return PreferenceExtraction(preferences=preferences)

    if llm is None:
        from langchain_ollama import ChatOllama
        from src.config import OLLAMA_BASE_URL, OLLAMA_MODEL
        llm = ChatOllama(model=OLLAMA_MODEL, base_url=OLLAMA_BASE_URL, temperature=0)

    structured = llm.with_structured_output(ExtractedPreferences)
    prompt = EXTRACTION_PROMPT.format(
        start=preferences.start_date.isoformat(),
        end=preferences.end_date.isoformat(),
        subjects=", ".join(f"{sid} ({subject_names.get(sid, sid)})" for sid in preferences.selected_subjects),
        text=text,
    )
    for _ in range(max_attempts):
        try:
            extracted = structured.invoke(prompt)
            if isinstance(extracted, dict):
                extracted = ExtractedPreferences.model_validate(extracted)
            return apply_extraction(extracted, preferences, subject_names)
        except (ValidationError, ValueError, TypeError):
            continue  # sortie mal formée : on retente une fois
    return PreferenceExtraction(
        preferences=preferences,
        clarification_questions=["Je n'ai pas réussi à interpréter ton message. Peux-tu reformuler, ou utiliser le formulaire ?"],
    )
