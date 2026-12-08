"""Reconstruit les données académiques structurées (AcademicData) depuis ChromaDB.

L'index ChromaDB (P1) stocke des morceaux de texte des syllabus, chacun avec
ses métadonnées : module_id, module_name, subject_id, subject_name, section,
chunk_index. On en déduit la liste des modules et des matières, et les champs
texte de chaque matière (résumé, prérequis, évaluation, organisation).

Lecture seule, sans modèle d'embedding : on ne fait pas de recherche ici, on
relit simplement la collection.

Examens et emploi du temps académique ne sont pas dans l'index : ils restent
vides ici et viennent du formulaire (saisie des examens, import .ics).
"""

import re
from collections import defaultdict
from pathlib import Path

from src.rag.ingestion import COLLECTION, INDEX_DIR
from src.schemas import AcademicData, Module, Subject

# section ChromaDB -> champ de Subject
TEXT_FIELDS = {
    "summary": "summary",
    "prerequisites": "prerequisites",
    "evaluation": "evaluation",
    "teaching_method_and_organization": "teaching_method_and_organization",
}
_ECTS = re.compile(r"ECTS\s*:\s*([0-9]+(?:[.,][0-9]+)?)")


def _strip_header(document: str) -> str:
    """Retire l'en-tête « Module : … / Matière : … / <Section> : » ajouté à l'indexation."""
    lines = document.split("\n", 2)
    if len(lines) == 3 and lines[0].startswith("Module :") and lines[1].startswith("Matière :"):
        body = lines[2]
        label, sep, rest = body.partition(" : ")
        return rest if sep and "\n" not in label else body
    return document


def _join_chunks(parts: list[str]) -> str:
    """Recolle les morceaux d'une section en retirant le chevauchement entre eux."""
    text = ""
    for part in parts:
        part = part.strip()
        if not text:
            text = part
            continue
        overlap = 0
        for k in range(min(len(text), len(part), 600), 10, -1):
            if text.endswith(part[:k]):
                overlap = k
                break
        text = (text + part[overlap:]) if overlap else (text + " " + part)
    return text.strip()


def _semester_key(module_id: str) -> tuple[int, str]:
    match = re.search(r"\d+", module_id.upper()[3:] if module_id.upper().startswith("2IA") else module_id)
    return (int(match.group()) if match else 99, module_id)


def academic_data_from_records(metadatas: list[dict], documents: list[str]) -> AcademicData:
    """Construit AcademicData à partir des métadonnées et documents de la collection."""
    modules: dict[str, dict] = {}
    subjects: dict[str, dict] = {}
    sections: dict[tuple[str, str], list[tuple[int, str]]] = defaultdict(list)

    for meta, doc in zip(metadatas, documents):
        module_id = str(meta["module_id"]).strip().upper()
        subject_id = str(meta["subject_id"]).strip().upper()
        modules.setdefault(module_id, {"name": meta.get("module_name", module_id),
                                       "programme": meta.get("programme", "2IA")})
        subjects.setdefault(subject_id, {"module_id": module_id,
                                         "name": meta.get("subject_name", subject_id)})
        sections[(subject_id, meta.get("section", ""))].append((int(meta.get("chunk_index", 0)), doc))

    by_module: dict[str, list[Subject]] = defaultdict(list)
    for subject_id, info in sorted(subjects.items()):
        fields: dict[str, object] = {}
        for section, field in TEXT_FIELDS.items():
            parts = [_strip_header(d) for _, d in sorted(sections.get((subject_id, section), []))]
            if parts:
                fields[field] = _join_chunks(parts)
        overview = " ".join(d for _, d in sections.get((subject_id, "overview"), []))
        ects = _ECTS.search(overview)
        if ects:
            value = float(ects.group(1).replace(",", "."))
            if value > 0:
                fields["ects"] = value
        by_module[info["module_id"]].append(
            Subject(id=subject_id, module_id=info["module_id"], name=info["name"], **fields))

    return AcademicData(modules=[
        Module(id=mid, module_name=modules[mid]["name"], programme=modules[mid]["programme"],
               subjects=by_module[mid])
        for mid in sorted(by_module, key=_semester_key)
    ])


def load_academic_data(index_dir: str | Path = INDEX_DIR) -> AcademicData:
    """Interface : données académiques de toutes les matières indexées dans ChromaDB."""
    import chromadb

    if not Path(index_dir).is_dir():
        raise FileNotFoundError(f"Index ChromaDB introuvable : {index_dir} (lancer python -m src.rag.ingestion)")
    collection = chromadb.PersistentClient(path=str(index_dir)).get_collection(
        name=COLLECTION, embedding_function=None)
    records = collection.get(include=["metadatas", "documents"])
    if not records["ids"]:
        raise ValueError("L'index ChromaDB est vide : aucune matière à proposer.")
    return academic_data_from_records(records["metadatas"], records["documents"])
