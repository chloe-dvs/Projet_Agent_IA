"""Validation — implementation pending."""

"""Validate extracted academic data."""

import re
from collections import Counter
from datetime import date, datetime
from dataclasses import dataclass, field

from src.schemas import AcademicData


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0

    def add_error(self, message: str):
        self.errors.append(message)

    def add_warning(self, message: str):
        self.warnings.append(message)


# --------------------------------------------------
# 1. Missing fields
# --------------------------------------------------

def is_missing(value) -> bool:
    return (
        value is None
        or isinstance(value, str) and not value.strip()
        or isinstance(value, (list, dict)) and not value
    )


def check_missing_fields(
    item,
    required_fields,
    optional_fields,
    report,
    context
):
    for name in required_fields:
        value = getattr(item, name, None)

        if is_missing(value):
            report.add_error(
                f"{context}: missing required field '{name}'"
            )

    for name in optional_fields:
        value = getattr(item, name, None)

        if is_missing(value):
            report.add_warning(
                f"{context}: missing optional field '{name}'"
            )


# --------------------------------------------------
# 2. Duplicates
# --------------------------------------------------

def check_duplicates(data, report):

    # Same ID with different module names is allowed.
    module_keys = [
        (
            module.id,
            module.module_name.strip().casefold()
        )
        for module in data.modules
    ]

    for key, count in Counter(module_keys).items():
        if count > 1:
            report.add_warning(
                f"Duplicate module: {key} ({count} occurrences)"
            )

    # Check duplicate subjects inside each module.
    for module in data.modules:

        subject_keys = [
            (subject.id, subject.name.strip().casefold())
            for subject in module.subjects
        ]

        for key, count in Counter(subject_keys).items():
            if count > 1:
                report.add_warning(
                    f"Module {module.module_name}: "
                    f"duplicate subject {key}"
                )


# --------------------------------------------------
# 3. References
# --------------------------------------------------

def check_references(data, report):

    module_ids = {
        module.id for module in data.modules
    }

    for module in data.modules:
        for subject in module.subjects:

            # Check whether the referenced module exists.
            if subject.module_id not in module_ids:
                report.add_error(
                    f"Subject {subject.id}: "
                    f"unknown module '{subject.module_id}'"
                )

            # Check whether the subject references its parent.
            elif subject.module_id != module.id:
                report.add_error(
                    f"Subject {subject.id}: references "
                    f"{subject.module_id} instead of {module.id}"
                )

            # Extract the module ID from the subject code.
            expected_module_id = re.sub(
                r"[-.]\d+$", "", subject.id
            )

            # An inconsistent prefix is only a warning.
            if expected_module_id != module.id:
                report.add_warning(
                    f"Subject {subject.id}: inconsistent "
                    f"module ID '{expected_module_id}', "
                    f"assigned to '{module.id}'"
                )


# --------------------------------------------------
# 4. Dates
# --------------------------------------------------

def parse_date(value):

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    if not isinstance(value, str):
        return None

    formats = [
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%Y/%m/%d",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue

    try:
        return datetime.fromisoformat(value).date()
    except ValueError:
        return None


def check_dates(data, report):

    collections = {
        "Exam": getattr(data, "exams", []),
        "Timetable": getattr(data, "timetable", [])
    }

    for entity, items in collections.items():
        for index, item in enumerate(items):

            context = f"{entity} {index + 1}"
            parsed_dates = {}

            for name in ("date", "start_date", "end_date"):

                if not hasattr(item, name):
                    continue

                value = getattr(item, name)

                if is_missing(value):
                    report.add_warning(
                        f"{context}: missing {name}"
                    )
                    continue

                parsed = parse_date(value)

                if parsed is None:
                    report.add_error(
                        f"{context}: invalid {name}: {value}"
                    )
                else:
                    parsed_dates[name] = parsed

            start = parsed_dates.get("start_date")
            end = parsed_dates.get("end_date")

            if start and end and start > end:
                report.add_error(
                    f"{context}: start date is after end date"
                )


# --------------------------------------------------
# 5. Academic values
# --------------------------------------------------

def check_academic_values(data, report):

    for module in data.modules:
        for subject in module.subjects:

            if subject.ects is not None and subject.ects < 0:
                report.add_error(
                    f"Subject {subject.id}: negative ECTS"
                )

            coefficient = getattr(subject, "coefficient", None)

            if coefficient is not None and coefficient < 0:
                report.add_error(
                    f"Subject {subject.id}: negative coefficient"
                )


# --------------------------------------------------
# 6. Main validation function
# --------------------------------------------------

def validate_academic_data(
    data: AcademicData
) -> ValidationReport:

    report = ValidationReport()

    if not data.modules:
        report.add_error("No modules found")

    for module in data.modules:

        check_missing_fields(
            item=module,
            required_fields=[
                "id",
                "module_name",
                "programme",
                "subjects"
            ],
            optional_fields=[],
            report=report,
            context=f"Module {module.id}"
        )

        for subject in module.subjects:

            check_missing_fields(
                item=subject,
                required_fields=[
                    "id",
                    "name",
                    "module_id"
                ],
                optional_fields=[
                    "ects",
                    "summary",
                    "prerequisites",
                    "evaluation",
                    "teaching_method_and_organization"
                ],
                report=report,
                context=f"Subject {subject.id}"
            )

    check_duplicates(data, report)
    check_references(data, report)
    check_dates(data, report)
    check_academic_values(data, report)

    return report

