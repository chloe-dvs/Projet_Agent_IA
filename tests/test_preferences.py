from datetime import date, time

import pytest

from src.memory.student_memory import (
    load_progress,
    load_student_profile,
    save_student_profile,
    update_progress,
)
from src.personas.matching import match_persona
from src.schemas import (
    AcademicData,
    Module,
    StudentFeedback,
    StudentPreferences,
    StudentProfile,
    Subject,
    Unavailability,
)
from src.tools.preference_tools import (
    TranslatedPreferences as T,
    extract_preferences,
    validate_preferences,
)

SUBJECT_NAMES = {"BAYES": "Bayesian Statistics", "RAG": "Retrieval-Augmented Generation", "OPTIM": "Convex Optimization"}


def _prefs(**overrides) -> StudentPreferences:
    data = {
        "selected_subjects": ["BAYES", "RAG"],
        "start_date": date(2026, 12, 7),   # lundi
        "end_date": date(2026, 12, 13),    # dimanche
    }
    data.update(overrides)
    return StudentPreferences(**data)


class FakeLLM:
    """Remplace Ollama dans les tests : renvoie une sortie structurée fixée."""

    def __init__(self, *outputs):
        self.outputs = list(outputs)
        self.calls = 0

    def with_structured_output(self, schema):
        return self

    def invoke(self, prompt):
        self.calls += 1
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


# --- Validation -------------------------------------------------------------

def test_validate_ok_and_unknown_subject():
    academic = AcademicData(modules=[Module(id="STAT", module_name="Stats", subjects=[
        Subject(id="BAYES", module_id="STAT", name="Bayesian Statistics")])])
    assert validate_preferences(_prefs(selected_subjects=["BAYES"]), academic).is_valid
    report = validate_preferences(_prefs(), academic)
    assert not report.is_valid and "RAG" in report.violations[0]


def test_validate_no_free_day():
    prefs = _prefs(
        start_date=date(2026, 12, 12), end_date=date(2026, 12, 13), allow_weekend=False)
    assert not validate_preferences(prefs).is_valid


# --- Extraction du texte libre (exemple du document d'architecture) -------

def test_extract_example_from_architecture_doc():
    """Exemple du document d'architecture : tout est lu par les règles, même si le LLM ne renvoie rien."""
    text = "Je ne suis pas disponible samedi, chaque mardi j'ai sport de 18h à 20h et je veux travailler davantage Bayes."
    result = extract_preferences(text, _prefs(), SUBJECT_NAMES, llm=FakeLLM(T(sentences=[])))

    assert not result.needs_clarification
    unav = result.preferences.unavailability
    assert any(u.start_date == date(2026, 12, 12) and u.all_day for u in unav)       # samedi -> date exacte
    assert any(u.weekday == "tuesday" and u.start_time == time(18) and u.end_time == time(20) for u in unav)
    assert result.preferences.difficult_subjects == ["BAYES"]
    assert result.preferences.additional_preferences == text


def test_extract_ambiguous_day_asks_question():
    """Deux samedis dans la période et pas de récurrence : on demande, on n'invente pas."""
    llm = FakeLLM(T(sentences=["indisponible samedi toute la journée"]))
    prefs = _prefs(end_date=date(2026, 12, 20))
    result = extract_preferences("pas dispo samedi", prefs, SUBJECT_NAMES, llm=llm)
    assert result.needs_clarification
    assert result.preferences.unavailability == []


def test_extract_unknown_subject_asks_question():
    """Le LLM n'a plus son mot à dire sur les matières : une matière introuvable déclenche une question."""
    llm = FakeLLM(T(sentences=[]))
    result = extract_preferences("Je galère en histoire.", _prefs(), SUBJECT_NAMES, llm=llm)
    assert result.needs_clarification
    assert result.preferences.difficult_subjects == []


def test_extract_retries_then_falls_back_on_rules():
    """LLM en panne : on retente une fois, puis les règles seules suffisent (pas de blocage)."""
    llm = FakeLLM(ValueError("JSON cassé"), ValueError("JSON cassé"))
    result = extract_preferences("Pas dispo samedi.", _prefs(), SUBJECT_NAMES, llm=llm)
    assert llm.calls == 2 and not result.needs_clarification
    assert any(u.start_date == date(2026, 12, 12) for u in result.preferences.unavailability)


