"""
test_analytics_and_dq.py
------------------------
Unit and integration tests for analytics.py, config.py, data_quality_checks.py,
load_to_oracle.py (SQLite parity), generate_data.py, and export_static_site.py.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PYTHON_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = PYTHON_DIR.parent
if str(PYTHON_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_DIR))

from analytics import (  # noqa: E402
    compute_category_performance,
    compute_monthly_trends,
    compute_product_performance,
    compute_reason_breakdown,
    safe_pct_array,
    safe_pct_scalar,
)
from clean_and_merge import build_dim_date, build_dq_flags  # noqa: E402
from config import (  # noqa: E402
    CLEANED_DIR,
    POWERBI_DATA_DIR,
    RAW_DIR,
    DataValidationError,
    MissingDatasetError,
    read_required_csv,
)
from data_quality_checks import run_quality_checks  # noqa: E402
from export_static_site import export_static_bundle  # noqa: E402
from generate_data import generate_dataset  # noqa: E402
from load_to_oracle import run_sqlite_validation  # noqa: E402


def test_safe_pct_helpers() -> None:
    """Zero denominators return 0.0 cleanly without division errors."""
    assert safe_pct_scalar(25, 200) == 12.5
    assert safe_pct_scalar(10, 0) == 0.0

    arr = safe_pct_array(np.array([10, 5, 0]), np.array([100, 0, 0]))
    assert list(arr) == [10.0, 0.0, 0.0]


def test_build_dq_flags_vectorized() -> None:
    """Vectorized DQ flag builder produces exact expected pipe-delimited flags."""
    df = pd.DataFrame(
        [
            {
                "is_orphan": 0,
                "orphan_type": "MATCHED",
                "is_over_return": 0,
                "is_invalid_qty": 0,
                "is_negative_refund": 0,
                "is_null_refund": 0,
                "is_unparseable_date": 0,
                "is_non_iso_date": 0,
                "is_null_reason": 0,
                "was_messy_reason": 0,
            },
            {
                "is_orphan": 1,
                "orphan_type": "MISSING_ORDER",
                "is_over_return": 0,
                "is_invalid_qty": 0,
                "is_negative_refund": 1,
                "is_null_refund": 0,
                "is_unparseable_date": 0,
                "is_non_iso_date": 1,
                "is_null_reason": 1,
                "was_messy_reason": 0,
            },
            {
                "is_orphan": 0,
                "orphan_type": "MATCHED",
                "is_over_return": 1,
                "is_invalid_qty": 1,
                "is_negative_refund": 0,
                "is_null_refund": 1,
                "is_unparseable_date": 1,
                "is_non_iso_date": 1,
                "is_null_reason": 0,
                "was_messy_reason": 1,
            },
        ]
    )
    flags = build_dq_flags(df).tolist()
    assert flags[0] == "CLEAN"
    assert flags[1] == "ORPHAN:MISSING_ORDER|NEG_REFUND_ABS|MIXED_DATE_PARSED|NULL_REASON"
    assert flags[2] == "OVER_RETURN_CAPPED|INVALID_QTY_ZEROED|NULL_REFUND_IMPUTED|BAD_DATE_IMPUTED|REASON_STANDARDIZED"


def test_build_dim_date_weekend_flags() -> None:
    """DIM_DATE accurately marks Saturday/Sunday as weekend=1."""
    dim_d = build_dim_date(pd.Timestamp("2024-05-03"), pd.Timestamp("2024-05-05"))  # Fri, Sat, Sun
    assert dim_d["date_key"].tolist() == [20240503, 20240504, 20240505]
    assert dim_d["is_weekend"].tolist() == [0, 1, 1]


def test_analytics_empty_slice_handling() -> None:
    """Analytical functions handle empty filtered slices without errors."""
    dim_product = pd.read_csv(CLEANED_DIR / "dim_product.csv")
    dim_reason = pd.read_csv(CLEANED_DIR / "dim_reason.csv")
    dim_date = pd.read_csv(CLEANED_DIR / "dim_date.csv")
    empty_oi = pd.read_csv(CLEANED_DIR / "fact_order_items.csv").iloc[0:0]
    empty_ret = pd.read_csv(CLEANED_DIR / "fact_returns.csv").iloc[0:0]

    prod_df = compute_product_performance(dim_product, empty_oi, empty_ret, include_zero_sales=False)
    cat_df = compute_category_performance(prod_df)
    r_overall, r_cat = compute_reason_breakdown(empty_ret, dim_product, dim_reason)
    monthly_df = compute_monthly_trends(empty_oi, empty_ret, dim_date)

    assert prod_df.empty
    assert cat_df.empty
    assert r_overall.empty
    assert r_cat.empty
    assert monthly_df.empty


def test_read_required_csv_validation(tmp_path: Path) -> None:
    """Missing files and missing schema columns raise explicit domain exceptions."""
    with pytest.raises(MissingDatasetError):
        read_required_csv(tmp_path / "does_not_exist.csv")

    bad_csv = tmp_path / "bad.csv"
    pd.DataFrame([{"col_a": 1}]).to_csv(bad_csv, index=False)
    with pytest.raises(DataValidationError):
        read_required_csv(bad_csv, required_columns=["col_a", "col_b"])


def test_quality_checks_and_sqlite_parity() -> None:
    """All 10 DQ checks and all 5 SQLite Star Schema parity checks pass."""
    dq_res = run_quality_checks(report_path=None)
    assert dq_res["all_passed"] is True
    assert len(dq_res["checks"]) == 10

    sql_res = run_sqlite_validation(cleaned_dir=CLEANED_DIR, powerbi_dir=POWERBI_DATA_DIR)
    assert sql_res["product_parity"] is True
    assert sql_res["category_parity"] is True
    assert sql_res["reasons_parity"] is True
    assert sql_res["monthly_parity"] is True
    assert sql_res["orphan_count_parity"] is True


def test_generate_dataset_deterministic_in_tmp(tmp_path: Path) -> None:
    """Data generator with seed=42 reproduces exact raw products & orders in an isolated temp dir."""
    summary = generate_dataset(output_dir=tmp_path)
    assert summary["products"] == 50
    assert summary["orders"] == 5000
    pd.testing.assert_frame_equal(
        pd.read_csv(tmp_path / "products.csv"),
        pd.read_csv(RAW_DIR / "products.csv"),
    )
    pd.testing.assert_frame_equal(
        pd.read_csv(tmp_path / "orders.csv"),
        pd.read_csv(RAW_DIR / "orders.csv"),
    )


def test_export_static_bundle_in_tmp(tmp_path: Path) -> None:
    """Static site exporter produces valid dashboard_data.json matching cleaned KPIs."""
    out = export_static_bundle(cleaned_dir=CLEANED_DIR, assets_dir=tmp_path)
    assert out.exists()
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert set(payload.keys()) == {"filters", "products", "reasons_meta", "oi", "ret", "dq"}
    assert payload["dq"]["all_passed"] is True
    assert len(payload["products"]) == 50
