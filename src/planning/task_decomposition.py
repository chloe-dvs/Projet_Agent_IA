from datetime import datetime
from math import ceil

from langchain_core.prompts import ChatPromptTemplate
from langchain_ollama import ChatOllama
from pydantic import BaseModel, Field

from src.planning.constraints import build_exams_by_subject
from src.schemas import Exam, RevisionTask, StudentPreferences, Subject

DEFAULT_MODEL = "qwen2.5:3b"


class RawTaskDraft(BaseModel):
    title: str = Field(description="Titre court de la tâche de révision")
    objective: str = Field(description="Objectif pédagogique concret et vérifiable")
    estimated_duration: int = Field(ge=30, le=180, description="Durée estimée en minutes")
    importance: float = Field(ge=0.0, le=1.0, description="Importance pédagogique entre 0 et 1")
    document_id: str | None = Field(default=None, description="ID du support PDF associé si applicable")


class SubjectTaskList(BaseModel):
    tasks: list[RawTaskDraft] = Field(min_length=1)


_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "Tu es un tuteur pédagogique en école d'ingénieurs (filière 2IA). "
            "Décompose la matière en 2 à 5 tâches de révision concrètes. "
            "Chaque tâche doit avoir un objectif vérifiable et une durée réaliste "
            "(multiple de 30 minutes entre 30 et 120). N'invente aucune date.",
        ),
        (
            "human",
            "Matière : {subject_id} - {subject_name}\n"
            "Résumé : {summary}\n"
            "Évaluation : {evaluation}\n"
            "Supports PDF disponibles : {documents}\n"
            "Extraits du syllabus / cours (RAG) :\n{rag_context}\n\n"
            "Durée idéale d'une séance : {session_duration} minutes.\n"
            "Préférences supplémentaires : {additional_preferences}",
        ),
    ]
)


def _compute_priority(
    base_importance: float,
    subject_id: str,
    exam_start: datetime | None,
    preferences: StudentPreferences,
) -> float:
    """Calcule une priorité normalisée dans [0, 1] à partir de la difficulté et de l'examen."""
    weakness_bonus = 1.0 if subject_id in set(preferences.difficult_subjects) else 0.4

    urgency_bonus = 0.5
    if exam_start is not None:
        days_left = (exam_start.date() - preferences.start_date).days
        if days_left <= 2:
            urgency_bonus = 1.0
        elif days_left <= 5:
            urgency_bonus = 0.8
        elif days_left <= 10:
            urgency_bonus = 0.6
        else:
            urgency_bonus = 0.4

    raw = 0.4 * base_importance + 0.3 * weakness_bonus + 0.3 * urgency_bonus
    return round(max(0.0, min(1.0, raw)), 3)


def _fallback_drafts(subject: Subject, session_duration: int) -> list[RawTaskDraft]:
    """Génère des tâches déterministes si le LLM échoue ou si Ollama est indisponible."""
    if subject.documents:
        ordered_docs = sorted(subject.documents, key=lambda d: (d.order is None, d.order or 0))
        return [
            RawTaskDraft(
                title=doc.title[:80],
                objective=f"Réviser et maîtriser le support : {doc.title}",
                estimated_duration=session_duration,
                importance=0.75,
                document_id=doc.id,
            )
            for doc in ordered_docs[:5]
        ]

    summary_hint = f" ({subject.summary[:120]})" if subject.summary else ""
    return [
        RawTaskDraft(
            title=f"Révision — {subject.name}",
            objective=f"Maîtriser les notions clés de {subject.name}{summary_hint}",
            estimated_duration=session_duration,
            importance=0.75,
        )
    ]


def decompose_tasks(
    subjects: list[Subject],
    rag_contexts: dict[str, str],
    exams: list[Exam],
    preferences: StudentPreferences,
    completed_task_ids: set[str] | None = None,
    model_name: str = DEFAULT_MODEL,
    use_llm: bool = True,
    max_retries: int = 2,
) -> list[RevisionTask]:
    """Décompose les matières sélectionnées en tâches structurées.

    Les dates d'examens sont toujours injectées depuis `exams` (jamais générées par le LLM).
    """
    completed = completed_task_ids or set()
    exams_by_subject = build_exams_by_subject(exams)
    selected = set(preferences.selected_subjects)
    target_subjects = [sub for sub in subjects if sub.id in selected]

    chain = None
    if use_llm:
        llm = ChatOllama(model=model_name, temperature=0.1)
        chain = _PROMPT | llm.with_structured_output(SubjectTaskList)

    all_tasks: list[RevisionTask] = []

    for subject in target_subjects:
        exam_start = exams_by_subject.get(subject.id)
        known_doc_ids = {doc.id for doc in subject.documents}
        drafts: list[RawTaskDraft] | None = None

        if chain is not None:
            docs_desc = (
                ", ".join(f"{d.id}: {d.title}" for d in subject.documents)
                or "Aucun support PDF listé"
            )
            payload = {
                "subject_id": subject.id,
                "subject_name": subject.name,
                "summary": subject.summary or "Non précisé",
                "evaluation": subject.evaluation or "Non précisée",
                "documents": docs_desc,
                "rag_context": rag_contexts.get(subject.id, "Aucun extrait disponible."),
                "session_duration": preferences.session_duration,
                "additional_preferences": preferences.additional_preferences or "Aucune",
            }
            for _ in range(max_retries):
                try:
                    result: SubjectTaskList = chain.invoke(payload)
                    if result and result.tasks:
                        drafts = result.tasks
                        break
                except Exception:
                    continue

        if drafts is None:
            drafts = _fallback_drafts(subject, preferences.session_duration)

        for idx, draft in enumerate(drafts, start=1):
            task_id = f"{subject.id.lower()}_task_{idx}"
            if task_id in completed:
                continue

            rounded_duration = max(30, int(round(draft.estimated_duration / 30) * 30))
            priority = _compute_priority(draft.importance, subject.id, exam_start, preferences)

            # Ne garde document_id que s'il correspond à un support réellement connu de la matière
            clean_doc_id = (
                draft.document_id.strip().upper()
                if draft.document_id and draft.document_id.strip().upper() in known_doc_ids
                else None
            )

            all_tasks.append(
                RevisionTask(
                    id=task_id,
                    subject_id=subject.id,
                    document_id=clean_doc_id,
                    title=draft.title,
                    objective=draft.objective,
                    estimated_duration=rounded_duration,
                    priority=priority,
                    deadline=exam_start,
                )
            )

    return all_tasks


def split_long_tasks(
    tasks: list[RevisionTask],
    session_duration: int,
) -> list[RevisionTask]:
    """Découpe les tâches dépassant `session_duration` en sous-tâches planifiables."""
    split_result: list[RevisionTask] = []

    for task in tasks:
        if task.estimated_duration <= session_duration:
            split_result.append(task)
            continue

        n_parts = ceil(task.estimated_duration / session_duration)
        remaining = task.estimated_duration
        for part in range(1, n_parts + 1):
            chunk = min(session_duration, remaining)
            remaining -= chunk
            split_result.append(
                RevisionTask(
                    id=f"{task.id}_p{part}",
                    subject_id=task.subject_id,
                    document_id=task.document_id,
                    title=f"{task.title} ({part}/{n_parts})",
                    objective=task.objective,
                    estimated_duration=max(30, chunk),
                    priority=task.priority,
                    deadline=task.deadline,
                )
            )

    return split_result