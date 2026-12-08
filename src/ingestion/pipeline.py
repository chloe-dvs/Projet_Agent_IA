"""Pipeline — implementation pending."""

"""Run the academic data ingestion pipeline."""

import logging
from pathlib import Path

from src.schemas import AcademicData

from src.ingestion.document_parser import INPUT_DIR, OUTPUT_DIR
from src.ingestion.academic_extraction import extract_academic_data
from src.ingestion.validation import validate_academic_data


logger = logging.getLogger(__name__)


def run_pipeline(
    folder_path: str | Path = INPUT_DIR,
    output_path: str | Path = Path(OUTPUT_DIR) / "academic_data.json",
    programme: str = "2IA",
    lang: str = "fr"
) -> AcademicData:

    # ----------------------------------------------
    # Step 1: Extraction
    # ----------------------------------------------

    logger.info("Starting academic data extraction")

    data = extract_academic_data(
        folder_path=folder_path,
        programme=programme,
        lang=lang
    )

    logger.info(
        "Extracted %d modules and %d subjects",
        len(data.modules),
        len(data.subjects)
    )

    # ----------------------------------------------
    # Step 2: Validation
    # ----------------------------------------------

    logger.info("Starting academic data validation")

    report = validate_academic_data(data)

    for warning in report.warnings:
        logger.warning(warning)

    for error in report.errors:
        logger.error(error)

    logger.info(
        "Validation completed: %d errors, %d warnings",
        len(report.errors),
        len(report.warnings)
    )

    # Only errors stop the pipeline.
    if not report.is_valid:
        raise ValueError(
            "Academic data validation failed"
        )

    # ----------------------------------------------
    # Step 3: Save validated data
    # ----------------------------------------------

    output_path = Path(output_path)

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    output_path.write_text(
        data.model_dump_json(
            indent=2,
            serialize_as_any=True
        ),
        encoding="utf-8"
    )

    logger.info(
        "Academic data saved to %s",
        output_path
    )

    return data


if __name__ == "__main__":

    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s:%(name)s:%(message)s"
    )

    data = run_pipeline()

    print("\nPipeline completed successfully")
    print(f"Number of modules: {len(data.modules)}")
    print(f"Number of subjects: {len(data.subjects)}")
