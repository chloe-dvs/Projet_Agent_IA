from pathlib import Path
import logging
from src.schemas import AcademicData
from src.ingestion.document_parser import extract, INPUT_DIR

logger = logging.getLogger(__name__)


def extract_academic_data(folder_path: str | Path = INPUT_DIR,
                          programme: str = "2IA", lang: str = "fr") -> AcademicData:
    folder = Path(folder_path)
    if not folder.is_dir():
        raise NotADirectoryError(folder)
    files = sorted(p for p in folder.rglob("*") if p.is_file()
                   and p.suffix.lower() == ".pdf" and not p.stem.endswith("_synthese"))
    if not files:
        raise ValueError(f"No PDFs found in {folder}")
    modules = {}
    for path in files:
        try:
            module = extract(path, lang, programme)
        except Exception as exc:
            logger.error("%s: %s", path, exc)
            continue
        key = (module.id, module.module_name)
        if key in modules:
            logger.warning("Duplicate module: %s", key)
            continue

        modules[key] = module
    if not modules:
        raise ValueError("No modules extracted")
    return AcademicData(modules=list(modules.values()))


# if __name__ == "__main__":
#     logging.basicConfig(level=logging.INFO)
#     data = extract_academic_data()
    # print(data.model_dump_json(indent=2, serialize_as_any=True))
    # print(f"Number of modules: {len(data.modules)}")
    # print(f"Number of subjects: {len(data.subjects)}")
