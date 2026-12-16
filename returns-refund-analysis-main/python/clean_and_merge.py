"""
clean_and_merge.py
------------------
Modular, vectorized pandas ETL pipeline for Product Returns & Refund Analysis.

Responsibilities:
1. Load & validate raw CSVs from data/raw/.
2. Clean returns data: deduplicate exact duplicates, parse mixed/bad dates,
   standardize return_reason text, impute/flag nulls, negative amounts, and
   invalid quantities.
3. Left-join returns with order_items, orders, and products.
4. Separate & export orphan returns (no matching order or order-product line)
   while keeping full accounting: matched + orphan == total deduplicated returns.
5. Handle partial returns, repeated returns, and over-returns by capping
   cumulative returned quantity per (order_id, product_id) at ordered quantity.
6. Build Star Schema tables (DIM_PRODUCT, DIM_DATE, DIM_REASON,
   FACT_ORDER_ITEMS, FACT_RETURNS) and export to data/cleaned/ and
   powerbi/powerbi_data/.
7. Compute analytical aggregations via analytics.py.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PYTHON_DIR = Path(__file__).resolve().parent
if str(PYTHON_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_DIR))

from analytics import compute_analytics_tables, safe_pct_scalar  # noqa: E402
from config import (  # noqa: E402
    CLEANED_DIR,
    POWERBI_DATA_DIR,
    PROJECT_ROOT,
    RAW_DIR,
    RAW_SCHEMAS,
    REASON_CANONICAL_MAP,
    REASON_METADATA,
    DataValidationError,
    get_logger,
    read_required_csv,
)

logger = get_logger(__name__)

_FALLBACK_DATE_FORMATS: tuple[str, ...] = ("%Y/%m/%d", "%d-%m-%Y", "%b %d, %Y", "%m/%d/%Y")


def parse_mixed_dates(series: pd.Series) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Parse ISO and mixed date strings, returning (parsed_ts, is_non_iso, is_unparseable)."""
    raw_str = series.astype(str).str.strip()
    iso_parsed = pd.to_datetime(raw_str, format="%Y-%m-%d", errors="coerce")
    is_non_iso = iso_parsed.isna() & series.notna()

    fallback = iso_parsed.copy()
    for fmt in _FALLBACK_DATE_FORMATS:
        mask = fallback.isna() & series.notna()
        if mask.any():
            fallback.loc[mask] = pd.to_datetime(raw_str.loc[mask], format=fmt, errors="coerce")

    is_unparseable = fallback.isna()
    return fallback, is_non_iso, is_unparseable


