import logging
from datetime import datetime
from math import ceil
from time import perf_counter

from langchain_core.prompts import ChatPromptTemplate
from langchain_ollama import ChatOllama
from pydantic import BaseModel, Field, field_validator

from src.planning.constraints import build_exams_by_subject
from src.config import OLLAMA_MODEL
from src.progress import report_progress, scaled
from src.schemas import Exam, RevisionTask, StudentPreferences, Subject


DEFAULT_MODEL = OLLAMA_MODEL

logger = logging.getLogger(__name__)


class RawTaskDraft(BaseModel):
    title: str = Field(
        description="Titre court de la tâche de révision"
    )
    objective: str = Field(
        description="Objectif pédagogique concret et vérifiable"
    )
    estimated_duration: int = Field(
        ge=30,
        le=180,
        description="Durée estimée en minutes"
    )
    importance: float = Field(
        ge=0.0,
        le=1.0,
        description="Importance décimale entre 0.0 et 1.0"
    )
    document_id: str | None = Field(
        default=None,
        description="ID du support PDF associé si applicable"
    )


    @field_validator("importance", mode="before")
    @classmethod
    def normalize_importance(cls, value):
        value = float(value)
        if 1.0 < value <= 5.0:
            logger.warning(
                "Normalizing importance: %.2f -> %.2f",
                value, value / 5.0,
            )
            return value / 5.0
        return value


class SubjectTaskList(BaseModel):
    tasks: list[RawTaskDraft] = Field(min_length=1)


_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "Tu es un tuteur pédagogique en école d'ingénieurs (filière 2IA). "
            "Décompose la matière en 2 à 5 tâches de révision concrètes. "
            "Chaque tâche doit avoir un objectif vérifiable et une durée réaliste "
            "(multiple de 30 minutes entre 30 et 120). "
            "Utilise uniquement les informations académiques fournies. "
            "Le champ importance doit être un nombre décimal entre 0.0 et 1.0. "
            "Exemples : 0.3 faible, 0.6 moyenne, 0.9 élevée. "
            "Ne jamais utiliser une échelle de 1 à 5. N'invente aucune date.",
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

    weakness_bonus = (
        1.0
        if subject_id in set(preferences.difficult_subjects)
        else 0.4
    )

    urgency_bonus = 0.5

    if exam_start is not None:
        days_left = (
            exam_start.date() - preferences.start_date
        ).days

        if days_left <= 2:
            urgency_bonus = 1.0
        elif days_left <= 5:
            urgency_bonus = 0.8
        elif days_left <= 10:
            urgency_bonus = 0.6
        else:
            urgency_bonus = 0.4

    raw = (
        0.4 * base_importance
        + 0.3 * weakness_bonus
        + 0.3 * urgency_bonus
    )

    return round(max(0.0, min(1.0, raw)), 3)


