"""
config.py
---------
Centralized paths, domain constants, custom exceptions, and structured logging
configuration shared across the Product Returns & Refund Analysis pipeline.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Iterable

import pandas as pd

# ---------------------------------------------------------------------------
# Filesystem paths
# ---------------------------------------------------------------------------
PYTHON_DIR: Path = Path(__file__).resolve().parent
PROJECT_ROOT: Path = PYTHON_DIR.parent
DATA_DIR: Path = PROJECT_ROOT / "data"
RAW_DIR: Path = DATA_DIR / "raw"
CLEANED_DIR: Path = DATA_DIR / "cleaned"
POWERBI_DATA_DIR: Path = PROJECT_ROOT / "powerbi" / "powerbi_data"
ASSETS_DIR: Path = PROJECT_ROOT / "assets"
SQL_DIR: Path = PROJECT_ROOT / "sql"
DOCS_DIR: Path = PROJECT_ROOT / "docs"

# ---------------------------------------------------------------------------
# Domain & pipeline constants
# ---------------------------------------------------------------------------
SEED: int = 42
FX_USD_TO_INR: float = 85.0

CANONICAL_REASONS: tuple[str, ...] = (
    "Defective",
    "Wrong Item",
    "Size/Fit",
    "Not as Described",
    "Changed Mind",
    "Late Delivery",
    "Damaged in Transit",
)

REASON_CANONICAL_MAP: dict[str, str] = {
    "defective": "Defective",
    "wrong item": "Wrong Item",
    "size/fit": "Size/Fit",
    "size / fit": "Size/Fit",
    "not as described": "Not as Described",
    "changed mind": "Changed Mind",
    "late delivery": "Late Delivery",
    "damaged in transit": "Damaged in Transit",
}

REASON_METADATA: list[tuple[str, str, str, int]] = [
    ("RSN-01", "Defective", "Product Quality", 1),
    ("RSN-02", "Wrong Item", "Fulfillment Error", 1),
    ("RSN-03", "Size/Fit", "Sizing & Merchandising", 1),
    ("RSN-04", "Not as Described", "Listing Accuracy", 1),
    ("RSN-05", "Changed Mind", "Customer Preference", 0),
    ("RSN-06", "Late Delivery", "Logistics & SLA", 1),
    ("RSN-07", "Damaged in Transit", "Packaging & Carrier", 1),
    ("RSN-08", "Unknown", "Unclassified", 0),
]

RAW_SCHEMAS: dict[str, tuple[str, ...]] = {
    "products.csv": (
        "product_id",
        "product_name",
        "category",
        "sub_category",
        "brand",
        "unit_price",
        "unit_cost",
    ),
    "orders.csv": (
        "order_id",
        "customer_id",
        "order_date",
        "channel",
        "region",
        "payment_method",
    ),
    "order_items.csv": (
        "order_item_id",
        "order_id",
        "product_id",
        "quantity",
        "unit_price",
        "discount_pct",
        "line_total",
    ),
    "returns.csv": (
        "return_id",
        "order_id",
        "product_id",
        "return_date",
        "return_qty",
        "return_reason",
        "refund_amount",
        "refund_status",
    ),
}


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------
class ReturnsAnalysisError(Exception):
    """Base exception for the Product Returns & Refund Analysis project."""


class MissingDatasetError(ReturnsAnalysisError, FileNotFoundError):
    """Raised when a required raw or cleaned dataset file is missing."""


class DataValidationError(ReturnsAnalysisError, ValueError):
    """Raised when an input dataset fails schema or invariant validation."""


class DatabaseLoadError(ReturnsAnalysisError, RuntimeError):
    """Raised when loading or validating the Star Schema database fails."""


# ---------------------------------------------------------------------------
# Structured logging
# ---------------------------------------------------------------------------
def get_logger(name: str, level: int | str | None = None) -> logging.Logger:
    """Return a consistently formatted logger without duplicating handlers."""
    logger = logging.getLogger(name)
    resolved_level = level if level is not None else os.getenv("LOG_LEVEL", "INFO")
    if isinstance(resolved_level, str):
        resolved_level = getattr(logging, resolved_level.upper(), logging.INFO)
    logger.setLevel(resolved_level)

    if not logger.handlers:
        handler = logging.StreamHandler(stream=sys.stdout)
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.propagate = False

    return logger


# ---------------------------------------------------------------------------
# Shared I/O & schema validation helpers
# ---------------------------------------------------------------------------
def validate_required_columns(
    df: pd.DataFrame,
    required_columns: Iterable[str],
    dataset_name: str,
) -> None:
    """Ensure all required columns are present in a DataFrame."""
    missing = [col for col in required_columns if col not in df.columns]
    if missing:
        raise DataValidationError(
            f"Dataset '{dataset_name}' is missing required columns: {missing}"
        )


def read_required_csv(
    path: Path,
    required_columns: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Read a CSV file and optionally validate its required columns."""
    if not path.exists():
        raise MissingDatasetError(f"Required dataset file not found: {path}")
    df = pd.read_csv(path)
    if required_columns is not None:
        validate_required_columns(df, required_columns, path.name)
    return df
