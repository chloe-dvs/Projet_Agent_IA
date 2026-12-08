"""Lecture par règles du texte libre (P2) — déterministe, sans LLM.

Le texte est découpé en propositions. Chaque proposition est classée :
- INDISPONIBLE : négation ou occupation (« pas », « jamais », « j'ai foot »,
  « je travaille au restaurant », « je finis à 17h »…) ;
- DISPONIBLE   : « je suis disponible samedi », « je peux travailler… » ;
- PRÉFÉRENCE   : « je préfère », « je bosse mieux », « plutôt », « efficace » ;
- CONTEXTE     : seulement un jour, une heure ou un moment (« Chaque mardi, »),
  rattaché à la proposition voisine.

On en tire des indisponibilités exactes (jours, dates, heures), des moments
préférés, des jours explicitement disponibles et des matières difficiles.
Ce qui contient une intention d'indisponibilité mais aucune information de
temps (« pas dispo un jour cette semaine ») est laissé au LLM.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from typing import Optional

from src.schemas import PERIOD_HOURS, StudentPreferences, Unavailability

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WEEKDAYS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MONTHS_FR = ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
             "septembre", "octobre", "novembre", "decembre"]

# Plages des moments de la journée (le déjeuner suit la règle du projet : 12:30–14:00)
PERIODS = {**PERIOD_HOURS, "lunch": (time(12, 30), time(14, 0))}
PERIOD_PATTERNS = {
    "lunch": r"pause dejeuner|dejeuner|le midi|les midis|tous les midis",
    "morning": r"matin(?:ee)?s?",
    "afternoon": r"apres[- ]?midis?|aprems?",
    "evening": r"soir(?:ee)?s?",
}

NEGATION = re.compile(r"\b(pas|jamais|rien|aucun|aucune|ni)\b|\bn'|\bne\b")   # « ne … plus » : via « ne »
BUSY_CUE = re.compile(
    r"\b(indisponible|indispo|absent|absente|occupe|occupee|evite|eviter|refuse|"
    r"cours|tp|td|sport|foot|football|entrainement|match|rdv|rendez-vous|dentiste|medecin|"
    r"boulot|job|pars|vacances|finis|fini|termine|creneau|reunion)\b"
    r"|\b(travaille|bosse)\s+(au|a la|a l'|chez|en|dans)\b|\bdonne des cours\b|\bj'ai\b"
    r"|\bje (suis|serai) (au|a la|a l'|chez|en|dans)\b|\bje fais (du|de la|des)\b|\btoute la journee\b|\bstage\b")
AVAILABLE_CUE = re.compile(r"\b(disponible|dispo|libre|je peux|j'ai le temps)\b")
STRONG_ABSENCE = re.compile(r"\b(pas la|pas dispo|pas disponible|indisponible|indispo|absent|absente|"
                            r"ne suis pas|serai pas|occupe|occupee|pas libre)\b")
FREE_DAY_CUE = re.compile(r"\b(rien de prevu|pas de cours|aucun cours|rien ce jour|journee libre)\b")
PREFERENCE_CUE = re.compile(r"\b(prefere|preferer|preference|mieux|plutot|aime|aimerais|idealement|efficace|productif)\b")
EFFICIENCY_CUE = re.compile(r"\b(efficace|productif|concentre)\b")
DIFFICULTY_CUE = re.compile(
    r"\b(du mal|mal en|difficile|difficiles|difficulte|difficultes|galere|retravailler|revoir|davantage|"
    r"faible|lacune|lacunes|probleme|pose probleme|bloque|pas a l'aise|nul|nulle)\b")
EASE_CUE = re.compile(r"\b(a l'aise|facile|maitrise|maitrises|fort en|forte en|ca va)\b")

TIME_RX = r"(\d{1,2})\s*(?:h|:)\s*(\d{2})?"
SUBJECT_ALIASES = {"deep learning": "apprentissage profond", "reseau de neurones": "reseaux de neurones"}


def normalize(text: str) -> str:
    """Minuscules, sans accents, heures écrites au format « 12h30 »."""
    s = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")
    s = s.replace("’", "'").replace("–", "-").replace("—", "-")
    s = re.sub(r"\bmidi et demi(e)?\b", "12h30", s)
    s = re.sub(r"\bentre midi et (deux|2)\b", "entre 12h et 14h", s)
    s = re.sub(r"\bmidi et (deux|2)\b", "12h et 14h", s)
    s = re.sub(r"\b(de|a|entre|avant|apres|jusqu'a|des|vers)\s+midi\b", r"\1 12h", s)
    s = re.sub(r"\bminuit\b", "23h59", s)
    s = re.sub(r"\b(\d{1,2})\s*h\b", r"\1h", s)
    s = re.sub(r"\bjsuis\b", "je suis", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def _t(h: str, m: Optional[str]) -> Optional[time]:
    hour, minute = int(h), int(m or 0)
    if hour == 24 and minute == 0:
        return time(23, 59)
    if hour < 24 and minute < 60:
        return time(hour, minute)
    return None


@dataclass
class Temporal:
    """Informations de temps trouvées dans une proposition."""

    all_days: bool = False
    weekly: list[int] = field(default_factory=list)       # jours de semaine récurrents
    bare_days: list[int] = field(default_factory=list)    # « samedi » sans article : une date
    dates: list[date] = field(default_factory=list)
    intervals: list[tuple[time, time]] = field(default_factory=list)
    periods: list[str] = field(default_factory=list)

    @property
    def has_days(self) -> bool:
        return self.all_days or bool(self.weekly or self.bare_days or self.dates)

    @property
    def has_hours(self) -> bool:
        return bool(self.intervals or self.periods)

    @property
    def empty(self) -> bool:
        return not (self.has_days or self.has_hours)

    def extend(self, other: "Temporal") -> None:
        """Ajoute tout le contenu d'une autre proposition de contexte."""
        self.all_days = self.all_days or other.all_days
        self.weekly += other.weekly
        self.bare_days += other.bare_days
        self.dates += other.dates
        self.intervals += other.intervals
        self.periods += other.periods

    def absorb(self, other: "Temporal") -> None:
        """Complète avec le contexte d'une proposition voisine (sans écraser)."""
        if not self.has_days:
            self.all_days, self.weekly = other.all_days, list(other.weekly)
            self.bare_days, self.dates = list(other.bare_days), list(other.dates)
        if not self.intervals and not self.periods:
            self.intervals, self.periods = list(other.intervals), list(other.periods)
        elif not self.intervals and other.intervals:
            self.intervals = list(other.intervals)


