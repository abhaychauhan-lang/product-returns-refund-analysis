"""
webapp/services/dashboard_service.py
------------------------------------
Business logic for slicing Star Schema data and computing dashboard KPIs,
product/category/reason/channel/monthly aggregations, and DQ audit payloads.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import pandas as pd

from webapp.config import CLEANED_DIR, DOCS_DIR, get_logger
from webapp.services.warehouse import clear_warehouse_cache, load_warehouse

from analytics import (  # noqa: E402
    compute_category_performance,
    compute_channel_performance,
    compute_monthly_trends,
    compute_product_performance,
    compute_reason_breakdown,
    safe_pct_scalar,
)
from clean_and_merge import clean_and_merge_pipeline  # noqa: E402
from data_quality_checks import run_quality_checks  # noqa: E402

logger = get_logger(__name__)


def get_filter_options(cleaned_dir: Path = CLEANED_DIR) -> dict[str, list[str]]:
    """Return available slicer values for categories, reasons, channels, and months."""
    wh = load_warehouse(cleaned_dir)
    oi = wh["oi_full"]
    ret = wh["ret_full"]
    months = sorted(set(oi["year_month"].dropna()).union(set(ret["year_month"].dropna())))
    return {
        "categories": sorted(wh["dim_product"]["category"].unique().tolist()),
        "reasons": sorted(wh["dim_reason"]["return_reason"].unique().tolist()),
        "channels": sorted(oi["channel"].unique().tolist()),
        "months": months,
    }


def _filter_slices(
    wh: dict[str, Any],
    category: str,
    reason: str,
    channel: str,
    start_month: Optional[str],
    end_month: Optional[str],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Filter order items, matched returns, and orphan returns according to active slicers."""
    oi = wh["oi_full"]
    ret_all = wh["ret_full"]

    oi_mask = pd.Series(True, index=oi.index)
    ret_mask = pd.Series(True, index=ret_all.index)

    if category != "All":
        oi_mask &= oi["category"] == category
        ret_mask &= ret_all["category"] == category
    if channel != "All":
        oi_mask &= oi["channel"] == channel
        ret_mask &= (ret_all["channel"] == channel) | (ret_all["is_orphan"] == 1)
    if start_month:
        oi_mask &= oi["year_month"] >= start_month
        ret_mask &= ret_all["year_month"] >= start_month
    if end_month:
        oi_mask &= oi["year_month"] <= end_month
        ret_mask &= ret_all["year_month"] <= end_month

    oi_filtered = oi.loc[oi_mask]
    ret_filtered = ret_all.loc[ret_mask]

    matched_ret = ret_filtered[ret_filtered["is_orphan"] == 0]
    orphan_ret = ret_filtered[ret_filtered["is_orphan"] == 1]

    if reason != "All":
        matched_ret = matched_ret[matched_ret["return_reason"] == reason]
        orphan_ret = orphan_ret[orphan_ret["return_reason"] == reason]

    return oi_filtered, matched_ret, orphan_ret


