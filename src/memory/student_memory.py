"""Mémoire individuelle des étudiants (P2) — fichiers JSON par étudiant.

data/students/<student_id>/
    profile.json   -> StudentProfile (préférences + persona)
    progress.json  -> liste de StudentFeedback

Chaque étudiant a son propre dossier : les données ne se mélangent jamais
entre étudiants, ni avec la base académique commune (data/academic/).
L'état d'exécution du graphe reste géré par le checkpointer LangGraph (P4).
"""

import json
import re
from pathlib import Path

from src.schemas import StudentFeedback, StudentProfile

DEFAULT_BASE_DIR = Path("data/students")
_VALID_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _student_dir(student_id: str, base_dir: Path | str = DEFAULT_BASE_DIR) -> Path:
    """Dossier de l'étudiant. Refuse les identifiants qui pourraient sortir du dossier."""
    if not _VALID_ID.match(student_id):
        raise ValueError(f"student_id invalide : {student_id!r} (lettres, chiffres, - et _ uniquement)")
    return Path(base_dir) / student_id


def load_student_profile(student_id: str, base_dir: Path | str = DEFAULT_BASE_DIR) -> StudentProfile | None:
    """Profil enregistré, ou None si l'étudiant est nouveau."""
    path = _student_dir(student_id, base_dir) / "profile.json"
    if not path.exists():
        return None
    return StudentProfile.model_validate_json(path.read_text(encoding="utf-8"))


def save_student_profile(student_id: str, profile: StudentProfile, base_dir: Path | str = DEFAULT_BASE_DIR) -> Path:
    """Enregistre le profil (à appeler après accord de l'étudiant)."""
    if profile.student_id != student_id:
        raise ValueError("student_id du profil différent de celui demandé")
    folder = _student_dir(student_id, base_dir)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "profile.json"
    path.write_text(profile.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_progress(student_id: str, base_dir: Path | str = DEFAULT_BASE_DIR) -> list[StudentFeedback]:
    path = _student_dir(student_id, base_dir) / "progress.json"
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [StudentFeedback.model_validate(item) for item in raw]


def update_progress(student_id: str, feedback: StudentFeedback, base_dir: Path | str = DEFAULT_BASE_DIR) -> list[StudentFeedback]:
    """Ajoute un retour de séance. Un nouveau retour sur la même séance remplace l'ancien."""
    history = [f for f in load_progress(student_id, base_dir) if f.session_id != feedback.session_id]
    history.append(feedback)
    folder = _student_dir(student_id, base_dir)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "progress.json").write_text(
        json.dumps([f.model_dump(mode="json") for f in history], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return history
