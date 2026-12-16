"""
analytics.py
------------
Reusable, vectorized Pandas & NumPy analytical aggregations for Product Returns
& Refund Analysis. Shared by the ETL pipeline (clean_and_merge.py), the FastAPI
backend (webapp/), and the exploratory notebook to guarantee single-source-of-truth
KPI parity across all layers.
"""

from __future__ import annotations

from typing import Iterable

import numpy as np
import pandas as pd


def safe_pct_array(numerator: pd.Series | np.ndarray, denominator: pd.Series | np.ndarray) -> np.ndarray:
    """Vectorized percentage calculation returning 0.0 wherever denominator <= 0."""
    num = np.asarray(numerator, dtype=float)
    den = np.asarray(denominator, dtype=float)
    ratio = np.divide(num * 100.0, den, out=np.zeros_like(num, dtype=float), where=den > 0)
    return np.round(ratio, 2)


def safe_pct_scalar(numerator: float, denominator: float) -> float:
    """Scalar percentage calculation returning 0.0 when denominator <= 0."""
    return round(float(numerator) / float(denominator) * 100.0, 2) if denominator > 0 else 0.0


def _finalize_numeric_columns(
    df: pd.DataFrame,
    int_cols: Iterable[str] = (),
    float_cols: Iterable[str] = (),
) -> pd.DataFrame:
    """Fill nulls and enforce consistent integer and 2-decimal float formatting."""
    for col in int_cols:
        if col in df.columns:
            df[col] = df[col].fillna(0).astype(int)
    for col in float_cols:
        if col in df.columns:
            df[col] = df[col].fillna(0.0).astype(float).round(2)
    return df


def compute_product_performance(
    dim_product: pd.DataFrame,
    fact_order_items: pd.DataFrame,
    matched_returns: pd.DataFrame,
    include_zero_sales: bool = True,
) -> pd.DataFrame:
    """
    Compute product-level sales, effective return units, return rate %, and
    refund exposure.
    """
    sold_by_prod = (
        fact_order_items.groupby("product_id", as_index=False)
        .agg(
            units_sold=("quantity", "sum"),
            gross_revenue=("line_total", "sum"),
            order_lines=("order_item_id", "count"),
        )
    )
    ret_by_prod = (
        matched_returns.groupby("product_id", as_index=False)
        .agg(
            return_events=("return_id", "count"),
            units_returned=("effective_return_qty", "sum"),
            total_refund_amount=("clean_refund_amount", "sum"),
        )
    )

    how_sold = "left" if include_zero_sales else "inner"
    prod_perf = (
        dim_product.merge(sold_by_prod, on="product_id", how=how_sold)
        .merge(ret_by_prod, on="product_id", how="left")
    )
    _finalize_numeric_columns(
        prod_perf,
        int_cols=("units_sold", "order_lines", "return_events", "units_returned"),
        float_cols=("gross_revenue", "total_refund_amount"),
    )
    prod_perf["return_rate_pct"] = safe_pct_array(prod_perf["units_returned"], prod_perf["units_sold"])
    return prod_perf.sort_values(
        ["return_rate_pct", "total_refund_amount"],
        ascending=[False, False],
    ).reset_index(drop=True)


def compute_category_performance(prod_perf: pd.DataFrame) -> pd.DataFrame:
    """Roll up product-level metrics into category-level return & refund KPIs."""
    if prod_perf.empty:
        return pd.DataFrame(
            columns=[
                "category",
                "product_count",
                "units_sold",
                "units_returned",
                "gross_revenue",
                "total_refund_amount",
                "return_events",
                "return_rate_pct",
                "refund_pct_of_revenue",
            ]
        )

    cat_perf = (
        prod_perf.groupby("category", as_index=False)
        .agg(
            product_count=("product_id", "count"),
            units_sold=("units_sold", "sum"),
            units_returned=("units_returned", "sum"),
            gross_revenue=("gross_revenue", "sum"),
            total_refund_amount=("total_refund_amount", "sum"),
            return_events=("return_events", "sum"),
        )
    )
    _finalize_numeric_columns(
        cat_perf,
        int_cols=("product_count", "units_sold", "units_returned", "return_events"),
        float_cols=("gross_revenue", "total_refund_amount"),
    )
    cat_perf["return_rate_pct"] = safe_pct_array(cat_perf["units_returned"], cat_perf["units_sold"])
    cat_perf["refund_pct_of_revenue"] = safe_pct_array(
        cat_perf["total_refund_amount"],
        cat_perf["gross_revenue"],
    )
    return cat_perf.sort_values("return_rate_pct", ascending=False).reset_index(drop=True)


