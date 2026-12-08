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


def _to_time(value) -> time:
    if isinstance(value, time):
        return value
    if isinstance(value, datetime):
        return value.time()
    if isinstance(value, str):  # "18:30" ou "18h30"
        hours, _, minutes = value.strip().lower().replace("h", ":").partition(":")
        return time(int(hours), int(minutes or 0))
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
    import streamlit as st

    current = list(st.session_state.get("selected_subjects", []))
    if st.session_state[f"sem_{semester}"]:
        current += [sid for sid in ids if sid not in current]
    else:
        current = [sid for sid in current if sid not in ids]
    st.session_state["selected_subjects"] = current


def render_preferences_form(names: dict[str, str]) -> dict:
    """Affiche le formulaire et renvoie les réponses (sans les valider)."""
    import pandas as pd
    import streamlit as st

    answers: dict = {}
    ordered = sorted(names, key=lambda sid: (SEMESTERS.index(subject_semester(sid))
                                             if subject_semester(sid) else 99, sid))
    by_semester = subjects_by_semester(ordered)

    # 1. Profil et matières ---------------------------------------------------
    with st.container(border=True):
        st.subheader("1. Profil et matières")
        answers["student"] = st.text_input("Identifiant étudiant", "demo")
        st.caption("Cocher un semestre sélectionne toutes ses matières ; tu peux ensuite en retirer.")
        cols = st.columns(len(SEMESTERS))
        for col, semester in zip(cols, SEMESTERS):
            col.checkbox(f"{semester} ({len(by_semester[semester])} matières)", key=f"sem_{semester}",
                         on_change=_toggle_semester, args=(semester, by_semester[semester]))
        answers["selected"] = st.multiselect(
            "Matières à réviser", ordered, key="selected_subjects",
            format_func=lambda x: f"[{subject_semester(x) or '?'}] {names[x]}")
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
            st.caption("Une ligne par plage indisponible. Ex. : Lundi 08:00–16:00, puis Lundi 18:00–19:30.")
            table = st.data_editor(
                pd.DataFrame({"Jour": pd.Series(dtype="object"), "Début": pd.Series(dtype="object"),
                              "Fin": pd.Series(dtype="object")}),
                num_rows="dynamic", hide_index=True, key=f"table_{approx}",
                column_config={
                    "Jour": st.column_config.SelectboxColumn("Jour", options=DAYS_FR, required=True),
                    "Début": st.column_config.TimeColumn("Début", format="HH:mm", step=900),
                    "Fin": st.column_config.TimeColumn("Fin", format="HH:mm", step=900),
                },
            )
            answers["approx_rows"] = table.to_dict("records")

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
