"""
test_returns.py
---------------
Automated pytest suite verifying edge-case handling in clean_and_merge.py
and end-to-end invariants on the cleaned dataset.

Key test cases covered:
1. Orphan return (no matching order or order-product mismatch) -> detected & reported
2. Partial return (return_qty < ordered_qty) -> preserved accurately
3. Repeated returns -> aggregated without double counting
4. Over-return (return_qty > ordered_qty, single or cumulative) -> flagged & capped
5. Null / negative refund amount -> flagged & cleaned
6. Mixed/bad dates & messy return reasons -> parsed & standardized
7. Full dataset accounting: matched + orphan == total deduplicated returns
"""

from __future__ import annotations

import inspect
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

PYTHON_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = PYTHON_DIR.parent
if str(PYTHON_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_DIR))

from clean_and_merge import (  # noqa: E402
    clean_and_merge_pipeline,
    compute_effective_returns,
    parse_mixed_dates,
    standardize_reason,
)


def _write_mini_dataset(tmp_path: Path, returns_rows: list[dict]) -> tuple[Path, Path, Path]:
    raw = tmp_path / "raw"
    cleaned = tmp_path / "cleaned"
    pbi = tmp_path / "pbi"
    raw.mkdir(parents=True, exist_ok=True)

    pd.DataFrame(
        [
            {
                "product_id": "PROD-001",
                "product_name": "Test Sneaker",
                "category": "Apparel & Footwear",
                "sub_category": "Footwear",
                "brand": "StridePro",
                "unit_price": 100.00,
                "unit_cost": 45.00,
                "supplier_id": "SUP-01",
                "launch_date": "2023-01-10",
            },
            {
                "product_id": "PROD-002",
                "product_name": "Test Earbuds",
                "category": "Electronics",
                "sub_category": "Audio",
                "brand": "SoundCoreX",
                "unit_price": 50.00,
                "unit_cost": 25.00,
                "supplier_id": "SUP-02",
                "launch_date": "2023-03-15",
            },
        ]
    ).to_csv(raw / "products.csv", index=False)

    pd.DataFrame(
        [
            {
                "order_id": "ORD-000001",
                "customer_id": "CUST-0001",
                "order_date": "2024-05-01",
                "channel": "Web",
                "region": "North",
                "payment_method": "Credit Card",
                "order_status": "Delivered",
            },
            {
                "order_id": "ORD-000002",
                "customer_id": "CUST-0002",
                "order_date": "2024-05-03",
                "channel": "Mobile App",
                "region": "West",
                "payment_method": "PayPal",
                "order_status": "Delivered",
            },
        ]
    ).to_csv(raw / "orders.csv", index=False)

    pd.DataFrame(
        [
            {
                "order_item_id": "OI-000001",
                "order_id": "ORD-000001",
                "product_id": "PROD-001",
                "quantity": 4,
                "unit_price": 100.00,
                "discount_pct": 0.10,
                "line_total": 360.00,
            },
            {
                "order_item_id": "OI-000002",
                "order_id": "ORD-000002",
                "product_id": "PROD-002",
                "quantity": 2,
                "unit_price": 50.00,
                "discount_pct": 0.00,
                "line_total": 100.00,
            },
        ]
    ).to_csv(raw / "order_items.csv", index=False)

    pd.DataFrame(returns_rows).to_csv(raw / "returns.csv", index=False)
    return raw, cleaned, pbi


def test_orphan_return_detected_and_reported(tmp_path: Path) -> None:
    """Case 1: Returns without a matching order or order-product are flagged as orphans."""
    raw, cleaned, pbi = _write_mini_dataset(
        tmp_path,
        [
            # Missing order completely
            {
                "return_id": "RET-001",
                "order_id": "ORD-999999",
                "product_id": "PROD-001",
                "return_date": "2024-05-10",
                "return_qty": 1,
                "return_reason": "Defective",
                "refund_amount": 100.0,
                "refund_status": "Pending",
            },
            # Order exists (ORD-000002), but PROD-001 was not in that order
            {
                "return_id": "RET-002",
                "order_id": "ORD-000002",
                "product_id": "PROD-001",
                "return_date": "2024-05-11",
                "return_qty": 1,
                "return_reason": "Wrong Item",
                "refund_amount": 100.0,
                "refund_status": "Pending",
            },
        ],
    )
    res = clean_and_merge_pipeline(raw, cleaned, pbi)
    orphans = res["exports"]["orphan_returns.csv"]

    assert res["metrics"]["orphan_returns_rows"] == 2
    assert res["metrics"]["matched_returns_rows"] == 0
    assert set(orphans["orphan_type"]) == {"MISSING_ORDER", "ORDER_PRODUCT_MISMATCH"}
    assert (res["exports"]["fact_returns.csv"]["effective_return_qty"] == 0).all()


