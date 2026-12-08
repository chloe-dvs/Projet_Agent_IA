"""Non-régression de la compréhension du texte libre sur les 70 cas d'audit.

Le LLM traducteur est remplacé par quatre traducteurs simulés :
- « référence » : la bonne traduction de chaque phrase (tests/data/reference_translations.json),
  appliquée SANS le filet des règles -> vérifie que le chemin du LLM fonctionne seul ;
- « mauvais » : les erreurs réellement observées sur qwen2.5:3b et mistral
  (tests/data/bad_translations.json) -> la vérification et le filet doivent les rattraper ;
- « bruyant » : des phrases tirées au hasard, souvent fausses ;
- « muet » : Ollama indisponible -> les règles seules.
La mesure avec le vrai modèle se fait avec : python -m evaluation.audit_free_text
"""
import json
import random
from pathlib import Path

import pytest

import src.tools.preference_tools as preference_tools
from evaluation.audit_free_text import run_case
from src.tools.preference_tools import TranslatedPreferences

ROOT = Path(__file__).resolve().parents[1]
CASE_FILES = ["free_text_cases.json", "free_text_holdout.json"]
REFERENCE = json.loads((ROOT / "tests/data/reference_translations.json").read_text(encoding="utf-8"))
BAD = json.loads((ROOT / "tests/data/bad_translations.json").read_text(encoding="utf-8"))
NOISE = [
    "indisponible tous les jours l'après-midi", "indisponible samedi toute la journée",
    "indisponible chaque lundi le soir", "indisponible tous les jours de 18h à 22h",
    "je préfère réviser le matin", "matière difficile : Analyse multicritère",
    "matière difficile : Théories de l'incertain", "autre : faire des pauses",
]


class ScriptedTranslator:
    """Renvoie la traduction prévue pour le cas en cours."""

    def __init__(self, table=None, rng=None):
        self.table, self.rng, self.case_id = table, rng, None

    def with_structured_output(self, schema):
        return self

    def invoke(self, prompt):
        if self.rng is not None:
            sentences = self.rng.sample(NOISE, self.rng.randint(0, 3))
            return TranslatedPreferences(sentences=sentences, questions=self.rng.choice([[], ["Quel jour ?"]]))
        return TranslatedPreferences(sentences=(self.table or {}).get(self.case_id, []))


def _failures(filename, translator):
    data = json.loads((ROOT / "evaluation" / filename).read_text(encoding="utf-8"))
    failures = []
    for case in data["cases"]:
        translator.case_id = case["id"]
        result = run_case(case, data["defaults"], data["subject_names"], translator)
        if not result["passed"]:
            failures.append((case["id"], result["errors"]))
    return failures


@pytest.mark.parametrize("filename", CASE_FILES)
def test_reference_translation_alone(filename, monkeypatch):
    """Chemin du LLM seul : bonne traduction, sans le filet des règles."""
    original = preference_tools.apply_translation
    monkeypatch.setattr(preference_tools, "apply_translation",
                        lambda *a, **k: original(*a, rule_fallback=False))
    assert _failures(filename, ScriptedTranslator(REFERENCE)) == []


def test_observed_bad_translations_are_caught():
    assert _failures("free_text_cases.json", ScriptedTranslator(BAD)) == []


@pytest.mark.parametrize("filename", CASE_FILES)
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_noisy_translations_are_caught(filename, seed):
    assert _failures(filename, ScriptedTranslator(rng=random.Random(seed))) == []


@pytest.mark.parametrize("filename", CASE_FILES)
def test_silent_translator_rules_only(filename):
    assert _failures(filename, ScriptedTranslator({})) == []