def _fallback_drafts(
    subject: Subject,
    session_duration: int,
) -> list[RawTaskDraft]:
    """Génère des tâches déterministes si le LLM échoue ou si Ollama est indisponible."""

    if subject.documents:
        ordered_docs = sorted(
            subject.documents,
            key=lambda d: (d.order is None, d.order or 0)
        )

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

    summary_hint = (
        f" ({subject.summary[:120]})"
        if subject.summary
        else ""
    )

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

    Les dates d'examens sont toujours injectées depuis `exams`
    (jamais générées par le LLM).
    """

    total_start = perf_counter()

    completed = completed_task_ids or set()
    exams_by_subject = build_exams_by_subject(exams)
    selected = set(preferences.selected_subjects)

    target_subjects = [
        sub for sub in subjects
        if sub.id in selected
    ]

    logger.info(
        "Starting task decomposition: %d subjects | model=%s | use_llm=%s",
        len(target_subjects),
        model_name,
        use_llm,
    )

    chain = None

    if use_llm:
        llm = ChatOllama(
            model=model_name,
            temperature=0.1
        )

        chain = _PROMPT | llm.with_structured_output(
            SubjectTaskList,
            method="json_schema"
        )

    all_tasks: list[RevisionTask] = []

    for index, subject in enumerate(target_subjects):

        report_progress(scaled(0.30, 0.80, index, len(target_subjects)),
                        f"Découpage en tâches : {subject.name} ({index + 1}/{len(target_subjects)})")
        subject_start = perf_counter()

        exam_start = exams_by_subject.get(subject.id)

        known_doc_ids = {
            doc.id for doc in subject.documents
        }

        drafts: list[RawTaskDraft] | None = None

        logger.info(
            "Processing subject: %s (%s)",
            subject.name,
            subject.id,
        )

        logger.info(
            "RAG context: %d characters | PDF documents: %d",
            len(rag_contexts.get(subject.id, "")),
            len(subject.documents),
        )

        if chain is not None:

            docs_desc = (
                ", ".join(
                    f"{d.id}: {d.title}"
                    for d in subject.documents
                )
                or "Aucun support PDF listé"
            )

            payload = {
                "subject_id": subject.id,
                "subject_name": subject.name,
                "summary": subject.summary or "Non précisé",
                "evaluation": subject.evaluation or "Non précisée",
                "documents": docs_desc,
                "rag_context": rag_contexts.get(
                    subject.id,
                    "Aucun extrait disponible."
                ),
                "session_duration": preferences.session_duration,
                "additional_preferences": (
                    preferences.additional_preferences
                    or "Aucune"
                ),
            }

            for attempt in range(max_retries):

                attempt_start = perf_counter()

                try:
                    logger.info(
                        "LLM decomposition: %s | attempt %d/%d",
                        subject.name,
                        attempt + 1,
                        max_retries,
                    )

                    result: SubjectTaskList = chain.invoke(
                        payload
                    )

                    elapsed = perf_counter() - attempt_start

                    if result and result.tasks:

                        drafts = result.tasks

                        logger.info(
                            "LLM SUCCESS: %s | %d tasks | %.2f seconds",
                            subject.name,
                            len(drafts),
                            elapsed,
                        )

                        for draft in drafts:
                            logger.info(
                                "Task: %s | Duration: %d min | Importance: %.2f",
                                draft.title,
                                draft.estimated_duration,
                                draft.importance,
                            )

                        break

                    logger.warning(
                        "Empty LLM response for %s after %.2f seconds",
                        subject.name,
                        elapsed,
                    )

                except Exception:

                    elapsed = perf_counter() - attempt_start

                    logger.exception(
                        "LLM decomposition FAILED: %s | attempt %d/%d | %.2f seconds",
                        subject.name,
                        attempt + 1,
                        max_retries,
                        elapsed,
                    )

                    continue

        if drafts is None:

            logger.warning(
                "FALLBACK activated for %s | use_llm=%s",
                subject.name,
                use_llm,
            )

            drafts = _fallback_drafts(
                subject,
                preferences.session_duration
            )

            logger.info(
                "Fallback generated %d tasks for %s",
                len(drafts),
                subject.name,
            )

        for idx, draft in enumerate(drafts, start=1):

            task_id = f"{subject.id.lower()}_task_{idx}"

            if task_id in completed:
                logger.info(
                    "Skipping completed task: %s",
                    task_id,
                )
                continue

            rounded_duration = max(
                30,
                int(
                    round(draft.estimated_duration / 30) * 30
                )
            )

            priority = _compute_priority(
                draft.importance,
                subject.id,
                exam_start,
                preferences
            )

            # Ne garde document_id que s'il correspond
            # à un support réellement connu de la matière.

            clean_doc_id = (
                draft.document_id.strip().upper()
                if draft.document_id
                and draft.document_id.strip().upper() in known_doc_ids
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

        logger.info(
            "Subject decomposition completed: %s | %.2f seconds",
            subject.name,
            perf_counter() - subject_start,
        )

    logger.info(
        "TASK DECOMPOSITION COMPLETED | %d tasks | %.2f seconds",
        len(all_tasks),
        perf_counter() - total_start,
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

        n_parts = ceil(
            task.estimated_duration / session_duration
        )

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

    logger.info(
        "Task splitting completed: %d initial tasks -> %d final tasks",
        len(tasks),
        len(split_result),
    )

    return split_result
