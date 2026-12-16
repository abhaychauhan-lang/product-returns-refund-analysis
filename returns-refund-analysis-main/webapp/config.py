"""
webapp/config.py
----------------
Web application configuration bridging shared ETL paths and logging setup.
"""

from __future__ import annotations

import sys
from pathlib import Path

WEBAPP_DIR: Path = Path(__file__).resolve().parent
PROJECT_ROOT: Path = WEBAPP_DIR.parent
PYTHON_DIR: Path = PROJECT_ROOT / "python"
TEMPLATE_PATH: Path = WEBAPP_DIR / "templates" / "index.html"

if str(PYTHON_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_DIR))

from config import (  # noqa: E402
    CLEANED_DIR,
    DOCS_DIR,
    DataValidationError,
    MissingDatasetError,
    ReturnsAnalysisError,
    get_logger,
    read_required_csv,
)

APP_TITLE = "Product Returns & Refund Analysis"
APP_DESCRIPTION = "Interactive Star Schema Analytics & Data Quality Dashboard"
APP_VERSION = "1.1.0"

__all__ = [
    "APP_DESCRIPTION",
    "APP_TITLE",
    "APP_VERSION",
    "CLEANED_DIR",
    "DOCS_DIR",
    "DataValidationError",
    "MissingDatasetError",
    "PROJECT_ROOT",
    "PYTHON_DIR",
    "ReturnsAnalysisError",
    "TEMPLATE_PATH",
    "WEBAPP_DIR",
    "get_logger",
    "read_required_csv",
]