@dataclass
class RuleResult:
    unavailability: list[Unavailability] = field(default_factory=list)
    preferred_periods: list[str] = field(default_factory=list)
    available_dates: set[date] = field(default_factory=set)
    difficult_subjects: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)   # intention d'indisponibilité sans temps
    covered_dates: set[date] = field(default_factory=set)  # dates touchées par une règle


# ---------------------------------------------------------------------------
# Découpage et lecture du temps
# ---------------------------------------------------------------------------

def split_clauses(s: str) -> list[str]:
    """Découpe en propositions sans casser « entre 12h30 et 14h15 »."""
    protected = re.sub(rf"(entre\s*{TIME_RX})\s*et\s*({TIME_RX})", r"\1 ET_ \4", s)
    protected = re.sub(r"\bdu (\d{1,2}) au (\d{1,2})\b", r"du \1 AU_ \2", protected)
    protected = re.sub(r"\bdu (lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche) au\b", r"du \1 AU_", protected)
    parts = re.split(r"[.;!?\n,()]|\bet\b|\bmais\b|\bc'est\b", protected)
    return [p.replace("ET_", "et").replace("AU_", "au").strip() for p in parts if p and p.strip()]


def _dates_in_period(prefs: StudentPreferences) -> list[date]:
    return [prefs.start_date + timedelta(days=i) for i in range((prefs.end_date - prefs.start_date).days + 1)]


def _date_from_day_number(n: int, prefs: StudentPreferences) -> Optional[date]:
    for d in _dates_in_period(prefs):
        if d.day == n:
            return d
    return None