def test_partial_return_handled_correctly(tmp_path: Path) -> None:
    """Case 2: Partial return (return_qty < ordered_qty) preserves qty & flags partial."""
    raw, cleaned, pbi = _write_mini_dataset(
        tmp_path,
        [
            {
                "return_id": "RET-010",
                "order_id": "ORD-000001",
                "product_id": "PROD-001",
                "return_date": "2024-05-12",
                "return_qty": 1,  # ordered 4
                "return_reason": "Size/Fit",
                "refund_amount": 90.0,
                "refund_status": "Processed",
            }
        ],
    )
    res = clean_and_merge_pipeline(raw, cleaned, pbi)
    fact_ret = res["exports"]["fact_returns.csv"]

    assert len(fact_ret) == 1
    assert fact_ret.loc[0, "effective_return_qty"] == 1
    assert fact_ret.loc[0, "is_partial_return"] == 1
    assert fact_ret.loc[0, "is_over_return"] == 0
    # 1 returned out of 4 sold = 25.0%
    prod_row = res["analytics"]["vw_product_return_rate"].query("product_id == 'PROD-001'").iloc[0]
    assert prod_row["return_rate_pct"] == 25.0


def test_repeated_returns_no_double_counting(tmp_path: Path) -> None:
    """Case 3: Repeated returns for the same (order_id, product_id) sum cleanly without double counting."""
    raw, cleaned, pbi = _write_mini_dataset(
        tmp_path,
        [
            {
                "return_id": "RET-020",
                "order_id": "ORD-000001",
                "product_id": "PROD-001",
                "return_date": "2024-05-08",
                "return_qty": 1,
                "return_reason": "Size/Fit",
                "refund_amount": 90.0,
                "refund_status": "Processed",
            },
            {
                "return_id": "RET-021",
                "order_id": "ORD-000001",
                "product_id": "PROD-001",
                "return_date": "2024-05-14",
                "return_qty": 2,
                "return_reason": "Changed Mind",
                "refund_amount": 180.0,
                "refund_status": "Processed",
            },
        ],
    )
    res = clean_and_merge_pipeline(raw, cleaned, pbi)
    fact_ret = res["exports"]["fact_returns.csv"]

    assert (fact_ret["is_repeated_return"] == 1).all()
    assert fact_ret["effective_return_qty"].sum() == 3  # 1 + 2 out of 4 ordered
    assert (fact_ret["is_over_return"] == 0).all()
    prod_row = res["analytics"]["vw_product_return_rate"].query("product_id == 'PROD-001'").iloc[0]
    assert prod_row["units_sold"] == 4
    assert prod_row["units_returned"] == 3
    assert prod_row["return_rate_pct"] == 75.0


def test_over_return_flagged_and_capped(tmp_path: Path) -> None:
    """Case 4: Return qty > ordered_qty (both single and cumulative) is flagged and capped at ordered qty."""
    raw, cleaned, pbi = _write_mini_dataset(
        tmp_path,
        [
            # Repeated return exceeding ordered qty=2 on ORD-000002 / PROD-002
            {
                "return_id": "RET-030",
                "order_id": "ORD-000002",
                "product_id": "PROD-002",
                "return_date": "2024-05-07",
                "return_qty": 2,
                "return_reason": "Defective",
                "refund_amount": 100.0,
                "refund_status": "Processed",
            },
            {
                "return_id": "RET-031",
                "order_id": "ORD-000002",
                "product_id": "PROD-002",
                "return_date": "2024-05-12",
                "return_qty": 1,  # pushes cumulative to 3 > 2 ordered
                "return_reason": "Defective",
                "refund_amount": 50.0,
                "refund_status": "Pending",
            },
            # Single-row over-return on ORD-000001 / PROD-001 (ordered 4, claimed 6)
            {
                "return_id": "RET-032",
                "order_id": "ORD-000001",
                "product_id": "PROD-001",
                "return_date": "2024-05-10",
                "return_qty": 6,
                "return_reason": "Not as Described",
                "refund_amount": 540.0,
                "refund_status": "Pending",
            },
        ],
    )
    res = clean_and_merge_pipeline(raw, cleaned, pbi)
    fact_ret = res["exports"]["fact_returns.csv"].set_index("return_id")

    assert fact_ret.loc["RET-030", "effective_return_qty"] == 2
    assert fact_ret.loc["RET-030", "is_over_return"] == 0
    assert fact_ret.loc["RET-031", "effective_return_qty"] == 0
    assert fact_ret.loc["RET-031", "is_over_return"] == 1
    assert fact_ret.loc["RET-032", "effective_return_qty"] == 4
    assert fact_ret.loc["RET-032", "is_over_return"] == 1
    assert "OVER_RETURN_CAPPED" in fact_ret.loc["RET-032", "dq_flag"]


