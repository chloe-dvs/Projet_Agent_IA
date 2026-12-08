from datetime import date

import pytest

from src.personas.matching import (
    explain_persona,
    get_persona_weights,
    load_personas,
    match_persona,
)
from src.schemas import PERSONA_CRITERIA, StudentPreferences


def _prefs(**overrides) -> StudentPreferences:
    data = {
        "selected_subjects": ["BAYES", "RAG", "GRAPHS", "OPTIM"],
        "start_date": date(2026, 12, 7),
        "end_date": date(2026, 12, 18),
    }
    data.update(overrides)
    return StudentPreferences(**data)


# Profils synthétiques étiquetés : (description, préférences, persona attendu).
# Ils servent aussi à mesurer la précision du matching (évaluation du projet).
LABELLED_PROFILES = [
    ("Réponses par défaut", {}, "balanced"),
    ("Examens imminents, travaille sous pression",
     {"priority": "deadline", "habits": {"urgency": 5}}, "deadline_driven"),
    ("Priorité deadline sans autre indice", {"priority": "deadline"}, "deadline_driven"),
    ("Veut combler ses lacunes", {"priority": "weakness", "habits": {"difficulty": 5}}, "improvement_focused"),
    ("Beaucoup de matières difficiles",
     {"priority": "weakness", "difficult_subjects": ["BAYES", "RAG", "OPTIM"]}, "improvement_focused"),
    ("Routine fixe, longues séances",
     {"organization_style": "structured", "session_duration": 120, "habits": {"regularity": 5},
      "mix_subjects": False}, "structured"),
    ("Routine fixe sans mélange de matières",
     {"organization_style": "structured", "habits": {"regularity": 5, "balance": 2}, "mix_subjects": False},
     "structured"),
    ("Disponibilités changeantes, séances courtes",
     {"session_duration": 30, "habits": {"flexibility": 5}, "mix_subjects": False}, "flexible"),
    ("Flexible avec habitudes marquées",
     {"habits": {"flexibility": 5, "regularity": 1, "balance": 2}, "mix_subjects": False}, "flexible"),
    ("Aime avancer sur tout à la fois", {"habits": {"balance": 5}}, "balanced"),
    ("Équilibré malgré une deadline modérée",
     {"habits": {"balance": 5, "urgency": 3}, "priority": "balanced"}, "balanced"),
    ("Urgence forte malgré priorité équilibrée",
     {"habits": {"urgency": 5, "balance": 1}, "priority": "deadline"}, "deadline_driven"),
]


def test_profiles_json_valid():
    personas = load_personas()
    assert len(personas) == 5
    assert len({p.id for p in personas}) == 5
    for p in personas:
        assert set(p.weights) == set(PERSONA_CRITERIA)


def test_get_persona_weights():
    w = get_persona_weights("deadline_driven")
    assert w["urgency"] == pytest.approx(0.50)
    assert sum(w.values()) == pytest.approx(1.0)
    with pytest.raises(KeyError):
        get_persona_weights("inconnu")


@pytest.mark.parametrize("label, overrides, expected", LABELLED_PROFILES, ids=[p[0] for p in LABELLED_PROFILES])
def test_match_persona_labelled(label, overrides, expected):
    assert match_persona(_prefs(**overrides)).id == expected


def test_matching_accuracy():
    """Métrique d'évaluation : précision du matching sur les profils étiquetés."""
    correct = sum(match_persona(_prefs(**o)).id == e for _, o, e in LABELLED_PROFILES)
    accuracy = correct / len(LABELLED_PROFILES)
    print(f"\nPrécision du matching de persona : {accuracy:.0%} ({correct}/{len(LABELLED_PROFILES)})")
    assert accuracy >= 0.9


def test_matching_is_deterministic_and_explained():
    prefs = _prefs(priority="weakness")
    first, second = explain_persona(prefs), explain_persona(prefs)
    assert first == second
    assert set(first["scores"]) == {p.id for p in load_personas()}
    assert first["persona_id"] == max(first["scores"], key=first["scores"].get)


def test_invalid_habits_rejected():
    with pytest.raises(ValueError):
        _prefs(habits={"urgency": 7})
    with pytest.raises(ValueError):
        _prefs(habits={"motivation": 3})


def test_tie_break_order_covers_all_personas():
    from src.personas.matching import TIE_BREAK_ORDER
    assert set(TIE_BREAK_ORDER) == {p.id for p in load_personas()}
    assert TIE_BREAK_ORDER[0] == "balanced"


@pytest.mark.parametrize("habits, expected", [
    # Cas réel trouvé en remplissant le formulaire (avec alternance des matières) :
    # Balanced et Flexible à 0,65 chacun -> balanced
    ({"urgency": 4, "difficulty": 2, "regularity": 2, "balance": 4, "flexibility": 4}, "balanced"),
    # Aucune information (tout à 3, sans alternance) -> égalité totale -> balanced
    ({k: 3 for k in PERSONA_CRITERIA}, "balanced"),
    # Urgence et difficulté à égalité -> deadline_driven (rater un examen coûte le plus)
    ({"urgency": 5, "difficulty": 5}, "deadline_driven"),
    # Régularité et flexibilité à égalité -> structured
    ({"regularity": 5, "flexibility": 5}, "structured"),
])
def test_ties_follow_tie_break_order(habits, expected):
    mix = habits.get("urgency") == 4     # le cas réel alternait les matières
    explained = explain_persona(_prefs(habits=habits, mix_subjects=mix))
    top = max(explained["scores"].values())
    assert sum(score == top for score in explained["scores"].values()) >= 2   # c'est bien une égalité
    assert explained["persona_id"] == expected