def read_temporal(clause: str, prefs: StudentPreferences) -> Temporal:
    t = Temporal()
    c = clause

    # Jours : tous / semaine / week-end / plages de jours de semaine
    if re.search(r"\b(tous les jours|chaque jour|quotidien(nement)?|tous les (soirs|matins|midis|apres[- ]?midis)|"
                 r"les autres jours|toute la semaine|chaque soir|chaque matin)\b", c):
        t.all_days = True
    if re.search(r"\b(le|les|ce|chaque) ?week-?ends?\b", c):
        t.weekly += [5, 6]
    if re.search(r"\ben semaine\b", c):
        t.weekly += [0, 1, 2, 3, 4]
    m = re.search(r"\bdu (lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche) au "
                  r"(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)\b", c)
    if m:
        a, b = WEEKDAYS_FR.index(m.group(1)), WEEKDAYS_FR.index(m.group(2))
        t.weekly += list(range(a, b + 1)) if a <= b else []
        c = c.replace(m.group(0), " ")

    # Jours de semaine : « le/les/chaque/tous les mardi(s) » = récurrent ; « mardi » seul = une date
    for i, day in enumerate(WEEKDAYS_FR):
        for match in re.finditer(rf"(\b\w+\b\s)?\b{day}(s)?\b", c):
            article = (match.group(1) or "").strip()
            if match.group(2) or article in {"le", "les", "chaque", "tous", "la"}:
                t.weekly.append(i)
            else:
                t.bare_days.append(i)

    # Dates : « du 18 au 20 », « le 18 decembre », « 18/12 »
    for m in re.finditer(r"\bdu (\d{1,2})(?:/\d{1,2}| (?:" + "|".join(MONTHS_FR) + r"))? au (\d{1,2})(?:/\d{1,2})?\b", c):
        d1, d2 = _date_from_day_number(int(m.group(1)), prefs), _date_from_day_number(int(m.group(2)), prefs)
        if d1 and d2 and d1 <= d2:
            t.dates += [d1 + timedelta(days=k) for k in range((d2 - d1).days + 1)]
        c = c.replace(m.group(0), " ")
    for m in re.finditer(r"\ble (\d{1,2})\b(?!\s*(?:h|:|\d))", c):
        d = _date_from_day_number(int(m.group(1)), prefs)
        if d:
            t.dates.append(d)
        c = c.replace(m.group(0), " ")
    for m in re.finditer(r"\b(?:le )?(\d{1,2})(?: (" + "|".join(MONTHS_FR) + r")|/(\d{1,2}))\b", c):
        d = _date_from_day_number(int(m.group(1)), prefs)
        if d:
            t.dates.append(d)
        c = c.replace(m.group(0), " ")

    # Heures
    lo, hi = prefs.earliest_time, prefs.latest_time
    for m in re.finditer(rf"(?:entre|de|des)?\s*{TIME_RX}\s*(?:et|a|-|jusqu'a)\s*{TIME_RX}", c):
        a, b = _t(m.group(1), m.group(2)), _t(m.group(3), m.group(4))
        if a and b and a < b:
            t.intervals.append((a, b))
        c = c.replace(m.group(0), " ")
    for m in re.finditer(rf"\b(avant|jusqu'a|finis a|fini a|termine a|finit a)\s*{TIME_RX}", c):
        b = _t(m.group(2), m.group(3))
        if b and b > lo:
            t.intervals.append((lo, b))
        c = c.replace(m.group(0), " ")
    for m in re.finditer(rf"\b(apres|a partir de|des|passe)\s*{TIME_RX}", c):
        a = _t(m.group(2), m.group(3))
        if a and a < hi:
            t.intervals.append((a, hi))
        c = c.replace(m.group(0), " ")

    # Moments de la journée
    for period, pattern in PERIOD_PATTERNS.items():
        if re.search(rf"\b({pattern})\b", c):
            t.periods.append(period)
            if period == "lunch":
                c = re.sub(rf"\b({pattern})\b", " ", c)
    return t


# ---------------------------------------------------------------------------
# Construction des indisponibilités
# ---------------------------------------------------------------------------

def _hours(t: Temporal, prefs: StudentPreferences) -> list[Optional[tuple[time, time]]]:
    """Intervalles de la proposition, ramenés à la fenêtre ; [None] = journée entière."""
    spans = list(t.intervals) or [PERIODS[p] for p in t.periods]
    if not spans:
        return [None]
    out = []
    for a, b in spans:
        a, b = max(a, prefs.earliest_time), min(b, prefs.latest_time)
        if a < b:
            out.append((a, b))
    return out


