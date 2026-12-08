import json
from datetime import date, time
from pathlib import Path

import pytest

from src.personas.matching import derive_style, match_persona
from src.schemas import StudentPreferences
from src.ui.preferences_form import (
    approximation_kind,
    imported_kind,
    rows_to_unavailability,
    save_calendar_file,
    subject_semester,
    subjects_by_semester,
)


# --- Semestres ----------------------------------------------------------------

@pytest.mark.parametrize("subject_id, expected", [
    ("2IA-8.2.1", "S8"),
    ("2IA-IL-8.5.2", "S8"),
    ("2IA-IASD-9.3.1", "S9"),
    ("2IA-IL-9.7.1", "S9"),
    ("2IACOGNIT_10_1-1", "S10"),
    ("2IAIAIL_IASD_10_1CON-2", "S10"),
    ("2IAIASD_10_2DEEP-1", "S10"),
    ("BAYES", None),
])
def test_subject_semester(subject_id, expected):
    assert subject_semester(subject_id) == expected


def test_every_real_subject_has_a_semester():
    """Toutes les matières extraites par P1 doivent tomber dans S8, S9 ou S10."""
    path = Path("output/academic_data.json")
    if not path.exists():
        pytest.skip("output/academic_data.json absent")
    data = json.loads(path.read_text(encoding="utf-8"))
    ids = [s["id"] for m in data["modules"] for s in m["subjects"]]
    groups = subjects_by_semester(ids)
    assert sum(len(v) for v in groups.values()) == len(ids)


# --- Emploi du temps : les 4 cas -------------------------------------------

@pytest.mark.parametrize("academic, personal, imported, approx", [
    (True, True, "complete", None),
    (False, True, "personal", "academic"),
    (True, False, "academic", "personal"),
    (False, False, None, "complete"),
])
def test_calendar_cases(academic, personal, imported, approx):
    assert imported_kind(academic, personal) == imported
    assert approximation_kind(academic, personal) == approx


def test_rows_to_unavailability_example():
    """Exemple : lundi indisponible 8h-16h et 18h-19h30."""
    rows = [
        {"Jour": "Lundi", "Début": time(8), "Fin": time(16)},
        {"Jour": "Lundi", "Début": "18:00", "Fin": "19h30"},
        {"Jour": None, "Début": None, "Fin": None},           # ligne vide ignorée
    ]
    unav, errors = rows_to_unavailability(rows, "academic")
    assert errors == []
    assert [(u.weekday, u.start_time, u.end_time, u.kind) for u in unav] == [
        ("monday", time(8), time(16), "academic"),
        ("monday", time(18), time(19, 30), "academic"),
    ]


@pytest.mark.parametrize("value, expected", [
    ("08:00:00", time(8)),            # format renvoyé par le tableau Streamlit
    ("18:30:00.000", time(18, 30)),
    ("08:00", time(8)),
    ("8h", time(8)),
    ("8h30", time(8, 30)),
    ("19H30", time(19, 30)),
    (" 9 h ", time(9)),
])
def test_time_formats_accepted(value, expected):
    unav, errors = rows_to_unavailability([{"Jour": "Lundi", "Début": value, "Fin": "23:59:00"}], "personal")
    assert errors == [] and unav[0].start_time == expected


@pytest.mark.parametrize("value", ["25:00", "8h75", "midi", "12:30:00:00"])
def test_time_formats_rejected(value):
    _, errors = rows_to_unavailability([{"Jour": "Lundi", "Début": value, "Fin": "23:00"}], "personal")
    assert errors == ["Ligne 1 : heure illisible."]


def test_time_from_pandas_types():
    import pandas as pd
    rows = [{"Jour": "Mardi", "Début": pd.Timestamp("2026-01-01 18:00"), "Fin": pd.Timedelta(hours=20)}]
    unav, errors = rows_to_unavailability(rows, "personal")
    assert errors == [] and (unav[0].start_time, unav[0].end_time) == (time(18), time(20))


def test_rows_to_unavailability_errors():
    rows = [
        {"Jour": "Mardi", "Début": time(10), "Fin": None},
        {"Jour": "Mardi", "Début": time(12), "Fin": time(11)},
        {"Jour": "Funday", "Début": time(8), "Fin": time(9)},
    ]
    unav, errors = rows_to_unavailability(rows, "personal")
    assert unav == [] and len(errors) == 3


