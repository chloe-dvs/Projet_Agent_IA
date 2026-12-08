"""Outils préférences (P2) : validation et extraction du texte libre.

Répartition du travail :
- le LLM fait ce qui est flou : lire le texte libre et en sortir des contraintes ;
- Python fait ce qui doit être fiable : convertir les jours en dates exactes,
  retrouver les identifiants de matières, vérifier, et poser une question de
  clarification dès qu'il y a un doute (jamais de supposition silencieuse).
"""

import difflib
import re
import unicodedata
from datetime import date, time, timedelta
from typing import Optional

from pydantic import BaseModel, Field, ValidationError

from src.schemas import PERIOD_HOURS, AcademicData, StudentPreferences, Unavailability, ValidationReport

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
    preferred_periods: list[str] = Field(default_factory=list, description="Moments préférés pour réviser : morning, afternoon, evening")
    excluded_periods: list[str] = Field(default_factory=list, description="Moments où l'étudiant refuse de réviser, tous les jours : morning, afternoon, evening")
    other_preferences: list[str] = Field(default_factory=list, description="Autres souhaits qui ne rentrent dans aucune case (ex. faire des pauses)")
    ambiguities: list[str] = Field(default_factory=list, description="UNIQUEMENT une contrainte qu'on ne peut pas placer dans le temps (ex. 'pas dispo un jour' sans dire lequel)")

class PreferenceExtraction(BaseModel):
    """Résultat renvoyé au graphe : préférences mises à jour + questions éventuelles."""

    preferences: StudentPreferences
    clarification_questions: list[str] = Field(default_factory=list)
    understood: list[str] = Field(default_factory=list)  # résumé lisible, à montrer à l'étudiant

    @property
    def needs_clarification(self) -> bool:
        return bool(self.clarification_questions)


