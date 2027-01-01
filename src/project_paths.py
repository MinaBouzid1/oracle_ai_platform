from pathlib import Path
from typing import Union


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
ORACLE_EXPORTS_DIR = DATA_DIR / "oracle_exports"
SYNTHETIC_DATA_DIR = DATA_DIR / "synthetic_data"
DOCUMENTS_DIR = DATA_DIR / "documents"


def resolve_project_path(path: Union[str, Path]) -> Path:
    resolved = Path(path)
    if resolved.is_absolute():
        return resolved
    return PROJECT_ROOT / resolved