def standardize_reason(series: pd.Series) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Standardize return_reason text and flag null or non-canonical values."""
    is_null = series.isna() | (series.astype(str).str.strip() == "")
    normalized = (
        series.fillna("")
        .astype(str)
        .str.replace("_", " ", regex=False)
        .str.strip()
        .str.replace(r"\s+", " ", regex=True)
        .str.lower()
    )
    cleaned = normalized.map(REASON_CANONICAL_MAP).fillna("Unknown")
    was_messy = (~is_null) & (series.astype(str) != cleaned)
    return cleaned, is_null, was_messy


def compute_effective_returns(merged_df: pd.DataFrame) -> pd.DataFrame:
    """
    Compute capped effective_return_qty per (order_id, product_id) without
    double counting repeated returns or exceeding ordered quantity.

    Orphan rows (no matching order_item_id) receive effective_return_qty = 0.
    """
    df = merged_df.copy()
    df["is_orphan"] = df["order_item_id"].isna().astype(int)
    df["is_invalid_qty"] = (df["return_qty"].isna() | (df["return_qty"] <= 0)).astype(int)
    df["clean_return_qty"] = np.where(df["is_invalid_qty"] == 1, 0, df["return_qty"].fillna(0)).astype(int)

    # Sort deterministically so cumulative allocation is reproducible
    df = df.sort_values(["order_id", "product_id", "parsed_return_date", "return_id"]).reset_index(drop=True)

    df["effective_return_qty"] = 0
    df["is_over_return"] = 0
    df["is_repeated_return"] = 0
    df["is_partial_return"] = 0

    matched_mask = df["is_orphan"] == 0
    if matched_mask.any():
        matched = df.loc[matched_mask].copy()
        grp_keys = ["order_id", "product_id"]
        grouped = matched.groupby(grp_keys, sort=False)

        line_return_count = grouped["return_id"].transform("count")
        cum_raw_qty = grouped["clean_return_qty"].cumsum()
        prev_cum_qty = cum_raw_qty - matched["clean_return_qty"]
        ordered_qty_int = matched["ordered_qty"].astype(int)

        remaining_allowable = np.maximum(0, ordered_qty_int - prev_cum_qty)
        matched["effective_return_qty"] = np.minimum(matched["clean_return_qty"], remaining_allowable).astype(int)
        matched["is_over_return"] = (cum_raw_qty > ordered_qty_int).astype(int)
        matched["is_repeated_return"] = (line_return_count > 1).astype(int)

        total_eff_per_line = matched.groupby(grp_keys, sort=False)["effective_return_qty"].transform("sum")
        matched["is_partial_return"] = (
            (total_eff_per_line > 0) & (total_eff_per_line < ordered_qty_int)
        ).astype(int)

        for col in ("effective_return_qty", "is_over_return", "is_repeated_return", "is_partial_return"):
            df.loc[matched_mask, col] = matched[col]

    return df


def build_dim_date(min_date: pd.Timestamp, max_date: pd.Timestamp) -> pd.DataFrame:
    """Generate a conformed daily date dimension between min_date and max_date inclusive."""
    dates = pd.date_range(min_date, max_date, freq="D")
    return pd.DataFrame(
        {
            "date_key": dates.strftime("%Y%m%d").astype(int),
            "full_date": dates.strftime("%Y-%m-%d"),
            "year": dates.year,
            "quarter": dates.quarter,
            "month_num": dates.month,
            "month_name": dates.strftime("%b"),
            "year_month": dates.strftime("%Y-%m"),
            "day_of_month": dates.day,
            "day_of_week": dates.strftime("%a"),
            "is_weekend": dates.day_of_week.isin([5, 6]).astype(int),
        }
    )


def build_dq_flags(df: pd.DataFrame) -> pd.Series:
    """Vectorized construction of pipe-delimited data-quality audit flags per row."""
    flag_parts: list[pd.Series] = [
        pd.Series(
            np.where(df["is_orphan"] == 1, "ORPHAN:" + df["orphan_type"].astype(str), ""),
            index=df.index,
        ),
        pd.Series(np.where(df["is_over_return"] == 1, "OVER_RETURN_CAPPED", ""), index=df.index),
        pd.Series(np.where(df["is_invalid_qty"] == 1, "INVALID_QTY_ZEROED", ""), index=df.index),
        pd.Series(np.where(df["is_negative_refund"] == 1, "NEG_REFUND_ABS", ""), index=df.index),
        pd.Series(np.where(df["is_null_refund"] == 1, "NULL_REFUND_IMPUTED", ""), index=df.index),
        pd.Series(
            np.where(
                df["is_unparseable_date"] == 1,
                "BAD_DATE_IMPUTED",
                np.where(df["is_non_iso_date"] == 1, "MIXED_DATE_PARSED", ""),
            ),
            index=df.index,
        ),
        pd.Series(
            np.where(
                df["is_null_reason"] == 1,
                "NULL_REASON",
                np.where(df["was_messy_reason"] == 1, "REASON_STANDARDIZED", ""),
            ),
            index=df.index,
        ),
    ]

    combined = pd.Series("", index=df.index, dtype="object")
    for part in flag_parts:
        has_part = part != ""
        has_prev = combined != ""
        combined = np.where(
            has_part & has_prev,
            combined + "|" + part,
            np.where(has_part, part, combined),
        )
    return pd.Series(np.where(combined == "", "CLEAN", combined), index=df.index, dtype="object")


def _load_raw_datasets(raw_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load and validate all four raw CSV datasets."""
    products_df = read_required_csv(raw_dir / "products.csv", RAW_SCHEMAS["products.csv"])
    orders_df = read_required_csv(raw_dir / "orders.csv", RAW_SCHEMAS["orders.csv"])
    order_items_df = read_required_csv(raw_dir / "order_items.csv", RAW_SCHEMAS["order_items.csv"])
    returns_raw = read_required_csv(raw_dir / "returns.csv", RAW_SCHEMAS["returns.csv"])
    return products_df, orders_df, order_items_df, returns_raw


