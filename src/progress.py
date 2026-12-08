"""Progression de la génération du planning (barre de progression Streamlit).

Les étapes appellent `report_progress(fraction, libellé)`. Pendant l'exécution
du graphe LangGraph, l'information remonte par le flux « custom »
(graph.stream(..., stream_mode=["custom", ...])) jusqu'à app.py, qui met la
barre à jour. En dehors du graphe (tests, scripts), l'appel ne fait rien.
"""


def report_progress(fraction: float, label: str) -> None:
    try:
        from langgraph.config import get_stream_writer

        writer = get_stream_writer()
    except Exception:          # hors exécution LangGraph : rien à faire
        return
    writer({"progress": max(0.0, min(1.0, float(fraction))), "label": label})


def scaled(start: float, end: float, done: int, total: int) -> float:
    """Position entre `start` et `end` après `done` étapes sur `total`."""
    return start + (end - start) * (done / total if total else 1.0)