def test_extract_empty_text_skips_llm():
    llm = FakeLLM()
    result = extract_preferences("   ", _prefs(), SUBJECT_NAMES, llm=llm)
    assert llm.calls == 0 and not result.needs_clarification


# --- Mémoire étudiant -------------------------------------------------------

def test_profile_roundtrip_and_isolation(tmp_path):
    prefs = _prefs(priority="deadline")
    profile = StudentProfile(student_id="student_001", preferences=prefs, persona=match_persona(prefs))
    save_student_profile("student_001", profile, base_dir=tmp_path)

    assert load_student_profile("student_001", base_dir=tmp_path) == profile
    assert load_student_profile("student_002", base_dir=tmp_path) is None   # T14 : isolation


def test_invalid_student_id_rejected(tmp_path):
    with pytest.raises(ValueError):
        load_student_profile("../academic", base_dir=tmp_path)


def test_update_progress_replaces_same_session(tmp_path):
    fb = StudentFeedback(session_id="s1", completion_status="partial", objective_achieved=False, difficulty=4)
    update_progress("student_001", fb, base_dir=tmp_path)
    fb2 = fb.model_copy(update={"completion_status": "completed", "objective_achieved": True})
    history = update_progress("student_001", fb2, base_dir=tmp_path)
    assert len(history) == 1 and history[0].completion_status == "completed"
    assert load_progress("student_001", base_dir=tmp_path) == history


# --- Moments de la journée dans le texte libre -------------------------------

def test_prefer_afternoon_is_understood_without_question():
    """Bug signalé : « je préfère travailler l'après-midi » déclenchait une demande de précision.
    On reproduit la pire sortie du LLM : rien de rangé, juste une « ambiguïté »."""
    llm = FakeLLM(T(sentences=[], questions=["Peux-tu préciser ce que tu entends par l'après-midi ?"]))
    result = extract_preferences("je préfère travailler l'après-midi", _prefs(), SUBJECT_NAMES, llm=llm)
    assert not result.needs_clarification
    assert result.preferences.preferred_periods == ["afternoon"]
    assert result.preferences.unavailability == []          # une préférence n'interdit rien
    assert any("l'après-midi" in u for u in result.understood)


def test_hallucinated_translation_is_rejected():
    """Ce que faisait qwen 3B : jours, heures, matières et préférences sans rapport avec le texte -> tout est rejeté."""
    llm = FakeLLM(T(sentences=["indisponible samedi toute la journée", "indisponible chaque lundi de 18h à 22h",
                                   "matière difficile : Bayesian Statistics", "je préfère réviser le matin"]))
    result = extract_preferences("Merci pour ton aide !", _prefs(), SUBJECT_NAMES, llm=llm)
    assert result.preferences.unavailability == []
    assert result.preferences.difficult_subjects == [] and result.preferences.preferred_periods == []
    assert not result.needs_clarification


def test_translation_is_applied():
    """Le LLM traduit « kiné » (que les règles ignorent) en phrase normalisée, appliquée par les règles."""
    llm = FakeLLM(T(sentences=["indisponible mercredi de 14h à 16h"]))
    result = extract_preferences("Mercredi, kiné de 14h à 16h.", _prefs(), SUBJECT_NAMES, llm=llm)
    assert any(u.start_date == date(2026, 12, 9) and u.start_time == time(14) for u in result.preferences.unavailability)


def test_daily_range_from_free_text():
    """Le cas signalé : « entre 12h30 et 14h15 » = tous les jours, pas tout l'après-midi."""
    llm = FakeLLM(T(sentences=[]))
    result = extract_preferences("Je ne veux pas travailler entre 12h30 et 14h15.", _prefs(), SUBJECT_NAMES, llm=llm)
    unav = result.preferences.unavailability
    assert len(unav) == 7 and {(u.start_time, u.end_time) for u in unav} == {(time(12, 30), time(14, 15))}
    assert result.understood[0].startswith("Indisponible tous les jours de 12:30 à 14:15")