def test_null_and_negative_refund_flagged_and_cleaned(tmp_path: Path) -> None:
    """Case 5: Null and negative refund amounts are flagged and remediated."""
    raw, cleaned, pbi = _write_mini_dataset(
        tmp_path,
        [
            {
                "return_id": "RET-040",
                "order_id": "ORD-000001",
                "product_id": "PROD-001",
                "return_date": "2024-05-10",
                "return_qty": 1,
                "return_reason": "Defective",
                "refund_amount": -90.0,
                "refund_status": "Processed",
            },
            {
                "return_id": "RET-041",
                "order_id": "ORD-000002",
                "product_id": "PROD-002",
                "return_date": "2024-05-12",
                "return_qty": 1,
                "return_reason": None,
                "refund_amount": np.nan,
                "refund_status": "Pending",
            },
        ],
    )
    res = clean_and_merge_pipeline(raw, cleaned, pbi)
    fact_ret = res["exports"]["fact_returns.csv"].set_index("return_id")

    assert fact_ret.loc["RET-040", "clean_refund_amount"] == 90.0
    assert "NEG_REFUND_ABS" in fact_ret.loc["RET-040", "dq_flag"]
    assert fact_ret.loc["RET-041", "clean_refund_amount"] == 50.0  # 1 * 50.00
    assert "NULL_REFUND_IMPUTED" in fact_ret.loc["RET-041", "dq_flag"]
    assert "NULL_REASON" in fact_ret.loc["RET-041", "dq_flag"]


def test_date_and_reason_standardization() -> None:
    """Mixed date formats and messy reason strings are normalized accurately."""
    dates = pd.Series(["2024-05-01", "2024/05/02", "03-05-2024", "May 04, 2024", "2024-02-30"])
    parsed, is_non_iso, is_unparseable = parse_mixed_dates(dates)
    assert parsed.iloc[0].strftime("%Y-%m-%d") == "2024-05-01"
    assert parsed.iloc[1].strftime("%Y-%m-%d") == "2024-05-02"
    assert parsed.iloc[2].strftime("%Y-%m-%d") == "2024-05-03"
    assert parsed.iloc[3].strftime("%Y-%m-%d") == "2024-05-04"
    assert pd.isna(parsed.iloc[4])
    assert int(is_non_iso.sum()) == 4
    assert int(is_unparseable.sum()) == 1

    reasons = pd.Series(["  defective ", "SIZE / FIT", "changed_mind", None])
    cleaned_r, is_null, was_messy = standardize_reason(reasons)
    assert list(cleaned_r) == ["Defective", "Size/Fit", "Changed Mind", "Unknown"]
    assert list(is_null) == [False, False, False, True]
    assert list(was_messy) == [True, True, True, False]


def test_full_cleaned_dataset_accounting_and_bounds() -> None:
    """Verify full project dataset invariants after running clean_and_merge.py."""
    cleaned_dir = PROJECT_ROOT / "data" / "cleaned"
    fact_ret = pd.read_csv(cleaned_dir / "fact_returns.csv")
    fact_oi = pd.read_csv(cleaned_dir / "fact_order_items.csv")
    orphans = pd.read_csv(cleaned_dir / "orphan_returns.csv")
    with open(cleaned_dir / "data_quality_summary.json", "r", encoding="utf-8") as f:
        summary = json.load(f)

    matched = fact_ret[fact_ret["is_orphan"] == 0]
    orphan_rows = fact_ret[fact_ret["is_orphan"] == 1]

    # Exact accounting: matched + orphan == total deduplicated
    assert len(matched) + len(orphan_rows) == len(fact_ret)
    assert len(orphan_rows) == len(orphans) == summary["orphan_returns_rows"]
    assert fact_ret["return_id"].is_unique

    # Effective return qty never exceeds ordered qty per (order_id, product_id)
    agg = (
        matched.groupby(["order_id", "product_id"], as_index=False)["effective_return_qty"]
        .sum()
        .merge(fact_oi[["order_id", "product_id", "quantity"]], on=["order_id", "product_id"], how="left")
    )
    assert (agg["effective_return_qty"] <= agg["quantity"]).all()
    assert (fact_ret["clean_refund_amount"] >= 0).all()
    assert fact_ret["clean_refund_amount"].notna().all()


if __name__ == "__main__":
    test_funcs = [
        test_orphan_return_detected_and_reported,
        test_partial_return_handled_correctly,
        test_repeated_returns_no_double_counting,
        test_over_return_flagged_and_capped,
        test_null_and_negative_refund_flagged_and_cleaned,
        test_date_and_reason_standardization,
        test_full_cleaned_dataset_accounting_and_bounds,
    ]
    passed = 0
    for fn in test_funcs:
        sig = inspect.signature(fn)
        if "tmp_path" in sig.parameters:
            with tempfile.TemporaryDirectory() as td:
                fn(Path(td))
        else:
            fn()
        print(f"PASS  python/tests/test_returns.py::{fn.__name__}")
        passed += 1
    print(f"\n{passed}/{len(test_funcs)} tests passed.")