def _unav(hours, reason, **day) -> Unavailability:
    if hours is None:
        return Unavailability(all_day=True, reason=reason, kind="personal", **day)
    return Unavailability(all_day=False, start_time=hours[0], end_time=hours[1],
                          reason=reason, kind="personal", **day)


def build_unavailability(t: Temporal, prefs: StudentPreferences, reason: str,
                         result: RuleResult) -> list[Unavailability]:
    hours_list = _hours(t, prefs)
    if not hours_list:
        return []
    out: list[Unavailability] = []
    period_dates = _dates_in_period(prefs)
    weekly = sorted(set(t.weekly) | (set(range(7)) if t.all_days else set()))
    if not t.has_days:
        if not t.has_hours:
            return []
        weekly = list(range(7))   # heures sans jour = tous les jours
    for wd in weekly:
        for h in hours_list:
            if h is None and t.all_days:
                continue           # « tous les jours » sans heure : pas une contrainte
            out.append(_unav(h, reason, weekday=WEEKDAYS[wd]))
        result.covered_dates |= {d for d in period_dates if d.weekday() == wd}
    for wd in sorted(set(t.bare_days) - set(weekly)):
        matches = [d for d in period_dates if d.weekday() == wd]
        if len(matches) == 1:
            for h in hours_list:
                out.append(_unav(h, reason, start_date=matches[0]))
            result.covered_dates.add(matches[0])
        elif not matches:
            result.questions.append(f"Il n'y a pas de {WEEKDAYS_FR[wd]} dans ta période de révision : de quel jour parles-tu ?")
        else:
            dates = ", ".join(d.strftime("%d/%m") for d in matches)
            result.questions.append(f"Plusieurs {WEEKDAYS_FR[wd]}s dans ta période ({dates}) : tous, ou un seul (lequel) ?")
    for d in sorted(set(t.dates)):
        for h in hours_list:
            out.append(_unav(h, reason, start_date=d))
        result.covered_dates.add(d)
    return out


# ---------------------------------------------------------------------------
# Matières difficiles
# ---------------------------------------------------------------------------

_STOP = {"introduction", "avancee", "avancees", "aux", "des", "les", "la", "le", "de", "du", "en", "et",
         "theorie", "theories", "pratique", "l'", "a", "au", "pour", "methodes", "bases", "principes"}


def _subject_keys(name: str) -> list[str]:
    n = normalize(name).replace("l'", "")
    words = [w for w in re.findall(r"[a-z]+", n) if w not in _STOP and len(w) > 2]
    keys = [" ".join(words[i:i + 2]) for i in range(len(words) - 1)]
    keys += [w for w in words if len(w) >= 8]
    return keys


def find_subjects(clause: str, subject_names: dict[str, str], selected: list[str]) -> list[str]:
    c = clause
    for alias, target in SUBJECT_ALIASES.items():
        c = c.replace(alias, target)
    c = c.replace("l'", "")
    words = [w for w in re.findall(r"[a-z]+", c) if len(w) >= 5 and w not in _STOP]
    found = []
    for sid in selected:
        name = subject_names.get(sid, sid)
        keys = _subject_keys(name)
        name_words = re.findall(r"[a-z]+", normalize(name))
        # nom complet / mots distinctifs, ou abréviation (« bayes » pour « bayesian »)
        if any(key in c for key in keys) or any(
                nw.startswith(w) and nw not in _STOP and len(nw) >= 5 for w in words for nw in name_words):
            found.append(sid)
    return found


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------

