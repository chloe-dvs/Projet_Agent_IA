"""Formulaire de préférences (P2).

Deux parties :
- des fonctions « pures » (semestres, emploi du temps, conversion du tableau de
  plages), testées dans tests/test_preferences_form.py ;
- `render_preferences_form`, l'affichage Streamlit, qui renvoie les réponses
  brutes ; app.py construit ensuite le StudentPreferences.

Emploi du temps : UN seul fichier .ics, étiqueté selon les cases cochées.
La partie non importée est estimée par un tableau de plages hebdomadaires,
étiquetées elles aussi :

    Cases cochées     | Fichier importé | Tableau demandé pour estimer...
    cours + perso     | complet         | rien
    perso seule       | personnel       | les cours        (kind="academic")
    cours seule       | cours           | le personnel     (kind="personal")
    aucune            | aucun           | tout             (kind="complete")
"""

import math
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Optional

from src.memory.student_memory import DEFAULT_BASE_DIR, _student_dir
from src.schemas import Exam, Unavailability

SEMESTERS = ("S8", "S9", "S10")
DAYS_FR = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
WEEKDAYS_EN = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

HABIT_QUESTIONS = {
    "urgency": "Je préfère travailler au plus proche d'un examen.",
    "difficulty": "Quand je révise, je commence par les matières où je suis le moins à l'aise.",
    "regularity": "J'aime réviser aux mêmes heures, avec une routine fixe.",
    "balance": "Je préfère avancer un peu sur toutes mes matières plutôt que beaucoup sur une seule.",
    "flexibility": "Mes disponibilités changent souvent d'une semaine à l'autre.",
}

TABLE_PROMPTS = {
    "academic": "Tu n'as pas importé tes cours : indique tes créneaux de cours habituels, semaine type.",
    "personal": "Tu n'as pas importé ton emploi du temps personnel : indique tes indisponibilités "
                "personnelles habituelles (sport, job, trajets…), semaine type.",
    "complete": "Sans emploi du temps importé, indique toutes tes plages indisponibles habituelles "
                "(cours et personnel), semaine type.",
}


# ---------------------------------------------------------------------------
# Fonctions pures (testables sans Streamlit)
# ---------------------------------------------------------------------------

def subject_semester(subject_id: str) -> Optional[str]:
    """Semestre d'une matière, lu dans son identifiant.

    Règle : premier nombre APRÈS le préfixe « 2IA » (sinon le 2 de 2IA serait pris).
    Ex. 2IA-8.2.1 -> S8 ; 2IA-IASD-9.3.1 -> S9 ; 2IACOGNIT_10_1-1 -> S10.
    """
    sid = subject_id.upper()
    rest = sid[3:] if sid.startswith("2IA") else sid
    match = re.search(r"\d+", rest)
    if not match:
        return None
    semester = f"S{int(match.group())}"
    return semester if semester in SEMESTERS else None


def subjects_by_semester(subject_ids) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {s: [] for s in SEMESTERS}
    for sid in subject_ids:
        semester = subject_semester(sid)
        if semester:
            groups[semester].append(sid)
    return groups


def imported_kind(has_academic: bool, has_personal: bool) -> Optional[str]:
    """Ce que contient le fichier importé, selon les cases cochées."""
    if has_academic and has_personal:
        return "complete"
    if has_academic:
        return "academic"
    if has_personal:
        return "personal"
    return None


def approximation_kind(has_academic: bool, has_personal: bool) -> Optional[str]:
    """Ce que le tableau de plages doit estimer (la partie non importée)."""
    if has_academic and has_personal:
        return None
    if has_academic:
        return "personal"
    if has_personal:
        return "academic"
    return "complete"


def _is_empty(value) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value)) or value == ""


_TIME_PATTERN = re.compile(r"^\s*(\d{1,2})\s*(?:[:h]\s*(\d{1,2})?)?(?::\d{1,2}(?:\.\d+)?)?\s*$", re.IGNORECASE)


