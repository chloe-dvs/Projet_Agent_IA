from pathlib import Path

import pytest

from src.rag.academic_loader import academic_data_from_records, load_academic_data
from src.rag.ingestion import INDEX_DIR


def _meta(module_id, subject_id, section, idx=0):
    return {"module_id": module_id, "module_name": "Aide à la décision", "programme": "2IA",
            "subject_id": subject_id, "subject_name": "Analyse multicritère",
            "section": section, "chunk_index": idx, "source": "x.pdf"}


def test_rebuild_from_records_strips_headers_and_joins_chunks():
    header = "Module : Aide à la décision (2IA-IASD-9.4)\nMatière : Analyse multicritère (2IA-IASD-9.4.2)\n"
    metas = [
        _meta("2IA-IASD-9.4", "2IA-IASD-9.4.2", "summary", 1),
        _meta("2IA-IASD-9.4", "2IA-IASD-9.4.2", "summary", 0),
        _meta("2IA-IASD-9.4", "2IA-IASD-9.4.2", "overview", 0),
    ]
    docs = [
        header + "Résumé : de surclassement ELECTRE et PROMETHEE.",
        header + "Résumé : Méthodes multicritères de surclassement",
        header + "Informations générales : Matière : Analyse multicritère\nECTS : 2",
    ]
    data = academic_data_from_records(metas, docs)
    subject = data.subjects["2IA-IASD-9.4.2"]
    assert subject.module_id == "2IA-IASD-9.4"
    assert subject.summary == "Méthodes multicritères de surclassement ELECTRE et PROMETHEE."
    assert subject.ects == 2.0
    assert data.exams == [] and data.timetable == []


@pytest.mark.skipif(not Path(INDEX_DIR).is_dir(), reason="index ChromaDB absent")
def test_real_index_has_all_semesters():
    from src.ui.preferences_form import subjects_by_semester
    data = load_academic_data()
    groups = subjects_by_semester(list(data.subjects))
    assert all(groups[s] for s in ("S8", "S9", "S10"))
    assert sum(len(v) for v in groups.values()) == len(data.subjects)
