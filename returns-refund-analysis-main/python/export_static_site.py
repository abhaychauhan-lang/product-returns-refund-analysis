"""
export_static_site.py
---------------------
Builds the compact static JSON bundle (assets/dashboard_data.json) consumed by
the root index.html so the full interactive dashboard works 100% client-side
on GitHub Pages without a backend server.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

PYTHON_DIR = Path(__file__).resolve().parent
if str(PYTHON_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_DIR))

from config import (  # noqa: E402
    ASSETS_DIR,
    CLEANED_DIR,
    MissingDatasetError,
    get_logger,
    read_required_csv,
)
from data_quality_checks import run_quality_checks  # noqa: E402

logger = get_logger(__name__)


def _encode_order_items(
    fact_oi: pd.DataFrame,
    order_to_idx: dict[str, int],
    prod_id_to_idx: dict[str, int],
    chan_to_idx: dict[str, int],
    month_to_idx: dict[str, int],
) -> list[list]:
    """Encode order-item rows as compact positional tuples for client-side slicing."""
    return [
        [o, p, c, m, q, round(t, 2)]
        for o, p, c, m, q, t in zip(
            fact_oi["order_id"].map(order_to_idx).astype(int).tolist(),
            fact_oi["product_id"].map(prod_id_to_idx).astype(int).tolist(),
            fact_oi["channel"].map(chan_to_idx).astype(int).tolist(),
            fact_oi["year_month"].map(month_to_idx).astype(int).tolist(),
            fact_oi["quantity"].astype(int).tolist(),
            fact_oi["line_total"].astype(float).tolist(),
        )
    ]


def _encode_returns(
    fact_ret: pd.DataFrame,
    prod_id_to_idx: dict[str, int],
    reason_id_to_name: dict[str, str],
    reason_name_to_idx: dict[str, int],
    chan_to_idx: dict[str, int],
    month_to_idx: dict[str, int],
) -> list[list]:
    """Encode return rows as compact positional tuples for client-side slicing."""
    reason_names = fact_ret["reason_id"].map(reason_id_to_name)
    return [
        [p, r, c, m, q, round(amt, 2), orp]
        for p, r, c, m, q, amt, orp in zip(
            fact_ret["product_id"].map(prod_id_to_idx).astype(int).tolist(),
            reason_names.map(reason_name_to_idx).astype(int).tolist(),
            fact_ret["channel"].map(chan_to_idx).astype(int).tolist(),
            fact_ret["year_month"].map(month_to_idx).astype(int).tolist(),
            fact_ret["effective_return_qty"].astype(int).tolist(),
            fact_ret["clean_refund_amount"].astype(float).tolist(),
            fact_ret["is_orphan"].astype(int).tolist(),
        )
    ]


def export_static_bundle(
    cleaned_dir: Path = CLEANED_DIR,
    assets_dir: Path = ASSETS_DIR,
) -> Path:
    """Build and write assets/dashboard_data.json from cleaned Star Schema CSVs."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    summary_path = cleaned_dir / "data_quality_summary.json"
    if not summary_path.exists():
        raise MissingDatasetError(f"Missing data quality summary: {summary_path}")

    dim_product = read_required_csv(cleaned_dir / "dim_product.csv")
    dim_date = read_required_csv(cleaned_dir / "dim_date.csv")
    dim_reason = read_required_csv(cleaned_dir / "dim_reason.csv")
    fact_oi = read_required_csv(cleaned_dir / "fact_order_items.csv")
    fact_ret = read_required_csv(cleaned_dir / "fact_returns.csv")
    orphans = read_required_csv(cleaned_dir / "orphan_returns.csv")

    with open(summary_path, encoding="utf-8") as f:
        dq_summary = json.load(f)
    dq_checks = run_quality_checks(cleaned_dir=cleaned_dir, report_path=None)

    date_ym_map = dict(zip(dim_date["date_key"], dim_date["year_month"]))
    fact_oi = fact_oi.assign(year_month=fact_oi["order_date_key"].map(date_ym_map))
    oi_chan_map = dict(zip(fact_oi["order_item_id"], fact_oi["channel"]))
    fact_ret = fact_ret.assign(
        year_month=fact_ret["return_date_key"].map(date_ym_map),
        channel=fact_ret["order_item_id"].map(oi_chan_map).fillna("Unknown"),
    )

    categories = sorted(dim_product["category"].unique().tolist())
    reasons = sorted(dim_reason["return_reason"].unique().tolist())
    channels = sorted(fact_oi["channel"].unique().tolist())
    months = sorted(set(fact_oi["year_month"].dropna()).union(set(fact_ret["year_month"].dropna())))

    prod_id_to_idx = {pid: i for i, pid in enumerate(dim_product["product_id"])}
    reason_id_to_name = dict(zip(dim_reason["reason_id"], dim_reason["return_reason"]))
    reason_name_to_idx = {r: i for i, r in enumerate(reasons)}
    chan_to_idx = {c: i for i, c in enumerate(channels)}
    chan_to_idx["Unknown"] = -1
    month_to_idx = {m: i for i, m in enumerate(months)}
    order_to_idx = {oid: i for i, oid in enumerate(fact_oi["order_id"].unique().tolist())}

    oi_compact = _encode_order_items(fact_oi, order_to_idx, prod_id_to_idx, chan_to_idx, month_to_idx)
    ret_compact = _encode_returns(
        fact_ret, prod_id_to_idx, reason_id_to_name, reason_name_to_idx, chan_to_idx, month_to_idx
    )

    products_meta = dim_product[["product_id", "product_name", "category", "sub_category", "brand"]].to_dict(
        orient="records"
    )
    reasons_meta = (
        dim_reason.set_index("return_reason")[["reason_category", "is_controllable"]]
        .loc[reasons]
        .reset_index()
        .to_dict(orient="records")
    )

    payload = {
        "filters": {
            "categories": categories,
            "reasons": reasons,
            "channels": channels,
            "months": months,
        },
        "products": products_meta,
        "reasons_meta": reasons_meta,
        "oi": oi_compact,
        "ret": ret_compact,
        "dq": {
            "summary": dq_summary,
            "checks": dq_checks["checks"],
            "all_passed": dq_checks["all_passed"],
            "orphans": orphans.fillna("").to_dict(orient="records"),
        },
    }

    out_path = assets_dir / "dashboard_data.json"
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    logger.info("Exported static dashboard bundle: %s (%.1f KB)", out_path, out_path.stat().st_size / 1024)
    return out_path


if __name__ == "__main__":
    export_static_bundle()
