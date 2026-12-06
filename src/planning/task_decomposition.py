from datetime import datetime
from math import ceil
from zoneinfo import ZoneInfo

from langchain_core.prompts import ChatPromptTemplate
from langchain_ollama import ChatOllama
from pydantic import BaseModel, Field

from src.schemas import Exam, Module, RevisionTask, StudentPreferences

TZ = ZoneInfo("Europe/Paris")
DEFAULT_MODEL = "qwen2.5:3b"


class RawTaskDraft(BaseModel):
    title: str = Field(description="Titre court de la tâche de révision")
    objective: str = Field(description="Objectif pédagogique concret et vérifiable")
    estimated_duration: int = Field(ge=30, le=180, description="Durée estimée en minutes")
    importance: float = Field(ge=0.0, le=1.0, description="Importance pédagogique entre 0 et 1")


class ModuleTaskList(BaseModel):
    tasks: list[RawTaskDraft] = Field(min_length=1)


_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "Tu es un tuteur pédagogique en école d'ingénieurs (filière 2IA). "
            "Décompose le contenu du module en 2 à 5 tâches de révision concrètes. "
            "Chaque tâche doit avoir un objectif vérifiable et une durée réaliste "
            "(multiple de 30 minutes entre 30 et 120). N'invente aucune date.",
        ),
        (
            "human",
            "Module : {module_id} - {module_name}\n"
            "Chapitres : {chapters}\n"
            "Objectifs connus : {objectives}\n"
            "Extraits du syllabus (RAG) :\n{rag_context}\n\n"
            "Durée idéale d'une séance : {session_duration} minutes.\n"
            "Préférences supplémentaires : {additional_preferences}",
        ),
    ]
)


def _compute_priority(
    base_importance: float,
    module_id: str,
    exam: Exam | None,
    preferences: StudentPreferences,
) -> float:
    """Calcule une priorité normalisée dans [0, 1] à partir de la maîtrise et de l'examen."""
    mastery = preferences.mastery_levels.get(module_id, 3)
    weakness_bonus = (6 - mastery) / 5.0  # maîtrise 1 -> 1.0, maîtrise 5 -> 0.2

    urgency_bonus = 0.5
    if exam is not None:
        days_left = (exam.start.date() - preferences.start_date).days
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


def _fallback_drafts(module: Module, session_duration: int) -> list[RawTaskDraft]:
    """Génère des tâches déterministes si le LLM échoue ou si Ollama est indisponible."""
    sources = module.learning_objectives or module.chapters
    if not sources:
        return [
            RawTaskDraft(
                title=f"Révision générale — {module.name}",
                objective=f"Maîtriser les notions clés du module {module.name}",
                estimated_duration=session_duration,
                importance=0.7,
            )
        ]

    return [
        RawTaskDraft(
            title=item[:80],
            objective=f"Réviser et savoir appliquer : {item}",
            estimated_duration=session_duration,
            importance=0.75,
        )
        for item in sources[:5]
    ]


def decompose_tasks(
    modules: list[Module],
    rag_contexts: dict[str, str],
    exams: list[Exam],
    preferences: StudentPreferences,
    completed_task_ids: set[str] | None = None,
    model_name: str = DEFAULT_MODEL,
    use_llm: bool = True,
    max_retries: int = 2,
) -> list[RevisionTask]:
    """Décompose les modules sélectionnés en tâches structurées.

    Les dates d'examens sont toujours injectées depuis `exams` (jamais générées par le LLM).
    """
    completed = completed_task_ids or set()
    exams_by_module = {e.module_id: e for e in exams}
    selected = set(preferences.selected_modules)
    target_modules = [m for m in modules if m.id in selected]

    chain = None
    if use_llm:
        llm = ChatOllama(model=model_name, temperature=0.1)
        chain = _PROMPT | llm.with_structured_output(ModuleTaskList)

    all_tasks: list[RevisionTask] = []

    for module in target_modules:
        exam = exams_by_module.get(module.id)
        drafts: list[RawTaskDraft] | None = None

        if chain is not None:
            payload = {
                "module_id": module.id,
                "module_name": module.name,
                "chapters": ", ".join(module.chapters) or "Non précisés",
                "objectives": ", ".join(module.learning_objectives) or "Non précisés",
                "rag_context": rag_contexts.get(module.id, "Aucun extrait disponible."),
                "session_duration": preferences.session_duration,
                "additional_preferences": preferences.additional_preferences or "Aucune",
            }
            for _ in range(max_retries):
                try:
                    result: ModuleTaskList = chain.invoke(payload)
                    if result and result.tasks:
                        drafts = result.tasks
                        break
                except Exception:
                    continue

        if drafts is None:
            drafts = _fallback_drafts(module, preferences.session_duration)

        for idx, draft in enumerate(drafts, start=1):
            task_id = f"{module.id.lower()}_task_{idx}"
            if task_id in completed:
                continue

            # Arrondi au multiple de 30 min le plus proche
            rounded_duration = max(30, int(round(draft.estimated_duration / 30) * 30))
            priority = _compute_priority(draft.importance, module.id, exam, preferences)

            all_tasks.append(
                RevisionTask(
                    id=task_id,
                    module_id=module.id,
                    title=draft.title,
                    objective=draft.objective,
                    estimated_duration=rounded_duration,
                    priority=priority,
                    deadline=exam.start if exam else None,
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
                    module_id=task.module_id,
                    title=f"{task.title} ({part}/{n_parts})",
                    objective=task.objective,
                    estimated_duration=max(30, chunk),
                    priority=task.priority,
                    deadline=task.deadline,
                )
            )

    return split_result