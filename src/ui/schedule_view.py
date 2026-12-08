"""Vue du planning : périodes occupées à afficher à côté des séances (P2).

Construit, jour par jour, les blocs « occupés » de l'étudiant, étiquetés selon
leur origine :
- emploi du temps importé (.ics) : « Cours », « Perso » ou « Emploi du temps »
  (fichier complet, cours et perso mélangés) ;
- plages estimées dans le tableau du formulaire : même étiquette + « (estimation) » ;
- emploi du temps académique fourni par P1, s'il existe : « Cours ».
Les examens sont affichés à part par app.py.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from src.schemas import AcademicData, StudentPreferences
from src.tools.calendar_tools import _expand_unavailability, parse_calendar

TZ = ZoneInfo("Europe/Paris")
KIND_LABELS = {"academic": "Cours", "personal": "Perso", "complete": "Emploi du temps"}
ESTIMATED_LABELS = {"academic": "Cours (estimation)", "personal": "Perso (estimation)",
                    "complete": "Cours ou perso (estimation)"}


@dataclass(frozen=True)
class BusyBlock:
    start: datetime
    end: datetime
    label: str          # « Cours », « Perso », « Emploi du temps »…
    detail: str         # titre de l'événement ou motif
    estimated: bool     # True si saisi dans le tableau (estimation)

    @property
    def all_day(self) -> bool:
        return self.start.time() == time.min and self.end - self.start >= timedelta(days=1)


def _split_by_day(start: datetime, end: datetime):
    """Découpe un intervalle qui déborde sur plusieurs jours."""
    cursor = start
    while cursor < end:
        day_end = datetime.combine(cursor.date() + timedelta(days=1), time.min, tzinfo=TZ)
        yield cursor, min(end, day_end)
        cursor = day_end


def busy_blocks_by_day(preferences: StudentPreferences, academic: AcademicData | None = None) -> dict[date, list[BusyBlock]]:
    """Blocs occupés de la période, rangés par jour et triés par heure."""
    blocks: list[BusyBlock] = []

    for event in (academic.timetable if academic else []):
        blocks.append(BusyBlock(event.start.astimezone(TZ), event.end.astimezone(TZ),
                                KIND_LABELS.get(event.source, "Cours"), event.title, False))

    if preferences.calendar_path and preferences.calendar_kind:
        for event in parse_calendar(preferences.calendar_path, preferences.start_date,
                                    preferences.end_date, source=preferences.calendar_kind):
            blocks.append(BusyBlock(event.start.astimezone(TZ), event.end.astimezone(TZ),
                                    KIND_LABELS[preferences.calendar_kind], event.title, False))

    for unav in preferences.unavailability:
        estimated = "estimation" in unav.reason
        if estimated:
            label = ESTIMATED_LABELS.get(unav.kind, "Perso (estimation)")
        else:
            label = KIND_LABELS.get(unav.kind, "Perso")
        detail = "" if estimated else unav.reason
        for start, end in _expand_unavailability(unav, preferences.start_date, preferences.end_date):
            blocks.append(BusyBlock(start, end, label, detail, estimated))

    by_day: dict[date, list[BusyBlock]] = defaultdict(list)
    for block in blocks:
        for start, end in _split_by_day(block.start, block.end):
            if preferences.start_date <= start.date() <= preferences.end_date and end > start:
                by_day[start.date()].append(BusyBlock(start, end, block.label, block.detail, block.estimated))
    for day in by_day:
        by_day[day].sort(key=lambda b: (b.start, b.end))
    return dict(by_day)