def compute_reason_breakdown(
    matched_returns: pd.DataFrame,
    dim_product: pd.DataFrame,
    dim_reason: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute overall return-reason share and category-by-reason dense rankings."""
    ret_with_meta = matched_returns
    if "category" not in ret_with_meta.columns:
        ret_with_meta = ret_with_meta.merge(
            dim_product[["product_id", "category"]],
            on="product_id",
            how="left",
        )
    needed_reason_cols = [c for c in ("return_reason", "reason_category", "is_controllable") if c not in ret_with_meta.columns]
    if needed_reason_cols:
        ret_with_meta = ret_with_meta.merge(
            dim_reason[["reason_id", *needed_reason_cols]],
            on="reason_id",
            how="left",
        )

    if ret_with_meta.empty:
        empty_overall = pd.DataFrame(
            columns=[
                "return_reason",
                "reason_category",
                "is_controllable",
                "return_events",
                "units_returned",
                "total_refund_amount",
                "share_pct",
            ]
        )
        empty_by_cat = pd.DataFrame(
            columns=[
                "category",
                "return_reason",
                "return_events",
                "units_returned",
                "total_refund_amount",
                "reason_rank",
            ]
        )
        return empty_overall, empty_by_cat

    reason_overall = (
        ret_with_meta.groupby(["return_reason", "reason_category", "is_controllable"], as_index=False)
        .agg(
            return_events=("return_id", "count"),
            units_returned=("effective_return_qty", "sum"),
            total_refund_amount=("clean_refund_amount", "sum"),
        )
    )
    _finalize_numeric_columns(
        reason_overall,
        int_cols=("return_events", "units_returned", "is_controllable"),
        float_cols=("total_refund_amount",),
    )
    total_events = int(reason_overall["return_events"].sum())
    reason_overall["share_pct"] = (
        (reason_overall["return_events"] / total_events * 100.0).round(2)
        if total_events > 0
        else 0.0
    )
    reason_overall = reason_overall.sort_values("return_events", ascending=False).reset_index(drop=True)

    reason_by_cat = (
        ret_with_meta.groupby(["category", "return_reason"], as_index=False)
        .agg(
            return_events=("return_id", "count"),
            units_returned=("effective_return_qty", "sum"),
            total_refund_amount=("clean_refund_amount", "sum"),
        )
    )
    _finalize_numeric_columns(
        reason_by_cat,
        int_cols=("return_events", "units_returned"),
        float_cols=("total_refund_amount",),
    )
    reason_by_cat["reason_rank"] = (
        reason_by_cat.groupby("category")["return_events"].rank(method="dense", ascending=False).astype(int)
    )
    reason_by_cat = reason_by_cat.sort_values(
        ["category", "reason_rank", "return_events"],
        ascending=[True, True, False],
    ).reset_index(drop=True)

    return reason_overall, reason_by_cat


def compute_monthly_trends(
    fact_order_items: pd.DataFrame,
    matched_returns: pd.DataFrame,
    dim_date: pd.DataFrame,
    order_year_month_col: str | None = None,
    return_year_month_col: str | None = None,
) -> pd.DataFrame:
    """
    Compute monthly sales, returns, return rate %, and MoM refund % change.
    If year_month columns are already attached to fact tables, avoids extra merges.
    """
    if order_year_month_col and order_year_month_col in fact_order_items.columns:
        oi_with_ym = fact_order_items
        ym_col_oi = order_year_month_col
    else:
        oi_with_ym = fact_order_items.merge(
            dim_date[["date_key", "year_month"]],
            left_on="order_date_key",
            right_on="date_key",
            how="left",
        )
        ym_col_oi = "year_month"

    if return_year_month_col and return_year_month_col in matched_returns.columns:
        ret_with_ym = matched_returns
        ym_col_ret = return_year_month_col
    else:
        ret_with_ym = matched_returns.merge(
            dim_date[["date_key", "year_month"]],
            left_on="return_date_key",
            right_on="date_key",
            how="left",
        )
        ym_col_ret = "year_month"

    sold_monthly = (
        oi_with_ym.groupby(ym_col_oi, as_index=False)
        .agg(
            units_sold=("quantity", "sum"),
            gross_revenue=("line_total", "sum"),
            total_orders=("order_id", "nunique"),
        )
        .rename(columns={ym_col_oi: "year_month"})
    )
    ret_monthly = (
        ret_with_ym.groupby(ym_col_ret, as_index=False)
        .agg(
            return_events=("return_id", "count"),
            units_returned=("effective_return_qty", "sum"),
            total_refund_amount=("clean_refund_amount", "sum"),
        )
        .rename(columns={ym_col_ret: "year_month"})
    )

    monthly = (
        sold_monthly.merge(ret_monthly, on="year_month", how="outer")
        .sort_values("year_month")
        .reset_index(drop=True)
    )
    _finalize_numeric_columns(
        monthly,
        int_cols=("units_sold", "total_orders", "return_events", "units_returned"),
        float_cols=("gross_revenue", "total_refund_amount"),
    )
    monthly["return_rate_pct"] = safe_pct_array(monthly["units_returned"], monthly["units_sold"])

    prev_refund = monthly["total_refund_amount"].shift(1)
    monthly["prev_month_refund"] = prev_refund
    valid_prev = prev_refund.notna() & (prev_refund > 0)
    mom_pct = np.full(len(monthly), np.nan, dtype=float)
    np.divide(
        (monthly["total_refund_amount"].to_numpy(dtype=float) - prev_refund.to_numpy(dtype=float)) * 100.0,
        prev_refund.to_numpy(dtype=float),
        out=mom_pct,
        where=valid_prev.to_numpy(),
    )
    monthly["refund_mom_change_pct"] = np.round(mom_pct, 2)
    return monthly


def compute_channel_performance(
    fact_order_items: pd.DataFrame,
    matched_returns: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate sales and matched returns by sales channel."""
    ch_sold = (
        fact_order_items.groupby("channel", as_index=False)
        .agg(units_sold=("quantity", "sum"), gross_revenue=("line_total", "sum"))
    )
    ch_ret = (
        matched_returns.groupby("channel", as_index=False)
        .agg(
            units_returned=("effective_return_qty", "sum"),
            total_refund=("clean_refund_amount", "sum"),
        )
    )
    ch_df = ch_sold.merge(ch_ret, on="channel", how="left")
    _finalize_numeric_columns(
        ch_df,
        int_cols=("units_sold", "units_returned"),
        float_cols=("gross_revenue", "total_refund"),
    )
    ch_df["return_rate_pct"] = safe_pct_array(ch_df["units_returned"], ch_df["units_sold"])
    return ch_df.sort_values("return_rate_pct", ascending=False).reset_index(drop=True)


def compute_analytics_tables(
    dim_product: pd.DataFrame,
    dim_reason: pd.DataFrame,
    fact_order_items: pd.DataFrame,
    fact_returns: pd.DataFrame,
    dim_date: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """Compute product, category, reason, and monthly analytics matching SQL views."""
    matched_ret = fact_returns[fact_returns["is_orphan"] == 0]

    prod_perf = compute_product_performance(dim_product, fact_order_items, matched_ret, include_zero_sales=True)
    cat_perf = compute_category_performance(prod_perf)
    reason_overall_full, reason_by_cat = compute_reason_breakdown(matched_ret, dim_product, dim_reason)
    reason_overall = reason_overall_full[
        ["return_reason", "return_events", "units_returned", "total_refund_amount", "share_pct"]
    ]
    monthly = compute_monthly_trends(fact_order_items, matched_ret, dim_date)

    return {
        "vw_product_return_rate": prod_perf,
        "vw_category_returns": cat_perf,
        "vw_return_reasons_overall": reason_overall,
        "vw_return_reasons": reason_by_cat,
        "vw_monthly_returns": monthly,
    }
