from typing import TypedDict
from src.schemas import AcademicData, StudentProfile, StudySchedule

class PlanningState(TypedDict, total=False):
    profile: StudentProfile
    academic: AcademicData
    schedule: StudySchedule
    trace: list[str]
    decision: str
    error: str