EXTRACTION_PROMPT = """Tu extrais des contraintes de révision à partir du message d'un étudiant.
Période de révision : du {start} au {end}.
Matières sélectionnées : {subjects}.

Cases disponibles :
- unavailability : un jour (ou un créneau) où l'étudiant n'est PAS disponible.
- difficult_subjects : matières jugées difficiles ou à travailler davantage.
- preferred_periods : moments où il PRÉFÈRE réviser : "morning", "afternoon" ou "evening".
- excluded_periods : moments où il refuse de réviser TOUS les jours : "morning", "afternoon" ou "evening".
- other_preferences : tout autre souhait (pauses, rythme…), recopié en quelques mots.
- ambiguities : UNIQUEMENT si une indisponibilité ne peut pas être placée (jour ou date manquant).

Règles :
- Une préférence n'est JAMAIS une ambiguïté : range-la dans preferred_periods ou other_preferences.
- Matin = morning, après-midi = afternoon, soir/soirée = evening. Ne demande pas d'heures précises.
- Jour cité sans date ("samedi") : mets le jour en anglais ("saturday").
- "chaque mardi", "tous les mardis", une activité régulière : recurring = true.
- Pas d'heure précisée pour une indisponibilité : laisse start_time et end_time vides (journée entière).
- N'invente rien.
- « midi », « pause déjeuner » ou « déjeuner » signifie uniquement
  la plage 12:30–14:00.
- Ce n'est jamais synonyme de « l'après-midi ».
- Si le message donne des heures précises, crée une indisponibilité
  avec ces heures dans `unavailability`.
- Utilise `excluded_periods` uniquement si la personne refuse toute
  une période, par exemple « tout l'après-midi ».
- Sans jour précisé, demande confirmation OU applique la règle
  explicitement définie pour le projet.

Exemples :
- "je préfère travailler l'après-midi" -> preferred_periods = ["afternoon"]
- "je bosse mieux le matin" -> preferred_periods = ["morning"]
- "jamais le soir" -> excluded_periods = ["evening"]
- "pas dispo samedi" -> unavailability = [{{"day": "saturday"}}]
- "sport le mardi de 18h à 20h" -> unavailability = [{{"day": "tuesday", "start_time": "18:00", "end_time": "20:00", "recurring": true, "reason": "sport"}}]
- "j'aime faire des pauses" -> other_preferences = ["faire des pauses"]
- "je ne suis pas dispo un jour la semaine prochaine" -> ambiguities = ["Quel jour n'es-tu pas disponible ?"]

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


PERIOD_WORDS = {
    "morning": ("morning", "matin", "matinee"),
    "afternoon": ("afternoon", "apres-midi", "apres midi", "aprem", "aprem's"),
    "evening": ("evening", "soir", "soiree", "night", "nuit"),
}
PERIOD_FR = {"morning": "le matin", "afternoon": "l'après-midi", "evening": "le soir"}


def _normalize_period(word: str) -> Optional[str]:
    """« après-midi », « Afternoon », « le soir »… -> morning / afternoon / evening."""
    target = _strip_accents(word).strip()
    for period, words in PERIOD_WORDS.items():
        if any(w in target for w in words):
            return period
    return None


_NEGATION = re.compile(r"\b(jamais|pas|evite|eviter|sans|aucun|refuse)\b")
_PREFERENCE = re.compile(r"(prefer|prefere|preferen|mieux|plutot|aime|ideal|favori)")
_DAY_OR_DATE = re.compile(r"\b(" + "|".join(WEEKDAYS_FR + WEEKDAYS) + r")s?\b|\d{1,2}[/-]\d{1,2}|\d{4}-\d{2}-\d{2}")


def detect_periods_in_text(text: str) -> tuple[list[str], list[str]]:
    """Filet de sécurité déterministe : repère « je préfère l'après-midi » ou
    « jamais le soir » dans le texte brut, sans dépendre du LLM.

    Une phrase qui cite un jour ou une date (« pas dispo samedi après-midi »)
    est ignorée ici : c'est une indisponibilité ponctuelle, traitée par le LLM.
    Renvoie (moments préférés, moments refusés).
    """
    preferred: list[str] = []
    excluded: list[str] = []
    for chunk in re.split(r"[.;!?\n]|,|\bet\b|\bmais\b", _strip_accents(text)):
        period = _normalize_period(chunk)
        if period is None or _DAY_OR_DATE.search(chunk):
            continue
        if _NEGATION.search(chunk):
            if period not in excluded:
                excluded.append(period)
        elif _PREFERENCE.search(chunk) and period not in preferred:
            preferred.append(period)
    return preferred, excluded


def _excluded_period_unavailability(period: str) -> list[Unavailability]:
    """Un moment refusé tous les jours devient 7 indisponibilités hebdomadaires."""
    start, end = PERIOD_HOURS[period]
    return [
        Unavailability(weekday=day, all_day=False, start_time=start, end_time=end,
                       kind="personal", reason=f"refuse de réviser {PERIOD_FR[period]}")
        for day in WEEKDAYS
    ]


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
    questions: list[str] = []
    understood: list[str] = []
    new_unav = list(preferences.unavailability)

    # Moments préférés (préférence douce) et refusés (contrainte)
    preferred = list(preferences.preferred_periods)
    excluded: list[str] = []
    for word in extracted.preferred_periods:
        period = _normalize_period(word)
        if period and period not in preferred:
            preferred.append(period)
    for word in extracted.excluded_periods:
        period = _normalize_period(word)
        if period and period not in excluded:
            excluded.append(period)

    for item in extracted.unavailability:
        # Un « jour » qui est en fait un moment (« afternoon ») = moment refusé
        period = _normalize_period(item.day) if _weekday_index(item.day) is None else None
        if period and not _looks_like_date(item.day):
            if period not in excluded:
                excluded.append(period)
            continue
        resolved = _resolve_unavailability(item, preferences, questions)
        if resolved is not None:
            new_unav.append(resolved)
            understood.append(_describe_unavailability(resolved))

    preferred = [p for p in preferred if p not in excluded]
    for period in excluded:
        new_unav.extend(_excluded_period_unavailability(period))
        start, end = PERIOD_HOURS[period]
        understood.append(f"Pas de révision {PERIOD_FR[period]} ({start:%H:%M}–{end:%H:%M}), tous les jours.")
    for period in preferred:
        if period not in preferences.preferred_periods:
            understood.append(f"Tu préfères réviser {PERIOD_FR[period]} (le planning le favorisera, sans l'imposer).")

    difficult = list(preferences.difficult_subjects)
    for name in extracted.difficult_subjects:
        sid = _match_subject(name, subject_names)
        if sid is None:
            questions.append(f"Je ne trouve pas la matière « {name} ». Laquelle veux-tu dire ?")
        elif sid not in preferences.selected_subjects:
            questions.append(f"« {name} » n'est pas dans tes matières sélectionnées. Veux-tu l'ajouter ?")
        elif sid not in difficult:
            difficult.append(sid)
            understood.append(f"Matière difficile : {subject_names.get(sid, sid)}.")

    for other in extracted.other_preferences:
        understood.append(f"Noté (non pris en compte automatiquement) : {other}.")

    # Une « ambiguïté » qui parle d'un moment déjà compris n'en est pas une
    captured = set(preferred) | set(excluded)
    for question in extracted.ambiguities:
        if _normalize_period(question) in captured:
            continue
        questions.append(question)

    data = preferences.model_dump()
    data.update(unavailability=new_unav, difficult_subjects=difficult, preferred_periods=preferred)
    try:
        updated = StudentPreferences.model_validate(data)
    except ValidationError as err:
        questions.append(f"Certaines contraintes sont incohérentes : {err.errors()[0]['msg']}")
        updated, understood = preferences, []
    return PreferenceExtraction(preferences=updated, clarification_questions=questions, understood=understood)


def _looks_like_date(text: str) -> bool:
    try:
        date.fromisoformat(text.strip())
        return True
    except ValueError:
        return False


def _describe_unavailability(u: Unavailability) -> str:
    hours = "toute la journée" if u.all_day else f"de {u.start_time:%H:%M} à {u.end_time:%H:%M}"
    reason = f" ({u.reason})" if u.reason else ""
    if u.weekday:
        return f"Indisponible chaque {WEEKDAYS_FR[WEEKDAYS.index(u.weekday)]} {hours}{reason}."
    if u.end_date and u.end_date != u.start_date:
        return f"Indisponible du {u.start_date:%d/%m} au {u.end_date:%d/%m}{reason}."
    return f"Indisponible le {WEEKDAYS_FR[u.start_date.weekday()]} {u.start_date:%d/%m} {hours}{reason}."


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
        from src.config import OLLAMA_BASE_URL, OLLAMA_PREFERENCES_MODEL
        llm = ChatOllama(model=OLLAMA_PREFERENCES_MODEL, base_url=OLLAMA_BASE_URL, temperature=0)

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
            # Filet de sécurité : moments de la journée repérés directement dans le texte
            preferred, excluded = detect_periods_in_text(text)
            extracted = extracted.model_copy(update={
                "preferred_periods": list(extracted.preferred_periods) + preferred,
                "excluded_periods": list(extracted.excluded_periods) + excluded,
            })
            return apply_extraction(extracted, preferences, subject_names)
        except (ValidationError, ValueError, TypeError):
            continue  # sortie mal formée : on retente une fois
    return PreferenceExtraction(
        preferences=preferences,
        clarification_questions=["Je n'ai pas réussi à interpréter ton message. Peux-tu reformuler, ou utiliser le formulaire ?"],
    )
