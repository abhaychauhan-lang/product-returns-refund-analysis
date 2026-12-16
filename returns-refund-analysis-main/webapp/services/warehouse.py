"""
webapp/services/warehouse.py
----------------------------
Thread-safe warehouse repository loading and enriching the cleaned Star Schema
tables from data/cleaned/ for fast in-memory dashboard slicing.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from webapp.config import CLEANED_DIR, MissingDatasetError, get_logger, read_required_csv

logger = get_logger(__name__)

_CACHE_LOCK = threading.RLock()
_WAREHOUSE_CACHE: dict[Path, dict[str, Any]] = {}


def load_warehouse(cleaned_dir: Path = CLEANED_DIR) -> dict[str, Any]:
    """Load and enrich Star Schema CSVs into an in-memory cache."""
    resolved_dir = cleaned_dir.resolve()
    with _CACHE_LOCK:
        if resolved_dir in _WAREHOUSE_CACHE:
            return _WAREHOUSE_CACHE[resolved_dir]

        summary_path = resolved_dir / "data_quality_summary.json"
        if not summary_path.exists():
            raise MissingDatasetError(f"Missing data quality summary file: {summary_path}")

        logger.info("Loading cleaned Star Schema warehouse from %s", resolved_dir)
        dim_product = read_required_csv(resolved_dir / "dim_product.csv")
        dim_date = read_required_csv(resolved_dir / "dim_date.csv")
        dim_reason = read_required_csv(resolved_dir / "dim_reason.csv")
        fact_oi = read_required_csv(resolved_dir / "fact_order_items.csv")
        fact_ret = read_required_csv(resolved_dir / "fact_returns.csv")
        orphans = read_required_csv(resolved_dir / "orphan_returns.csv")

        with open(summary_path, encoding="utf-8") as f:
            dq_summary = json.load(f)

        oi_full = (
            fact_oi.merge(
                dim_product[["product_id", "product_name", "category", "sub_category", "brand"]],
                on="product_id",
                how="left",
            ).merge(
                dim_date[["date_key", "full_date", "year_month"]],
                left_on="order_date_key",
                right_on="date_key",
                how="left",
            )
        )

        ret_full = (
            fact_ret.merge(
                dim_product[["product_id", "product_name", "category", "sub_category", "brand"]],
                on="product_id",
                how="left",
            )
            .merge(
                dim_reason[["reason_id", "return_reason", "reason_category", "is_controllable"]],
                on="reason_id",
                how="left",
            )
            .merge(
                dim_date[["date_key", "full_date", "year_month"]],
                left_on="return_date_key",
                right_on="date_key",
                how="left",
            )
            .merge(fact_oi[["order_item_id", "channel", "region"]], on="order_item_id", how="left")
        )
        ret_full["channel"] = ret_full["channel"].fillna("Unknown")
        ret_full["region"] = ret_full["region"].fillna("Unknown")

        warehouse = {
            "dim_product": dim_product,
            "dim_date": dim_date,
            "dim_reason": dim_reason,
            "oi_full": oi_full,
            "ret_full": ret_full,
            "orphans": orphans,
            "dq_summary": dq_summary,
        }
        _WAREHOUSE_CACHE[resolved_dir] = warehouse
        return warehouse


def clear_warehouse_cache() -> None:
    """Invalidate cached warehouse datasets after an ETL refresh."""
    with _CACHE_LOCK:
        _WAREHOUSE_CACHE.clear()
        logger.info("Warehouse cache cleared.")
