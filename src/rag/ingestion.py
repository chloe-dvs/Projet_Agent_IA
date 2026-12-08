"""Index validated academic data with multilingual E5 and persistent ChromaDB."""

import hashlib
import json
from pathlib import Path
import chromadb
from sentence_transformers import SentenceTransformer
from src.schemas import AcademicData

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_PATH = BASE_DIR / "output" / "academic_data.json"
INDEX_DIR = BASE_DIR / "output" / "chroma_db"
MODEL_NAME = "intfloat/multilingual-e5-small"
COLLECTION = "academic_e5_v1"


SECTIONS = {
    "summary": "Résumé",
    "prerequisites": "Prérequis",
    "evaluation": "Évaluation",
    "teaching_method_and_organization": "Organisation pédagogique",
    "programme_content": "Programme et contenu",
    "learning_objectives": "Objectifs pédagogiques",
}


def build_chunks(data, tokenizer, chunk_size=280, overlap=40):
    """Create contextual, bounded token chunks with stable IDs."""
    if not 0 <= overlap < chunk_size:
        raise ValueError("Invalid chunk size or overlap")
    chunks = []

    def add(content, meta, label, section):
        if not isinstance(content, str) or not content.strip():
            return
        header = (f"Module : {meta['module_name']} ({meta['module_id']})\n"
                  f"Matière : {meta['subject_name']} ({meta['subject_id']})\n"
                  f"{label} : ")
        tokens = tokenizer.encode(content, add_special_tokens=False)
        budget = min(chunk_size, 512 - len(tokenizer.encode(
            "passage: " + header, add_special_tokens=True)) - 8)
        if budget <= overlap:
            raise ValueError("Header too long for embedding model")
        for i, start in enumerate(range(0, len(tokens), budget - overlap)):
            part = tokens[start:start + budget]
            document = header + tokenizer.decode(part, skip_special_tokens=True)
            metadata = {**meta, "section": section, "chunk_index": i}
            key = json.dumps(metadata, sort_keys=True, ensure_ascii=False)
            chunks.append({"id": hashlib.sha256(key.encode()).hexdigest(),
                           "text": document, "metadata": metadata})
            if start + budget >= len(tokens):
                break

    for module in data["modules"]:
        for subject in module["subjects"]:
            meta = {"module_id": module["id"], "module_name": module["module_name"],
                    "programme": module.get("programme", "2IA"),
                    "subject_id": subject["id"], "subject_name": subject["name"],
                    "source": "academic_data.json"}
            info = f"Matière : {subject['name']}"
            for field, label in (("ects", "ECTS"), ("coefficient", "Coefficient")):
                if subject.get(field) is not None:
                    info += f"\n{label} : {subject[field]}"
            hours = subject.get("volume_horaire") or []
            if hours:
                info += "\nVolume horaire : " + "; ".join(
                    f"{label}: {value}" for label, value in hours)
            add(info, meta, "Informations générales", "overview")
            for field, label in SECTIONS.items():
                add(subject.get(field), meta, label, field)
            for doc in subject.get("documents", []):
                add(doc["title"], {**meta, "document_id": doc["id"],
                    "source": doc["source_path"]}, "Support de cours", "document")
    return chunks


def ingest(data_path=DATA_PATH, index_dir=INDEX_DIR):
    data_path = Path(data_path)
    raw = json.loads(data_path.read_text(encoding="utf-8"))
    # Validate base schema without discarding extra parser fields.
    AcademicData.model_validate(raw)
    model = SentenceTransformer(MODEL_NAME, device="cpu")
    chunks = build_chunks(raw, model.tokenizer)
    if not chunks:
        raise ValueError("No academic chunks to index")
    ids = [c["id"] for c in chunks]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate chunk IDs")
    client = chromadb.PersistentClient(path=str(index_dir))
    collection = client.get_or_create_collection(
        name=COLLECTION, embedding_function=None,
        metadata={"hnsw:space": "cosine", "model": MODEL_NAME})
    if (collection.metadata or {}).get("model") != MODEL_NAME:
        raise ValueError("Index uses a different embedding model")
    for start in range(0, len(chunks), 32):
        batch = chunks[start:start + 32]
        documents = [c["text"] for c in batch]
        vectors = model.encode(["passage: " + t for t in documents],
                               normalize_embeddings=True, show_progress_bar=False)
        collection.upsert(ids=[c["id"] for c in batch], documents=documents,
                          metadatas=[c["metadata"] for c in batch],
                          embeddings=vectors.tolist())
    # Remove only obsolete entries from this dedicated collection.
    stale = set(collection.get(include=[])["ids"]) - set(ids)
    stale = sorted(stale)
    for start in range(0, len(stale), 500):
        collection.delete(ids=stale[start:start + 500])
    return collection.count()


def main():
    # ------------------------------------------------------------------
    # Configuration : modifie directement ces valeurs dans le code
    # ------------------------------------------------------------------
    data_path = DATA_PATH          # fichier JSON source
    index_dir = INDEX_DIR          # dossier de l'index ChromaDB
    run_ingestion = True           # False pour ne pas reconstruire l'index
    run_test_search = True         # False pour sauter la recherche de test
    test_query = "Quelles sont les modalités d'évaluation ?"
    top_k = 5
    # ------------------------------------------------------------------

    if run_ingestion:
        total = ingest(data_path, index_dir)
        print(f"Indexation terminée : {total} chunks dans la collection.")

    if run_test_search:
        # Import local pour éviter un import circulaire
        # (retriever.py importe déjà des constantes depuis ce fichier).
        from src.rag.retriever import AcademicRetriever

        retriever = AcademicRetriever(index_dir)
        results = retriever.search(test_query, top_k=top_k)

        if not results:
            print("Aucun résultat.")
            return

        for hit in results:
            print(f"Score: {hit['score']:.3f}")
            print(hit["text"])
            print("-" * 50)


if __name__ == "__main__":
    main()