def test_calendar_path_and_kind_go_together(tmp_path):
    base = {"selected_subjects": ["A"], "start_date": date(2026, 12, 7), "end_date": date(2026, 12, 13)}
    path = save_calendar_file(b"BEGIN:VCALENDAR\nEND:VCALENDAR\n", "student_001", base_dir=tmp_path)
    prefs = StudentPreferences(**base, calendar_path=path, calendar_kind="complete")
    assert prefs.calendar_path == path
    with pytest.raises(ValueError):
        StudentPreferences(**base, calendar_path=path)    # fichier sans étiquette


# --- Persona : réponses d'habitudes ----------------------------------------

@pytest.mark.parametrize("habits, expected", [
    ({}, ("balanced", "flexible")),
    ({"urgency": 5}, ("deadline", "flexible")),
    ({"difficulty": 5, "urgency": 4}, ("weakness", "flexible")),
    ({"regularity": 4, "flexibility": 2}, ("balanced", "structured")),
    ({"urgency": 4, "balance": 4}, ("balanced", "flexible")),   # égalité -> balanced
])
def test_derive_style(habits, expected):
    assert derive_style(habits) == expected


@pytest.mark.parametrize("habits, mix, expected", [
    ({"urgency": 5, "difficulty": 2, "regularity": 3, "balance": 2, "flexibility": 3}, False, "deadline_driven"),
    ({"urgency": 2, "difficulty": 5, "regularity": 3, "balance": 3, "flexibility": 3}, False, "improvement_focused"),
    ({"urgency": 3, "difficulty": 3, "regularity": 5, "balance": 3, "flexibility": 1}, False, "structured"),
    ({"urgency": 3, "difficulty": 3, "regularity": 1, "balance": 3, "flexibility": 5}, False, "flexible"),
    ({"urgency": 3, "difficulty": 3, "regularity": 3, "balance": 5, "flexibility": 3}, True, "balanced"),
    ({k: 3 for k in ("urgency", "difficulty", "regularity", "balance", "flexibility")}, True, "balanced"),
])
def test_match_persona_from_form_answers(habits, mix, expected):
    """Cas réel du formulaire : priority/organization déduits, puis matching."""
    priority, style = derive_style(habits)
    prefs = StudentPreferences(
        selected_subjects=["A", "B", "C"], start_date=date(2026, 12, 7), end_date=date(2026, 12, 18),
        habits=habits, mix_subjects=mix, priority=priority, organization_style=style)
    assert match_persona(prefs).id == expected


# --- Messages d'erreur lisibles ----------------------------------------------

def test_format_validation_error_is_readable():
    from pydantic import ValidationError
    from src.ui.preferences_form import format_validation_error

    cases = [
        (dict(selected_subjects=[]), "Sélectionne au moins une matière"),
        (dict(selected_subjects=["A"], max_daily_hours=0.5), "ne rentre pas"),
        (dict(selected_subjects=["A"], start_date=date(2026, 12, 18), end_date=date(2026, 12, 9)), "date de fin"),
        (dict(selected_subjects=["A"], difficult_subjects=["B"]), "matière difficile"),
    ]
    for overrides, expected in cases:
        data = {"start_date": date(2026, 12, 9), "end_date": date(2026, 12, 18), **overrides}
        with pytest.raises(ValidationError) as info:
            StudentPreferences(**data)
        messages = format_validation_error(info.value)
        assert any(expected in m for m in messages), messages
        assert not any("pydantic" in m or "Value error" in m for m in messages)


def test_clean_table_rows_removes_checked_and_normalizes_times():
    from src.ui.preferences_form import clean_table_rows
    rows = [
        {"Jour": "Lundi", "Début": "08:00:00.000", "Fin": "16:00:00.000", "Supprimer": False},
        {"Jour": "Mardi", "Début": time(18), "Fin": time(20), "Supprimer": True},
        {"Jour": "Jeudi", "Début": "midi", "Fin": None, "Supprimer": None},
    ]
    kept = clean_table_rows(rows)
    assert [r["Jour"] for r in kept] == ["Lundi", "Jeudi"]
    assert kept[0]["Début"] == time(8) and kept[0]["Fin"] == time(16)
    assert kept[1]["Début"] == "midi"          # laissé tel quel : l'erreur sera signalée
