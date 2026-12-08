"""Matching de persona (P2) — déterministe et explicable.

Principe :
1. On transforme les préférences de l'étudiant en POINTS sur les 5 critères
   (urgency, difficulty, regularity, balance, flexibility). La source principale
   est la réponse aux 5 affirmations d'habitudes (`habits`, échelle 1–5).
   Si elles manquent (anciens profils), on se rabat sur `priority` et
   `organization_style`.
2. Chaque persona a des pondérations sur ces mêmes critères (profiles.json).
   Son score = somme(pondération × points) : un persona marque d'autant plus
   que ses critères forts sont ceux où l'étudiant a beaucoup de points.
3. Le persona au score le plus élevé l'emporte. En cas d'égalité, on suit
   TIE_BREAK_ORDER (voir plus bas pour la justification).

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

# Départage en cas d'égalité de score : du plus « important » au moins important.
# Une égalité signifie que les réponses ne permettent pas de trancher ; on choisit
# alors le persona dont l'erreur coûterait le moins cher à l'étudiant :
#  1. balanced            : le compromis. C'est le persona le plus proche de tous les
#                           autres (écart moyen des pondérations 0,575 contre
#                           0,625–0,65) ; s'il est en jeu, c'est le choix le moins risqué.
#  2. deadline_driven     : rater la préparation d'un examen est l'erreur la plus grave
#                           et irréversible.
#  3. improvement_focused : négliger une matière faible fait courir un risque d'échec.
#  4. structured          : la régularité aide la plupart des étudiants, et ce persona
#                           est un peu plus central que flexible (0,625 contre 0,65).
#  5. flexible            : relève surtout du confort ; c'est le moins coûteux à ignorer.
TIE_BREAK_ORDER = ("balanced", "deadline_driven", "improvement_focused", "structured", "flexible")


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


def derive_style(habits: dict[str, int]) -> tuple[str, str]:
    """Déduit (priority, organization_style) des réponses d'habitudes.

    - priority : le critère le plus fort parmi urgence, difficulté et équilibre
      (égalité -> "balanced") ;
    - organization_style : "structured" si la régularité dépasse la flexibilité.
    """
    score = {c: habits.get(c, 3) for c in PERSONA_CRITERIA}
    candidates = [("balanced", score["balance"]), ("deadline", score["urgency"]), ("weakness", score["difficulty"])]
    priority = max(candidates, key=lambda item: item[1])[0]   # max garde le 1er en cas d'égalité
    organization = "structured" if score["regularity"] > score["flexibility"] else "flexible"
    return priority, organization


def compute_points(preferences: StudentPreferences) -> dict[str, float]:
    """Traduit les préférences en points par critère (le profil de l'étudiant)."""
    points = {c: 0.0 for c in PERSONA_CRITERIA}

    if preferences.habits:
        # 1. Affirmations d'habitudes : réponse 1..5 centrée sur 3 -> -2..+2.
        #    priority / organization_style en sont déduits : on ne les recompte pas.
        for criterion, answer in preferences.habits.items():
            points[criterion] += answer - 3
    else:
        # Repli (profil sans réponses d'habitudes) : priorité et organisation
        points[PRIORITY_TO_CRITERION[preferences.priority]] += POINTS_PRIORITY
        points[ORGANIZATION_TO_CRITERION[preferences.organization_style]] += POINTS_ORGANIZATION

    # 2. Indices secondaires
    if preferences.session_duration <= 30:
        points["flexibility"] += POINTS_SIGNAL      # séances courtes, casées où on peut
    elif preferences.session_duration >= 90:
        points["regularity"] += POINTS_SIGNAL       # longs blocs planifiés
    if preferences.mix_subjects:
        points["balance"] += POINTS_SIGNAL          # alterne les matières dans la journée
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
    rank = {pid: i for i, pid in enumerate(TIE_BREAK_ORDER)}
    best_id = max(scores, key=lambda pid: (scores[pid], -rank.get(pid, len(rank))))
    return {"persona_id": best_id, "points": points, "scores": scores}


def match_persona(preferences: StudentPreferences) -> StudyPersona:
    """Interface P2 : persona attribué à l'étudiant."""
    return get_persona(explain_persona(preferences)["persona_id"])