def _deduplicate_returns(returns_raw: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Remove exact duplicate rows and duplicate return_id records."""
    raw_row_count = len(returns_raw)
    returns_dedup = (
        returns_raw.drop_duplicates()
        .drop_duplicates(subset=["return_id"], keep="first")
        .reset_index(drop=True)
    )
    return returns_dedup, raw_row_count - len(returns_dedup)


def _clean_return_attributes(returns_dedup: pd.DataFrame) -> pd.DataFrame:
    """Parse mixed dates and normalize return_reason values on deduplicated returns."""
    df = returns_dedup.copy()
    parsed_ret_dt, is_non_iso_date, is_unparseable_date = parse_mixed_dates(df["return_date"])
    df["parsed_return_date"] = parsed_ret_dt
    df["is_non_iso_date"] = is_non_iso_date.astype(int)
    df["is_unparseable_date"] = is_unparseable_date.astype(int)

    clean_reason, is_null_reason, was_messy_reason = standardize_reason(df["return_reason"])
    df["clean_return_reason"] = clean_reason
    df["is_null_reason"] = is_null_reason.astype(int)
    df["was_messy_reason"] = was_messy_reason.astype(int)
    return df


def _enrich_and_reconcile(
    returns_clean: pd.DataFrame,
    orders_df: pd.DataFrame,
    order_items_df: pd.DataFrame,
    products_df: pd.DataFrame,
) -> pd.DataFrame:
    """Join returns to order_items/orders/products, classify orphans, impute bad dates, and cap quantities."""
    orders_with_ts = orders_df.copy()
    orders_with_ts["order_date_ts"] = pd.to_datetime(orders_with_ts["order_date"])

    oi_enriched = order_items_df.merge(
        orders_with_ts[["order_id", "customer_id", "order_date", "order_date_ts", "channel", "region", "payment_method"]],
        on="order_id",
        how="left",
    ).rename(columns={"quantity": "ordered_qty", "unit_price": "sold_unit_price"})

    merged = returns_clean.merge(
        oi_enriched[["order_item_id", "order_id", "product_id", "ordered_qty", "sold_unit_price", "discount_pct", "order_date_ts"]],
        on=["order_id", "product_id"],
        how="left",
    ).merge(
        products_df[["product_id", "product_name", "category", "unit_price"]],
        on="product_id",
        how="left",
    )

    existing_order_ids = set(orders_with_ts["order_id"])
    merged["orphan_type"] = np.where(
        merged["order_item_id"].notna(),
        "MATCHED",
        np.where(merged["order_id"].isin(existing_order_ids), "ORDER_PRODUCT_MISMATCH", "MISSING_ORDER"),
    )

    median_valid_date = merged["parsed_return_date"].dropna().median()
    unparse_mask = merged["parsed_return_date"].isna()
    if unparse_mask.any():
        imputed_dates = np.where(
            merged.loc[unparse_mask, "order_date_ts"].notna(),
            merged.loc[unparse_mask, "order_date_ts"] + pd.Timedelta(days=7),
            median_valid_date,
        )
        merged.loc[unparse_mask, "parsed_return_date"] = pd.to_datetime(imputed_dates)

    return compute_effective_returns(merged)


def _remediate_refund_amounts(merged: pd.DataFrame) -> pd.DataFrame:
    """Fix negative refund amounts via abs() and impute null refunds from net unit price."""
    df = merged.copy()
    df["raw_refund_amount"] = df["refund_amount"]
    df["is_negative_refund"] = (df["raw_refund_amount"] < 0).astype(int)
    df["is_null_refund"] = df["raw_refund_amount"].isna().astype(int)

    net_unit_price = np.where(
        df["sold_unit_price"].notna(),
        df["sold_unit_price"] * (1.0 - df["discount_pct"].fillna(0.0)),
        df["unit_price"].fillna(0.0),
    )
    qty_for_refund = np.where(df["is_orphan"] == 0, df["effective_return_qty"], df["clean_return_qty"])
    imputed_refund = np.round(qty_for_refund * net_unit_price, 2)

    cleaned_refund = df["raw_refund_amount"].to_numpy(dtype=float, copy=True)
    cleaned_refund = np.where(cleaned_refund < 0, np.abs(cleaned_refund), cleaned_refund)
    cleaned_refund = np.where(np.isnan(cleaned_refund), imputed_refund, cleaned_refund)
    df["clean_refund_amount"] = np.round(cleaned_refund, 2)
    df["refund_status"] = df["refund_status"].fillna("Pending").astype(str).str.strip().str.title()
    df["dq_flag"] = build_dq_flags(df)
    return df


def _build_star_schema_exports(
    products_df: pd.DataFrame,
    orders_df: pd.DataFrame,
    order_items_df: pd.DataFrame,
    merged: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """Assemble Star Schema dimensions, fact tables, orphan quarantine, and enriched returns."""
    dim_product = products_df.copy()
    dim_reason = pd.DataFrame(REASON_METADATA, columns=["reason_id", "return_reason", "reason_category", "is_controllable"])
    reason_id_map = dict(zip(dim_reason["return_reason"], dim_reason["reason_id"]))

    order_dates_ts = pd.to_datetime(orders_df["order_date"])
    min_dt = min(order_dates_ts.min(), merged["parsed_return_date"].min())
    max_dt = max(order_dates_ts.max(), merged["parsed_return_date"].max())
    dim_date = build_dim_date(min_dt, max_dt)

    fact_order_items = (
        order_items_df.merge(
            orders_df[["order_id", "customer_id", "order_date", "channel", "region", "payment_method"]],
            on="order_id",
            how="left",
        )
        .assign(order_date_key=lambda d: pd.to_datetime(d["order_date"]).dt.strftime("%Y%m%d").astype(int))
        [
            [
                "order_item_id",
                "order_id",
                "customer_id",
                "product_id",
                "order_date_key",
                "channel",
                "region",
                "payment_method",
                "quantity",
                "unit_price",
                "discount_pct",
                "line_total",
            ]
        ]
    )

    enriched_src = merged.copy()
    enriched_src["return_date_str"] = enriched_src["parsed_return_date"].dt.strftime("%Y-%m-%d")
    enriched_src["return_date_key"] = enriched_src["parsed_return_date"].dt.strftime("%Y%m%d").astype(int)
    enriched_src["reason_id"] = enriched_src["clean_return_reason"].map(reason_id_map)

    fact_returns = enriched_src[
        [
            "return_id",
            "order_id",
            "order_item_id",
            "product_id",
            "return_date_key",
            "reason_id",
            "return_qty",
            "clean_return_qty",
            "effective_return_qty",
            "raw_refund_amount",
            "clean_refund_amount",
            "refund_status",
            "is_orphan",
            "orphan_type",
            "is_partial_return",
            "is_repeated_return",
            "is_over_return",
            "dq_flag",
        ]
    ].rename(columns={"return_qty": "raw_return_qty"})

    orphan_returns = enriched_src[enriched_src["is_orphan"] == 1][
        [
            "return_id",
            "order_id",
            "product_id",
            "product_name",
            "category",
            "return_date_str",
            "return_qty",
            "clean_return_reason",
            "raw_refund_amount",
            "clean_refund_amount",
            "refund_status",
            "orphan_type",
            "dq_flag",
        ]
    ].rename(columns={"return_date_str": "return_date", "clean_return_reason": "return_reason"})

    returns_enriched = enriched_src[
        [
            "return_id",
            "order_id",
            "order_item_id",
            "product_id",
            "product_name",
            "category",
            "return_date_str",
            "return_date_key",
            "clean_return_reason",
            "ordered_qty",
            "return_qty",
            "clean_return_qty",
            "effective_return_qty",
            "raw_refund_amount",
            "clean_refund_amount",
            "refund_status",
            "is_orphan",
            "orphan_type",
            "is_partial_return",
            "is_repeated_return",
            "is_over_return",
            "dq_flag",
        ]
    ].rename(columns={"return_date_str": "return_date", "clean_return_reason": "return_reason"})

    return {
        "dim_product.csv": dim_product,
        "dim_date.csv": dim_date,
        "dim_reason.csv": dim_reason,
        "fact_order_items.csv": fact_order_items,
        "fact_returns.csv": fact_returns,
        "orphan_returns.csv": orphan_returns,
        "returns_enriched.csv": returns_enriched,
    }


def _build_dq_metrics(
    raw_row_count: int,
    duplicates_removed: int,
    nulls_before: dict,
    merged: pd.DataFrame,
    fact_order_items: pd.DataFrame,
    fact_returns: pd.DataFrame,
) -> dict:
    """Compile auditable row-reconciliation and KPI summary metrics."""
    matched_mask = fact_returns["is_orphan"] == 0
    orphan_mask = fact_returns["is_orphan"] == 1
    matched_count = int(matched_mask.sum())
    orphan_count = int(orphan_mask.sum())
    total_dedup = len(fact_returns)

    if matched_count + orphan_count != total_dedup:
        raise DataValidationError(
            f"Accounting invariant failed: matched ({matched_count}) + orphan ({orphan_count}) != total ({total_dedup})"
        )

    total_units_sold = int(fact_order_items["quantity"].sum())
    total_units_returned = int(fact_returns.loc[matched_mask, "effective_return_qty"].sum())

    return {
        "raw_returns_rows": raw_row_count,
        "exact_duplicates_removed": duplicates_removed,
        "dedup_returns_rows": total_dedup,
        "matched_returns_rows": matched_count,
        "orphan_returns_rows": orphan_count,
        "orphan_missing_order": int((merged["orphan_type"] == "MISSING_ORDER").sum()),
        "orphan_order_product_mismatch": int((merged["orphan_type"] == "ORDER_PRODUCT_MISMATCH").sum()),
        "non_iso_dates_parsed": int(merged["is_non_iso_date"].sum() - merged["is_unparseable_date"].sum()),
        "unparseable_dates_imputed": int(merged["is_unparseable_date"].sum()),
        "messy_reasons_standardized": int(merged["was_messy_reason"].sum()),
        "null_reasons_imputed": int(merged["is_null_reason"].sum()),
        "null_refunds_imputed": int(merged["is_null_refund"].sum()),
        "negative_refunds_fixed": int(merged["is_negative_refund"].sum()),
        "invalid_qty_zeroed": int(merged["is_invalid_qty"].sum()),
        "partial_return_rows": int(merged["is_partial_return"].sum()),
        "repeated_return_rows": int(merged["is_repeated_return"].sum()),
        "over_return_rows_capped": int(merged["is_over_return"].sum()),
        "nulls_before": {k: int(v) for k, v in nulls_before.items()},
        "total_units_sold": total_units_sold,
        "total_units_returned_effective": total_units_returned,
        "overall_return_rate_pct": safe_pct_scalar(total_units_returned, total_units_sold),
        "total_clean_refund_matched": round(float(fact_returns.loc[matched_mask, "clean_refund_amount"].sum()), 2),
        "total_clean_refund_orphan": round(float(fact_returns.loc[orphan_mask, "clean_refund_amount"].sum()), 2),
    }


def clean_and_merge_pipeline(
    raw_dir: Path = RAW_DIR,
    cleaned_dir: Path = CLEANED_DIR,
    powerbi_dir: Path = POWERBI_DATA_DIR,
) -> dict:
    """Execute the full ETL pipeline from raw CSV ingestion to Star Schema & Power BI export."""
    cleaned_dir.mkdir(parents=True, exist_ok=True)
    powerbi_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Loading raw datasets from %s", raw_dir)
    products_df, orders_df, order_items_df, returns_raw = _load_raw_datasets(raw_dir)
    raw_row_count = len(returns_raw)
    nulls_before = returns_raw.isna().sum().to_dict()

    returns_dedup, duplicates_removed = _deduplicate_returns(returns_raw)
    logger.info("Deduplicated returns: %d raw -> %d unique (%d removed)", raw_row_count, len(returns_dedup), duplicates_removed)

    returns_clean = _clean_return_attributes(returns_dedup)
    merged = _enrich_and_reconcile(returns_clean, orders_df, order_items_df, products_df)
    merged = _remediate_refund_amounts(merged)

    exports = _build_star_schema_exports(products_df, orders_df, order_items_df, merged)
    for fname, frame in exports.items():
        frame.to_csv(cleaned_dir / fname, index=False)

    analytics = compute_analytics_tables(
        exports["dim_product.csv"],
        exports["dim_reason.csv"],
        exports["fact_order_items.csv"],
        exports["fact_returns.csv"],
        exports["dim_date.csv"],
    )
    for fname in (
        "dim_product.csv",
        "dim_date.csv",
        "dim_reason.csv",
        "fact_order_items.csv",
        "fact_returns.csv",
        "orphan_returns.csv",
    ):
        exports[fname].to_csv(powerbi_dir / fname, index=False)
    for view_name, frame in analytics.items():
        frame.to_csv(powerbi_dir / f"{view_name}.csv", index=False)

    dq_metrics = _build_dq_metrics(
        raw_row_count=raw_row_count,
        duplicates_removed=duplicates_removed,
        nulls_before=nulls_before,
        merged=merged,
        fact_order_items=exports["fact_order_items.csv"],
        fact_returns=exports["fact_returns.csv"],
    )

    with open(cleaned_dir / "data_quality_summary.json", "w", encoding="utf-8") as f:
        json.dump(dq_metrics, f, indent=2)

    logger.info(
        "ETL completed: %d matched, %d orphan, return_rate=%.2f%%",
        dq_metrics["matched_returns_rows"],
        dq_metrics["orphan_returns_rows"],
        dq_metrics["overall_return_rate_pct"],
    )
    return {"metrics": dq_metrics, "exports": exports, "analytics": analytics}


if __name__ == "__main__":
    result = clean_and_merge_pipeline()
    logger.info("Pipeline metrics summary:")
    for k, v in result["metrics"].items():
        if k != "nulls_before":
            logger.info("  %s: %s", k, v)
