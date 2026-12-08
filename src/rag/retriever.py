"""Retriever — implementation pending."""
"""Search a previously built academic vector index."""
"""Search a previously built academic vector index."""
import os
from pathlib import Path

# transformers >= 5 essaie par défaut d'utiliser le paquet optionnel « kernels »
# (accélérations GPU). Inutile ici (CPU) et bloqué sur certains PC Windows.
os.environ.setdefault("USE_HUB_KERNELS", "NO")

from src.rag.ingestion import COLLECTION, INDEX_DIR, MODEL_NAME


class AcademicRetriever:
    def __init__(self, index_dir=INDEX_DIR):
        import chromadb
        from sentence_transformers import SentenceTransformer

        if not Path(index_dir).is_dir():
            raise FileNotFoundError("Build the index first: python -m rag.ingestion")
        self.client = chromadb.PersistentClient(path=str(index_dir))
        self.collection = self.client.get_collection(
            name=COLLECTION, embedding_function=None)
        if (self.collection.metadata or {}).get("model") != MODEL_NAME:
            raise ValueError("Index uses a different embedding model")
        self.model = SentenceTransformer(MODEL_NAME, device="cpu")

    def search(self, query: str, top_k: int = 5, *,
               subject_id=None, module_id=None, module_name=None,
               programme=None, section=None):
        if not query.strip() or top_k < 1:
            raise ValueError("Provide a query and a positive top_k")
        count = self.collection.count()
        if not count:
            return []
        filters = []
        for key, value in {"subject_id": subject_id, "module_id": module_id,
                           "module_name": module_name, "programme": programme,
                           "section": section}.items():
            if value is not None:
                if key in ("subject_id", "module_id"):
                    value = value.strip().upper()
                filters.append({key: {"$eq": value}})
        where = ({"$and": filters} if len(filters) > 1 else
                 filters[0] if filters else None)
        vector = self.model.encode(["query: " + query],
                                   normalize_embeddings=True)
        kwargs = {"where": where} if where else {}
        result = self.collection.query(
            query_embeddings=vector.tolist(), n_results=min(top_k, count),
            include=["documents", "metadatas", "distances"], **kwargs)
        return [
            {"id": id_, "text": doc, "metadata": meta,
             "score": 1.0 - distance}
            for id_, doc, meta, distance in zip(
                result["ids"][0], result["documents"][0],
                result["metadatas"][0], result["distances"][0])
        ]


def main():
    # ------------------------------------------------------------------
    # Configuration : modifie directement ces valeurs dans le code
    # ------------------------------------------------------------------
    query = "Your search query here"   # requête de recherche
    top_k = 5                          # nombre de résultats
    subject_id = None                  # ex: "MATH101" ou None
    module_id = None                   # ex: "M01" ou None
    index_dir = INDEX_DIR              # ou Path("chemin/vers/index")
    # ------------------------------------------------------------------

    retriever = AcademicRetriever(index_dir)
    hits = retriever.search(query, top_k,
                            subject_id=subject_id,
                            module_id=module_id)

    if not hits:
        print("Aucun résultat.")
        return

    for hit in hits:
        print(f"Score : {hit['score']:.3f}\n{hit['text']}\n")


if __name__ == "__main__":
    main()