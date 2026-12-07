"""Matching de persona (P2) — déterministe et explicable.

Principe :
1. On transforme les préférences de l'étudiant en POINTS sur les 5 critères
   (urgency, difficulty, regularity, balance, flexibility).
2. Chaque persona a des pondérations sur ces mêmes critères (profiles.json).
   Son score = somme(pondération × points) : un persona marque d'autant plus
   que ses critères forts sont ceux où l'étudiant a beaucoup de points.
3. Le persona au score le plus élevé l'emporte. En cas d'égalité, on garde
   l'ordre de profiles.json (Balanced en premier).

Le persona n'impose rien à l'étudiant : ses contraintes (durée de séance,
heures max…) restent celles qu'il a saisies. Le persona ne fait que régler
les pondérations du score de planning (P3).
"""

import json
from functools import lru_cache
from pathlib import Path

from src.schemas import PERSONA_CRITERIA, StudentPreferences, StudyPersona

PROFILES_PATH = Path(__file__).with_name("profiles.json")

# Points attribués par chaque indice (réglables ici, en un seul endroit)
POINTS_PRIORITY = 2       # choix explicite de priorité : indice le plus fort
POINTS_ORGANIZATION = 1   # style d'organisation
POINTS_SIGNAL = 1         # indices secondaires (durée, mélange, matières difficiles)

PRIORITY_TO_CRITERION = {"deadline": "urgency", "weakness": "difficulty", "balanced": "balance"}
ORGANIZATION_TO_CRITERION = {"structured": "regularity", "flexible": "flexibility"}


@lru_cache(maxsize=1)
def load_personas() -> tuple[StudyPersona, ...]:
    """Charge et valide les personas de profiles.json (ordre conservé)."""
    raw = json.loads(PROFILES_PATH.read_text(encoding="utf-8"))
    return tuple(
        StudyPersona(id=p["id"], name=p["name"], description=p["description"], weights=p["weights"])
        for p in raw["personas"]
    )


def get_persona(persona_id: str) -> StudyPersona:
    for persona in load_personas():
        if persona.id == persona_id:
            return persona
    raise KeyError(f"Persona inconnu : {persona_id}")


def get_persona_weights(persona_id: str) -> dict[str, float]:
    """Interface P3 : pondérations du score de planning pour un persona."""
    return dict(get_persona(persona_id).weights)


def compute_points(preferences: StudentPreferences) -> dict[str, float]:
    """Traduit les préférences en points par critère (le profil de l'étudiant)."""
    points = {c: 0.0 for c in PERSONA_CRITERIA}

    # 1. Questions d'habitudes : réponse 1..5 centrée sur 3 -> -2..+2
    for criterion, answer in preferences.habits.items():
        points[criterion] += answer - 3

    # 2. Priorité choisie dans le formulaire
    points[PRIORITY_TO_CRITERION[preferences.priority]] += POINTS_PRIORITY

    # 3. Style d'organisation
    points[ORGANIZATION_TO_CRITERION[preferences.organization_style]] += POINTS_ORGANIZATION

    # 4. Indices secondaires
    if preferences.session_duration <= 30:
        points["flexibility"] += POINTS_SIGNAL      # séances courtes, casées où on peut
    elif preferences.session_duration >= 90:
        points["regularity"] += POINTS_SIGNAL       # longs blocs planifiés
    if preferences.mix_subjects:
        points["balance"] += POINTS_SIGNAL          # aime varier les matières
    n_selected = len(preferences.selected_subjects)
    if n_selected and len(preferences.difficult_subjects) / n_selected >= 0.5:
        points["difficulty"] += POINTS_SIGNAL       # beaucoup de matières difficiles

    return points


def explain_persona(preferences: StudentPreferences) -> dict:
    """Détail du matching : points de l'étudiant, score de chaque persona, gagnant."""
    points = compute_points(preferences)
    scores = {
        p.id: round(sum(p.weights[c] * points[c] for c in PERSONA_CRITERIA), 4)
        for p in load_personas()
    }
    best_id = max(scores, key=scores.get)  # max garde le premier en cas d'égalité
    return {"persona_id": best_id, "points": points, "scores": scores}


def match_persona(preferences: StudentPreferences) -> StudyPersona:
    """Interface P2 : persona attribué à l'étudiant."""
    return get_persona(explain_persona(preferences)["persona_id"])
