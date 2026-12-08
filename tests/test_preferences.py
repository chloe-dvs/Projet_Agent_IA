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
    ExtractedPreferences,
    ExtractedUnavailability,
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
    """« Je ne suis pas disponible samedi, mardi j'ai sport de 18h à 20h et je veux travailler davantage Bayes. »"""
    llm = FakeLLM(ExtractedPreferences(
        unavailability=[
            ExtractedUnavailability(day="saturday"),
            ExtractedUnavailability(day="tuesday", start_time="18:00", end_time="20:00", recurring=True, reason="sport"),
        ],
        difficult_subjects=["Bayes"],
    ))
    result = extract_preferences("...", _prefs(), SUBJECT_NAMES, llm=llm)

    assert not result.needs_clarification
    unav = result.preferences.unavailability
    assert Unavailability(start_date=date(2026, 12, 12)) in unav          # samedi -> date exacte
    assert any(u.weekday == "tuesday" and u.start_time == time(18) for u in unav)
    assert result.preferences.difficult_subjects == ["BAYES"]
    assert result.preferences.additional_preferences == "..."


def test_extract_ambiguous_day_asks_question():
    """Deux samedis dans la période et pas de récurrence : on demande, on n'invente pas."""
    llm = FakeLLM(ExtractedPreferences(unavailability=[ExtractedUnavailability(day="saturday")]))
    prefs = _prefs(end_date=date(2026, 12, 20))
    result = extract_preferences("pas dispo samedi", prefs, SUBJECT_NAMES, llm=llm)
    assert result.needs_clarification
    assert result.preferences.unavailability == []


def test_extract_unknown_or_unselected_subject():
    llm = FakeLLM(ExtractedPreferences(difficult_subjects=["Histoire", "optimization"]))
    result = extract_preferences("...", _prefs(), SUBJECT_NAMES, llm=llm)
    assert len(result.clarification_questions) == 2      # inconnue + non sélectionnée
    assert result.preferences.difficult_subjects == []


def test_extract_retries_then_gives_up():
    llm = FakeLLM(ValueError("JSON cassé"), ValueError("JSON cassé"))
    result = extract_preferences("texte", _prefs(), SUBJECT_NAMES, llm=llm)
    assert llm.calls == 2 and result.needs_clarification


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
    llm = FakeLLM(ExtractedPreferences(ambiguities=["Peux-tu préciser ce que tu entends par l'après-midi ?"]))
    result = extract_preferences("je préfère travailler l'après-midi", _prefs(), SUBJECT_NAMES, llm=llm)
    assert not result.needs_clarification
    assert result.preferences.preferred_periods == ["afternoon"]
    assert result.preferences.unavailability == []          # une préférence n'interdit rien
    assert any("l'après-midi" in u for u in result.understood)


def test_prefer_period_from_llm_output():
    llm = FakeLLM(ExtractedPreferences(preferred_periods=["morning"]))
    result = extract_preferences("je bosse mieux tôt", _prefs(), SUBJECT_NAMES, llm=llm)
    assert result.preferences.preferred_periods == ["morning"] and not result.needs_clarification


def test_never_in_the_evening_blocks_every_day():
    llm = FakeLLM(ExtractedPreferences())
    result = extract_preferences("jamais le soir", _prefs(), SUBJECT_NAMES, llm=llm)
    evenings = [u for u in result.preferences.unavailability if u.start_time == time(18)]
    assert len(evenings) == 7 and {u.end_time for u in evenings} == {time(22)}
    assert result.preferences.preferred_periods == []


def test_period_given_as_unavailability_day():
    """Le LLM met « afternoon » comme jour d'indisponibilité : c'est un moment refusé, pas une question."""
    llm = FakeLLM(ExtractedPreferences(unavailability=[ExtractedUnavailability(day="afternoon")]))
    result = extract_preferences("pas l'aprem", _prefs(), SUBJECT_NAMES, llm=llm)
    assert not result.needs_clarification
    assert len([u for u in result.preferences.unavailability if u.start_time == time(13)]) == 7


def test_specific_day_with_period_is_not_a_daily_rule():
    """« pas dispo samedi après-midi » ne doit PAS interdire tous les après-midi."""
    llm = FakeLLM(ExtractedPreferences(unavailability=[
        ExtractedUnavailability(day="saturday", start_time="13:00", end_time="18:00")]))
    result = extract_preferences("pas dispo samedi après-midi", _prefs(), SUBJECT_NAMES, llm=llm)
    assert len(result.preferences.unavailability) == 1
    assert result.preferences.unavailability[0].start_date == date(2026, 12, 12)


def test_other_preferences_do_not_trigger_questions():
    llm = FakeLLM(ExtractedPreferences(other_preferences=["faire des pauses"]))
    result = extract_preferences("j'aime faire des pauses", _prefs(), SUBJECT_NAMES, llm=llm)
    assert not result.needs_clarification
    assert any("pauses" in u for u in result.understood)


def test_real_unplaceable_constraint_still_asks():
    llm = FakeLLM(ExtractedPreferences(ambiguities=["Quel jour n'es-tu pas disponible ?"]))
    result = extract_preferences("je ne suis pas dispo un jour", _prefs(), SUBJECT_NAMES, llm=llm)
    assert result.clarification_questions == ["Quel jour n'es-tu pas disponible ?"]