def test_never_in_the_evening_blocks_every_day():
    llm = FakeLLM(T(sentences=[]))
    result = extract_preferences("jamais le soir", _prefs(), SUBJECT_NAMES, llm=llm)
    evenings = [u for u in result.preferences.unavailability if u.start_time == time(18)]
    assert len(evenings) == 7 and {u.end_time for u in evenings} == {time(21)}   # fin de la fenêtre (21h)
    assert result.preferences.preferred_periods == []


def test_period_given_as_unavailability_day():
    """Le LLM met « afternoon » comme jour d'indisponibilité : c'est un moment refusé, pas une question."""
    llm = FakeLLM(T(sentences=["indisponible tous les jours l'après-midi"]))
    result = extract_preferences("pas l'aprem", _prefs(), SUBJECT_NAMES, llm=llm)
    assert not result.needs_clarification
    assert len([u for u in result.preferences.unavailability if u.start_time == time(13)]) == 7


def test_specific_day_with_period_is_not_a_daily_rule():
    """« pas dispo samedi après-midi » ne doit PAS interdire tous les après-midi."""
    llm = FakeLLM(T(sentences=["indisponible samedi de 13h à 18h"]))
    result = extract_preferences("pas dispo samedi après-midi", _prefs(), SUBJECT_NAMES, llm=llm)
    assert len(result.preferences.unavailability) == 1
    assert result.preferences.unavailability[0].start_date == date(2026, 12, 12)


def test_other_preferences_do_not_trigger_questions():
    llm = FakeLLM(T(sentences=["autre : faire des pauses"]))
    result = extract_preferences("j'aime faire des pauses", _prefs(), SUBJECT_NAMES, llm=llm)
    assert not result.needs_clarification
    assert any("pauses" in u for u in result.understood)


def test_real_unplaceable_constraint_still_asks():
    llm = FakeLLM(T(sentences=[], questions=["Quel jour n'es-tu pas disponible ?"]))
    result = extract_preferences("je ne suis pas dispo un jour", _prefs(), SUBJECT_NAMES, llm=llm)
    assert result.clarification_questions == ["Quel jour n'es-tu pas disponible ?"]


def test_translation_cannot_widen_what_the_message_says():
    """« pas avant 10h … pas efficace le matin » : la traduction « tout le matin » est refusée."""
    llm = FakeLLM(T(sentences=["indisponible tous les jours le matin"]))
    result = extract_preferences("Ne mets rien avant 10h, je ne suis pas efficace tôt le matin.",
                                 _prefs(), SUBJECT_NAMES, llm=llm)
    assert {(u.start_time, u.end_time) for u in result.preferences.unavailability} == {(time(8), time(10))}
    assert result.rejected and "plus large" in result.rejected[0]


def test_translation_cannot_block_an_available_day():
    llm = FakeLLM(T(sentences=["indisponible samedi toute la journée"]))
    result = extract_preferences("Je suis disponible samedi.", _prefs(), SUBJECT_NAMES, llm=llm)
    assert result.preferences.unavailability == [] and result.rejected


def test_provenance_is_counted():
    """Chaque contrainte garde sa provenance : traduction du LLM ou filet des règles."""
    llm = FakeLLM(T(sentences=["indisponible samedi toute la journée"]))
    result = extract_preferences("Pas dispo samedi, et chaque mardi j'ai sport de 18h à 20h.",
                                 _prefs(), SUBJECT_NAMES, llm=llm)
    assert result.llm_constraints == 1 and result.rule_constraints == 1
    assert result.translation == ["indisponible samedi toute la journée"]


def test_every_day_allowed_for_a_clause_without_day():
    """« Pas dispo samedi, et pas entre midi et deux » : la 2e proposition vaut pour tous les jours."""
    llm = FakeLLM(T(sentences=["indisponible samedi toute la journée",
                               "indisponible tous les jours l'après-midi",
                               "indisponible tous les jours de 12h à 14h"]))
    result = extract_preferences("Pas dispo samedi, et je ne travaille pas entre midi et deux.",
                                 _prefs(), SUBJECT_NAMES, llm=llm)
    assert result.translation == ["indisponible samedi toute la journée", "indisponible tous les jours de 12h à 14h"]
    assert len(result.rejected) == 1 and "après-midi" in result.rejected[0]
    assert result.rule_constraints == 0