def _to_time(value) -> time:
    """Lit une heure, quel que soit le format renvoyé par le tableau ou saisi.

    Accepte : objet time/datetime, "8h", "8h30", "08:00", "08:00:00",
    "08:00:00.000" (format renvoyé par le tableau Streamlit), durée depuis minuit.
    """
    if isinstance(value, time):
        return value
    if isinstance(value, datetime):          # inclut pandas.Timestamp
        return value.time()
    if isinstance(value, timedelta):         # inclut pandas.Timedelta
        minutes = int(value.total_seconds() // 60)
        if 0 <= minutes < 24 * 60:
            return time(minutes // 60, minutes % 60)
    if isinstance(value, str):
        match = _TIME_PATTERN.match(value)
        if match:
            hours, minutes = int(match.group(1)), int(match.group(2) or 0)
            if hours < 24 and minutes < 60:
                return time(hours, minutes)
    raise ValueError(f"heure illisible : {value!r}")


def rows_to_unavailability(rows: list[dict], kind: str) -> tuple[list[Unavailability], list[str]]:
    """Convertit les lignes du tableau (Jour / Début / Fin) en indisponibilités récurrentes.

    Renvoie (indisponibilités, erreurs). Les lignes entièrement vides sont ignorées.
    """
    result: list[Unavailability] = []
    errors: list[str] = []
    for i, row in enumerate(rows, start=1):
        day, start, end = row.get("Jour"), row.get("Début"), row.get("Fin")
        if all(_is_empty(v) for v in (day, start, end)):
            continue
        if _is_empty(day) or _is_empty(start) or _is_empty(end):
            errors.append(f"Ligne {i} : renseigne le jour, l'heure de début et l'heure de fin.")
            continue
        if day not in DAYS_FR:
            errors.append(f"Ligne {i} : jour inconnu « {day} ».")
            continue
        try:
            start_t, end_t = _to_time(start), _to_time(end)
        except ValueError:
            errors.append(f"Ligne {i} : heure illisible.")
            continue
        if end_t <= start_t:
            errors.append(f"Ligne {i} ({day}) : l'heure de fin doit être après l'heure de début.")
            continue
        result.append(Unavailability(
            weekday=WEEKDAYS_EN[DAYS_FR.index(day)], all_day=False,
            start_time=start_t, end_time=end_t, kind=kind, reason="estimation (formulaire)",
        ))
    return result, errors


FIELD_LABELS = {
    "selected_subjects": "Matières à réviser",
    "difficult_subjects": "Matières difficiles",
    "start_date": "Début des révisions",
    "end_date": "Fin des révisions",
    "max_daily_hours": "Heures maximum par jour",
    "session_duration": "Durée d'une séance",
    "earliest_time": "Heure de début au plus tôt",
    "latest_time": "Heure de fin au plus tard",
    "unavailability": "Tableau des indisponibilités",
    "habits": "Ta façon de travailler",
    "calendar_path": "Emploi du temps",
    "calendar_kind": "Emploi du temps",
}


def format_validation_error(exc) -> list[str]:
    """Transforme une ValidationError Pydantic en phrases lisibles par l'étudiant."""
    messages: list[str] = []
    for err in exc.errors():
        loc = err.get("loc", ())
        label = FIELD_LABELS.get(str(loc[0])) if loc else None
        kind = err.get("type", "")
        if kind == "value_error":
            text = err["msg"].removeprefix("Value error, ")
        elif kind == "missing":
            text = f"{label or loc[-1]} : à renseigner."
        elif kind == "too_short" and loc and loc[0] == "selected_subjects":
            text = "Sélectionne au moins une matière à réviser."
        elif kind in {"greater_than", "greater_than_equal", "less_than", "less_than_equal"}:
            text = f"{label or loc[-1]} : valeur hors des limites autorisées."
        else:
            text = f"{label or 'Formulaire'} : valeur invalide."
        if label and kind == "value_error" and loc and loc[0] == "unavailability":
            text = f"{label} — {text}"
        if text not in messages:
            messages.append(text)
    return messages


TABLE_COLUMNS = ("Jour", "Début", "Fin", "Supprimer")


def clean_table_rows(rows: list[dict]) -> list[dict]:
    """Retire les lignes cochées « Supprimer » et normalise les heures lisibles.

    Les heures illisibles sont laissées telles quelles : rows_to_unavailability
    signalera l'erreur à l'étudiant.
    """
    kept = []
    for row in rows:
        if row.get("Supprimer") is True:
            continue
        clean = {"Jour": row.get("Jour"), "Début": row.get("Début"), "Fin": row.get("Fin"), "Supprimer": False}
        for col in ("Début", "Fin"):
            if not _is_empty(clean[col]):
                try:
                    clean[col] = _to_time(clean[col])
                except ValueError:
                    pass
        kept.append(clean)
    return kept


def _render_unavailability_table(approx: str) -> list[dict]:
    """Tableau Jour / Début / Fin avec suppression explicite des lignes.

    Les lignes sont gardées dans st.session_state ; le tableau est reconstruit
    (nouvelle clé) après chaque suppression.
    """
    import pandas as pd
    import streamlit as st

    store, version_key = f"rows_{approx}", f"rows_{approx}_version"
    st.session_state.setdefault(store, [])
    st.session_state.setdefault(version_key, 0)

    frame = pd.DataFrame(st.session_state[store], columns=list(TABLE_COLUMNS)).astype(
        {"Jour": "object", "Début": "object", "Fin": "object"})
    frame["Supprimer"] = frame["Supprimer"].fillna(False).astype(bool)
    table = st.data_editor(
        frame, num_rows="dynamic", hide_index=True,
        key=f"table_{approx}_{st.session_state[version_key]}",
        column_config={
            "Jour": st.column_config.SelectboxColumn("Jour", options=DAYS_FR, required=True),
            "Début": st.column_config.TimeColumn("Début", format="HH:mm", step=900),
            "Fin": st.column_config.TimeColumn("Fin", format="HH:mm", step=900),
            "Supprimer": st.column_config.CheckboxColumn("Supprimer", default=False),
        },
    )
    rows = table.to_dict("records")

    a, b = st.columns(2)
    if a.button("Supprimer les lignes cochées", key=f"del_{approx}"):
        st.session_state[store] = clean_table_rows(rows)
        st.session_state[version_key] += 1
        st.rerun()
    if b.button("Vider le tableau", key=f"clear_{approx}"):
        st.session_state[store] = []
        st.session_state[version_key] += 1
        st.rerun()

    # Une ligne cochée « Supprimer » n'est jamais prise en compte, même sans clic.
    return [r for r in rows if r.get("Supprimer") is not True]


def save_calendar_file(content: bytes, student_id: str, base_dir=DEFAULT_BASE_DIR) -> str:
    """Enregistre le .ics importé dans le dossier de l'étudiant et renvoie son chemin."""
    folder = _student_dir(student_id, base_dir)
    folder.mkdir(parents=True, exist_ok=True)
    path = Path(folder) / "calendar.ics"
    path.write_bytes(content)
    return str(path)


# ---------------------------------------------------------------------------
# Affichage Streamlit
# ---------------------------------------------------------------------------

def _toggle_semester(semester: str, ids: list[str]) -> None:
    """Case « Tout sélectionner » d'un semestre : remplit ou vide sa liste."""
    import streamlit as st

    st.session_state[f"subjects_{semester}"] = list(ids) if st.session_state[f"sem_{semester}"] else []


def render_preferences_form(names: dict[str, str]) -> dict:
    """Affiche le formulaire et renvoie les réponses (sans les valider)."""
    import streamlit as st

    answers: dict = {}
    ordered = sorted(names, key=lambda sid: (SEMESTERS.index(subject_semester(sid))
                                             if subject_semester(sid) else 99, sid))
    by_semester = subjects_by_semester(ordered)

    # 1. Profil et matières ---------------------------------------------------
    with st.container(border=True):
        st.subheader("1. Profil et matières")
        answers["student"] = st.text_input("Identifiant étudiant", "demo")
        st.write("**Matières à réviser**")
        st.caption("Ouvre la liste d'un semestre pour choisir tes matières, "
                   "ou coche « Tout » pour les prendre toutes (tu peux ensuite en retirer).")
        selected: list[str] = []
        for semester in SEMESTERS:
            ids = by_semester[semester]
            check_col, list_col = st.columns([1, 5])
            check_col.checkbox(f"Tout le {semester}", key=f"sem_{semester}",
                               on_change=_toggle_semester, args=(semester, ids))
            selected += list_col.multiselect(
                f"{semester} — {len(ids)} matières", ids, key=f"subjects_{semester}",
                format_func=lambda x: names[x], placeholder=f"Choisir des matières du {semester}…")
        answers["selected"] = selected
        answers["difficult"] = st.multiselect(
            "Matières difficiles pour toi", answers["selected"], format_func=lambda x: names[x])

    # 2. Période et contraintes de temps -----------------------------------
    with st.container(border=True):
        st.subheader("2. Période et contraintes")
        a, b = st.columns(2)
        answers["start"] = a.date_input("Début des révisions", date.today(), format="DD/MM/YYYY")
        answers["end"] = b.date_input("Fin des révisions", date.today() + timedelta(days=7), format="DD/MM/YYYY")
        a, b = st.columns(2)
        answers["hours"] = a.number_input("Heures maximum de travail par jour", .5, 12., 3., .5)
        answers["duration"] = b.selectbox("Durée idéale d'une séance (minutes)", [30, 60, 90, 120], index=1)
        a, b = st.columns(2)
        answers["early"] = a.time_input("Heure de début au plus tôt", time(8))
        answers["late"] = b.time_input("Heure de fin au plus tard", time(21))
        answers["mix"] = st.radio(
            "Sur une même journée, préfères-tu…",
            [True, False], horizontal=True,
            format_func=lambda x: "alterner entre plusieurs matières" if x else "te concentrer sur une seule matière",
        )

    # 3. Emploi du temps ------------------------------------------------------
    with st.container(border=True):
        st.subheader("3. Emploi du temps")
        st.write("As-tu un emploi du temps à importer ? Coche ce que contient ton fichier .ics "
                 "(les deux si c'est un emploi du temps complet).")
        a, b = st.columns(2)
        has_academic = a.checkbox("Emploi du temps des cours")
        has_personal = b.checkbox("Emploi du temps personnel")
        answers["calendar_kind"] = imported_kind(has_academic, has_personal)
        answers["calendar_bytes"] = None
        if answers["calendar_kind"]:
            label = {"complete": "complet (cours + personnel)", "academic": "des cours",
                     "personal": "personnel"}[answers["calendar_kind"]]
            uploaded = st.file_uploader(f"Fichier .ics — emploi du temps {label}", type=["ics"])
            answers["calendar_bytes"] = uploaded.getvalue() if uploaded else None

        approx = approximation_kind(has_academic, has_personal)
        answers["approx_kind"] = approx
        answers["approx_rows"] = []
        if approx:
            st.write(TABLE_PROMPTS[approx])
            st.caption("Une ligne par plage indisponible (« + » sous le tableau pour en ajouter). "
                       "Ex. : Lundi 08:00–16:00, puis Lundi 18:00–19:30. "
                       "Pour retirer une ligne : coche « Supprimer », puis clique sur le bouton.")
            answers["approx_rows"] = _render_unavailability_table(approx)

    # 4. Examens (saisie manuelle tant que les données académiques n'en ont pas)
    with st.container(border=True):
        st.subheader("4. Examens")
        exams = []
        for sid in answers["selected"]:
            if st.checkbox(f"Examen connu : {names[sid]}", key="exam" + sid):
                a, b = st.columns(2)
                day = a.date_input("Date examen", answers["end"], key="date" + sid, format="DD/MM/YYYY")
                hour = b.time_input("Heure examen", time(9), key="hour" + sid)
                exams.append(Exam(subject_ids=[sid], start=datetime.combine(day, hour)))
        answers["exams"] = exams

    # 5. Façon de travailler (persona) ----------------------------------------
    with st.container(border=True):
        st.subheader("5. Ta façon de travailler")
        st.caption("1 = pas du tout d'accord · 5 = tout à fait d'accord")
        answers["habits"] = {key: st.slider(text, 1, 5, 3, key="habit_" + key)
                             for key, text in HABIT_QUESTIONS.items()}

    # 6. Texte libre -----------------------------------------------------------
    answers["text"] = st.text_area(
        "Autre chose à signaler ? (texte libre)",
        placeholder="Ex. : je pars le week-end du 12, je préfère réviser le matin.")
    return answers