def parse_rules(text: str, prefs: StudentPreferences, subject_names: dict[str, str]) -> RuleResult:
    result = RuleResult()
    s = normalize(text)
    if not s:
        return result

    # Matières difficiles : propositions (sans couper sur « et », pour les listes)
    previous_ease = False
    for sentence in re.split(r"[.;!?\n,]|\bmais\b|\bc'est\b", s):
        contrast = previous_ease and bool(NEGATION.search(sentence)) and not EASE_CUE.search(sentence)
        previous_ease = bool(EASE_CUE.search(sentence))
        if (DIFFICULTY_CUE.search(sentence) or contrast) and not EASE_CUE.search(sentence):
            subjects = find_subjects(sentence, subject_names, prefs.selected_subjects)
            for sid in subjects:
                if sid not in result.difficult_subjects:
                    result.difficult_subjects.append(sid)
            if not subjects and re.search(r"\b(en|matiere|matieres|cours de|module)\b", sentence) \
                    and not re.search(r"\b(toutes|tout)\b", sentence):
                result.questions.append("Je ne retrouve pas cette matière parmi celles que tu as choisies : laquelle est-ce ?")

    clauses = split_clauses(s)
    pending = Temporal()          # contexte en attente (« Chaque mardi, »)
    last_busy: Optional[tuple[Temporal, str, int]] = None   # dernière indisponibilité construite
    built: list[tuple[Temporal, str]] = []

    for clause in clauses:
        t = read_temporal(clause, prefs)
        negated = bool(NEGATION.search(clause))
        preference = bool(PREFERENCE_CUE.search(clause))
        available = (bool(AVAILABLE_CUE.search(clause)) and not negated) or bool(FREE_DAY_CUE.search(clause))
        busy = (negated or bool(BUSY_CUE.search(clause))) and not available
        # Un horaire précis sans autre intention décrit une occupation (« le jeudi, musique 19h-21h »)
        if not (busy or available or preference) and t.intervals and t.has_days:
            busy = True
        about_subject = (DIFFICULTY_CUE.search(clause) or EASE_CUE.search(clause)
                         or find_subjects(clause, subject_names, prefs.selected_subjects))
        if about_subject and not (t.has_days or t.intervals):
            continue                                  # phrase sur une matière, pas sur l'agenda

        if preference and EFFICIENCY_CUE.search(clause) and negated:
            continue                                  # « pas efficace le matin » : rien d'imposé
        if preference and not (negated and t.intervals):
            if t.empty:
                t.absorb(pending)
            for p in t.periods:
                if p in ("morning", "afternoon", "evening") and p not in result.preferred_periods:
                    result.preferred_periods.append(p)
            pending = Temporal()
            continue
        if available:
            t.absorb(pending)
            for d in _dates_in_period(prefs):
                if d.weekday() in t.weekly or d.weekday() in t.bare_days or d in t.dates:
                    result.available_dates.add(d)
            pending = Temporal()
            continue
        if busy:
            if pending.has_days and t.has_days and not pending.has_hours:
                t.weekly += pending.weekly; t.bare_days += pending.bare_days; t.dates += pending.dates
                t.all_days = t.all_days or pending.all_days
            t.absorb(pending)
            pending = Temporal()
            if t.empty:
                # Intention claire d'absence sans jour ni heure : à préciser (LLM ou question).
                # « c'est mon créneau sport » après une contrainte = simple motif.
                if last_busy is None and STRONG_ABSENCE.search(clause):
                    result.unresolved.append(clause)
                continue
            built.append((t, clause))
            last_busy = (t, clause, len(built) - 1)
            continue
        # Proposition de contexte seul
        if t.empty:
            continue
        if last_busy is not None and not pending.has_days and not pending.has_hours:
            prev, _, index = last_busy
            if t.has_days and not t.has_hours and prev.has_days:
                prev.weekly += t.weekly; prev.bare_days += t.bare_days; prev.dates += t.dates
                prev.all_days = prev.all_days or t.all_days
                continue
            if t.intervals and not prev.intervals:
                prev.intervals = list(t.intervals)
                prev.periods = [p for p in prev.periods if p != "lunch"]
                if not prev.has_days and t.has_days:
                    prev.absorb(t)
                continue
        pending.extend(t)
        last_busy = None

    for t, clause in built:
        result.unavailability += build_unavailability(t, prefs, _reason(clause), result)
    return result


_REASONS = ["sport", "foot", "entrainement", "dentiste", "medecin", "rendez-vous", "rdv", "cours particuliers",
            "cours", "tp", "restaurant", "supermarche", "travail", "dejeuner"]


def _reason(clause: str) -> str:
    for word in _REASONS:
        if re.search(rf"\b{word}\b", clause):
            return word
    return "texte libre"