def get_dashboard_payload(
    category: str = "All",
    reason: str = "All",
    channel: str = "All",
    start_month: Optional[str] = None,
    end_month: Optional[str] = None,
    cleaned_dir: Path = CLEANED_DIR,
) -> dict[str, Any]:
    """Compute filtered KPIs and all chart/table datasets for the dashboard."""
    wh = load_warehouse(cleaned_dir)
    oi, matched_ret, orphan_ret = _filter_slices(wh, category, reason, channel, start_month, end_month)

    total_orders = int(oi["order_id"].nunique())
    units_sold = int(oi["quantity"].sum())
    gross_revenue = round(float(oi["line_total"].sum()), 2)
    units_returned = int(matched_ret["effective_return_qty"].sum())
    return_events = int(len(matched_ret))
    total_refund = round(float(matched_ret["clean_refund_amount"].sum()), 2)
    return_rate_pct = safe_pct_scalar(units_returned, units_sold)
    avg_refund = round(total_refund / return_events, 2) if return_events > 0 else 0.0
    refund_pct_rev = safe_pct_scalar(total_refund, gross_revenue)

    reason_agg, _ = compute_reason_breakdown(matched_ret, wh["dim_product"], wh["dim_reason"])
    reason_agg = reason_agg.rename(columns={"total_refund_amount": "total_refund"})
    top_reason = str(reason_agg.iloc[0]["return_reason"]) if not reason_agg.empty else "N/A"

    # Active sold products in current slice
    sold_prods_meta = wh["dim_product"][["product_id", "product_name", "category", "sub_category", "brand"]]
    prod_df = compute_product_performance(
        sold_prods_meta,
        oi,
        matched_ret,
        include_zero_sales=False,
    ).rename(columns={"total_refund_amount": "total_refund"})
    prod_cols = [
        "product_id",
        "product_name",
        "category",
        "sub_category",
        "brand",
        "units_sold",
        "gross_revenue",
        "units_returned",
        "total_refund",
        "return_events",
        "return_rate_pct",
    ]
    prod_df = prod_df[prod_cols] if not prod_df.empty else pd.DataFrame(columns=prod_cols)

    cat_df = compute_category_performance(
        prod_df.rename(columns={"total_refund": "total_refund_amount"})
    ).rename(
        columns={
            "total_refund_amount": "total_refund",
            "refund_pct_of_revenue": "refund_pct_rev",
        }
    )

    monthly_df = compute_monthly_trends(
        oi,
        matched_ret,
        wh["dim_date"],
        order_year_month_col="year_month",
        return_year_month_col="year_month",
    ).rename(
        columns={
            "total_refund_amount": "total_refund",
            "refund_mom_change_pct": "refund_mom_pct",
        }
    )
    monthly_cols = [
        "year_month",
        "units_sold",
        "gross_revenue",
        "units_returned",
        "total_refund",
        "return_events",
        "return_rate_pct",
        "refund_mom_pct",
    ]
    monthly_df = monthly_df[monthly_cols] if not monthly_df.empty else pd.DataFrame(columns=monthly_cols)
    monthly_records = monthly_df.astype(object).where(pd.notna(monthly_df), None).to_dict(orient="records")

    ch_df = compute_channel_performance(oi, matched_ret)

    top10_products = prod_df.sort_values(["return_rate_pct", "total_refund"], ascending=[False, False]).head(10)
    top5_refund_products = prod_df.sort_values("total_refund", ascending=False).head(5)

    return {
        "kpis": {
            "total_orders": total_orders,
            "units_sold": units_sold,
            "units_returned": units_returned,
            "return_events": return_events,
            "return_rate_pct": return_rate_pct,
            "gross_revenue": gross_revenue,
            "total_refund": total_refund,
            "avg_refund": avg_refund,
            "refund_pct_rev": refund_pct_rev,
            "top_reason": top_reason,
            "orphan_count": int(len(orphan_ret)),
            "orphan_refund_exposure": round(float(orphan_ret["clean_refund_amount"].sum()), 2),
        },
        "categories": cat_df.to_dict(orient="records"),
        "top_products_rate": top10_products.to_dict(orient="records"),
        "top_products_refund": top5_refund_products.to_dict(orient="records"),
        "all_products": prod_df.sort_values("return_rate_pct", ascending=False).to_dict(orient="records"),
        "reasons": reason_agg.to_dict(orient="records"),
        "monthly": monthly_records,
        "channels": ch_df.to_dict(orient="records"),
    }


def get_dq_audit_payload(cleaned_dir: Path = CLEANED_DIR) -> dict[str, Any]:
    """Return data-quality summary metrics, invariant checks, and quarantined orphans."""
    wh = load_warehouse(cleaned_dir)
    dq_res = run_quality_checks(cleaned_dir=cleaned_dir, report_path=None)
    orphans = wh["orphans"].fillna("").to_dict(orient="records")
    return {
        "summary": wh["dq_summary"],
        "checks": dq_res["checks"],
        "all_passed": dq_res["all_passed"],
        "orphans": orphans,
    }


def refresh_etl_pipeline() -> dict[str, Any]:
    """Re-run cleaning & DQ report generation and invalidate warehouse cache."""
    logger.info("Re-running ETL pipeline via API request")
    res = clean_and_merge_pipeline()
    dq_res = run_quality_checks(report_path=DOCS_DIR / "03_data_quality_report.md")
    clear_warehouse_cache()
    return {
        "status": "refreshed",
        "all_checks_passed": dq_res["all_passed"],
        "metrics": res["metrics"],
    }
