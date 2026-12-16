"""
load_to_oracle.py
-----------------
Loads cleaned Star Schema CSVs into Oracle Database using python-oracledb,
OR validates the exact Star Schema + analytical SQL parity offline in SQLite.

Usage:
    # Offline SQL cross-validation (no Oracle server required):
    python python/load_to_oracle.py --mode sqlite

    # Oracle Database load & validation:
    python python/load_to_oracle.py --mode oracle --dsn localhost:1521/XEPDB1 --user returns_user --password <pw>
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

import pandas as pd

PYTHON_DIR = Path(__file__).resolve().parent
if str(PYTHON_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_DIR))

from config import (  # noqa: E402
    CLEANED_DIR,
    POWERBI_DATA_DIR as POWERBI_DIR,
    PROJECT_ROOT,
    SQL_DIR,
    DatabaseLoadError,
    get_logger,
    read_required_csv,
)

logger = get_logger(__name__)

_SQLITE_DDL = """
CREATE TABLE DIM_PRODUCT (
    product_id   TEXT PRIMARY KEY,
    product_name TEXT NOT NULL,
    category     TEXT NOT NULL,
    sub_category TEXT,
    brand        TEXT,
    unit_price   REAL NOT NULL,
    unit_cost    REAL NOT NULL,
    supplier_id  TEXT,
    launch_date  TEXT
);
CREATE TABLE DIM_DATE (
    date_key     INTEGER PRIMARY KEY,
    full_date    TEXT NOT NULL UNIQUE,
    year         INTEGER NOT NULL,
    quarter      INTEGER NOT NULL,
    month_num    INTEGER NOT NULL,
    month_name   TEXT NOT NULL,
    year_month   TEXT NOT NULL,
    day_of_month INTEGER NOT NULL,
    day_of_week  TEXT NOT NULL,
    is_weekend   INTEGER NOT NULL
);
CREATE TABLE DIM_REASON (
    reason_id       TEXT PRIMARY KEY,
    return_reason   TEXT NOT NULL UNIQUE,
    reason_category TEXT NOT NULL,
    is_controllable INTEGER NOT NULL
);
CREATE TABLE FACT_ORDER_ITEMS (
    order_item_id  TEXT PRIMARY KEY,
    order_id       TEXT NOT NULL,
    customer_id    TEXT NOT NULL,
    product_id     TEXT NOT NULL REFERENCES DIM_PRODUCT(product_id),
    order_date_key INTEGER NOT NULL REFERENCES DIM_DATE(date_key),
    channel        TEXT NOT NULL,
    region         TEXT NOT NULL,
    payment_method TEXT,
    quantity       INTEGER NOT NULL CHECK (quantity > 0),
    unit_price     REAL NOT NULL,
    discount_pct   REAL NOT NULL,
    line_total     REAL NOT NULL,
    UNIQUE (order_id, product_id)
);
CREATE TABLE FACT_RETURNS (
    return_id            TEXT PRIMARY KEY,
    order_id             TEXT NOT NULL,
    order_item_id        TEXT NULL REFERENCES FACT_ORDER_ITEMS(order_item_id),
    product_id           TEXT NOT NULL REFERENCES DIM_PRODUCT(product_id),
    return_date_key      INTEGER NOT NULL REFERENCES DIM_DATE(date_key),
    reason_id            TEXT NOT NULL REFERENCES DIM_REASON(reason_id),
    raw_return_qty       REAL,
    clean_return_qty     INTEGER NOT NULL,
    effective_return_qty INTEGER NOT NULL,
    raw_refund_amount    REAL,
    clean_refund_amount  REAL NOT NULL,
    refund_status        TEXT NOT NULL,
    is_orphan            INTEGER NOT NULL,
    orphan_type          TEXT NOT NULL,
    is_partial_return    INTEGER NOT NULL,
    is_repeated_return   INTEGER NOT NULL,
    is_over_return       INTEGER NOT NULL,
    dq_flag              TEXT NOT NULL
);
"""


def _prepare_frames(cleaned_dir: Path) -> dict[str, pd.DataFrame]:
    """Load Star Schema CSV files in foreign-key dependency order."""
    return {
        "DIM_PRODUCT": read_required_csv(cleaned_dir / "dim_product.csv"),
        "DIM_DATE": read_required_csv(cleaned_dir / "dim_date.csv"),
        "DIM_REASON": read_required_csv(cleaned_dir / "dim_reason.csv"),
        "FACT_ORDER_ITEMS": read_required_csv(cleaned_dir / "fact_order_items.csv"),
        "FACT_RETURNS": read_required_csv(cleaned_dir / "fact_returns.csv"),
    }


def _split_oracle_statements(sql_text: str) -> list[str]:
    """
    Split Oracle SQL / PL/SQL script text into executable statements, stripping
    single-line `--` comments while preserving PL/SQL `BEGIN ... END;` blocks.
    """
    lines = [line for line in sql_text.splitlines() if not line.strip().startswith("--")]
    cleaned = "\n".join(lines)

    statements: list[str] = []
    # Split on standalone `/` PL/SQL terminators first, then on `;` for SQL statements
    for block in cleaned.split("\n/\n"):
        blk = block.strip()
        if not blk:
            continue
        if blk.upper().startswith("BEGIN"):
            statements.append(blk if blk.endswith(";") else blk + ";")
        else:
            for stmt in blk.split(";"):
                s = stmt.strip().lstrip("/").strip()
                if s:
                    statements.append(s)
    return statements


def run_sqlite_validation(cleaned_dir: Path = CLEANED_DIR, powerbi_dir: Path = POWERBI_DIR) -> dict:
    """
    Create an in-memory SQLite Star Schema mirror, load cleaned CSVs, run SQL
    analytical queries equivalent to sql/03_queries_return_rate.sql & 04_views.sql,
    and assert exact numeric parity against Python pandas outputs.
    """
    frames = _prepare_frames(cleaned_dir)
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(_SQLITE_DDL)

        for tbl, df in frames.items():
            df.to_sql(tbl, conn, if_exists="append", index=False)

        # Shared CTE query for product-level capped returns
        sql_prod = pd.read_sql_query(
            """
            WITH line_returns AS (
                SELECT
                    oi.order_item_id,
                    oi.product_id,
                    oi.quantity AS ordered_qty,
                    MIN(COALESCE(SUM(r.clean_return_qty), 0), oi.quantity) AS capped_returned_qty,
                    COALESCE(SUM(r.clean_refund_amount), 0.0) AS line_refund_amount,
                    COUNT(r.return_id) AS return_events
                FROM FACT_ORDER_ITEMS oi
                LEFT JOIN FACT_RETURNS r
                    ON oi.order_item_id = r.order_item_id
                   AND r.is_orphan = 0
                GROUP BY oi.order_item_id, oi.product_id, oi.quantity
            )
            SELECT
                p.product_id,
                p.product_name,
                p.category,
                SUM(lr.ordered_qty) AS units_sold,
                SUM(lr.capped_returned_qty) AS units_returned,
                ROUND(SUM(lr.capped_returned_qty) * 100.0 / NULLIF(SUM(lr.ordered_qty), 0), 2) AS return_rate_pct,
                ROUND(SUM(lr.line_refund_amount), 2) AS total_refund_amount,
                SUM(lr.return_events) AS return_events
            FROM DIM_PRODUCT p
            JOIN line_returns lr ON p.product_id = lr.product_id
            GROUP BY p.product_id, p.product_name, p.category
            ORDER BY return_rate_pct DESC, total_refund_amount DESC;
            """,
            conn,
        )

        # Category return rate
        sql_cat = pd.read_sql_query(
            """
            WITH line_returns AS (
                SELECT
                    oi.order_item_id,
                    oi.product_id,
                    oi.quantity AS ordered_qty,
                    oi.line_total,
                    MIN(COALESCE(SUM(r.clean_return_qty), 0), oi.quantity) AS capped_returned_qty,
                    COALESCE(SUM(r.clean_refund_amount), 0.0) AS line_refund_amount
                FROM FACT_ORDER_ITEMS oi
                LEFT JOIN FACT_RETURNS r
                    ON oi.order_item_id = r.order_item_id
                   AND r.is_orphan = 0
                GROUP BY oi.order_item_id, oi.product_id, oi.quantity, oi.line_total
            )
            SELECT
                p.category,
                COUNT(DISTINCT p.product_id) AS product_count,
                SUM(lr.ordered_qty) AS units_sold,
                SUM(lr.capped_returned_qty) AS units_returned,
                ROUND(SUM(lr.capped_returned_qty) * 100.0 / NULLIF(SUM(lr.ordered_qty), 0), 2) AS return_rate_pct,
                ROUND(SUM(lr.line_total), 2) AS gross_revenue,
                ROUND(SUM(lr.line_refund_amount), 2) AS total_refund_amount
            FROM DIM_PRODUCT p
            JOIN line_returns lr ON p.product_id = lr.product_id
            GROUP BY p.category
            ORDER BY return_rate_pct DESC;
            """,
            conn,
        )

        # Top 5 Return Reasons
        sql_reasons = pd.read_sql_query(
            """
            SELECT
                dr.return_reason,
                COUNT(r.return_id) AS return_events,
                SUM(r.effective_return_qty) AS units_returned,
                ROUND(SUM(r.clean_refund_amount), 2) AS total_refund_amount
            FROM FACT_RETURNS r
            JOIN DIM_REASON dr ON r.reason_id = dr.reason_id
            WHERE r.is_orphan = 0
            GROUP BY dr.return_reason
            ORDER BY return_events DESC
            LIMIT 5;
            """,
            conn,
        )

        # Orphan Returns via LEFT JOIN ... WHERE oi.order_item_id IS NULL
        sql_orphans = pd.read_sql_query(
            """
            SELECT r.return_id, r.order_id, r.product_id, r.orphan_type, r.clean_refund_amount
            FROM FACT_RETURNS r
            LEFT JOIN FACT_ORDER_ITEMS oi
                ON r.order_id = oi.order_id
               AND r.product_id = oi.product_id
            WHERE oi.order_item_id IS NULL
            ORDER BY r.return_id;
            """,
            conn,
        )

        # Monthly Return Trend with single LAG() evaluation via CTE
        sql_monthly = pd.read_sql_query(
            """
            WITH sold_m AS (
                SELECT d.year_month, COUNT(DISTINCT oi.order_id) AS total_orders, SUM(oi.quantity) AS units_sold
                FROM FACT_ORDER_ITEMS oi
                JOIN DIM_DATE d ON oi.order_date_key = d.date_key
                GROUP BY d.year_month
            ),
            ret_m AS (
                SELECT d.year_month, COUNT(r.return_id) AS return_events,
                       SUM(r.effective_return_qty) AS units_returned,
                       ROUND(SUM(r.clean_refund_amount), 2) AS total_refund_amount
                FROM FACT_RETURNS r
                JOIN DIM_DATE d ON r.return_date_key = d.date_key
                WHERE r.is_orphan = 0
                GROUP BY d.year_month
            ),
            all_months AS (
                SELECT year_month FROM sold_m
                UNION
                SELECT year_month FROM ret_m
            ),
            combined AS (
                SELECT
                    m.year_month,
                    COALESCE(s.total_orders, 0) AS total_orders,
                    COALESCE(s.units_sold, 0) AS units_sold,
                    COALESCE(r.return_events, 0) AS return_events,
                    COALESCE(r.units_returned, 0) AS units_returned,
                    COALESCE(r.total_refund_amount, 0.0) AS total_refund_amount,
                    CASE WHEN COALESCE(s.units_sold, 0) > 0
                         THEN ROUND(COALESCE(r.units_returned, 0) * 100.0 / s.units_sold, 2)
                         ELSE 0.0 END AS return_rate_pct
                FROM all_months m
                LEFT JOIN sold_m s ON m.year_month = s.year_month
                LEFT JOIN ret_m  r ON m.year_month = r.year_month
            ),
            with_lag AS (
                SELECT
                    year_month, total_orders, units_sold, return_events, units_returned,
                    return_rate_pct, total_refund_amount,
                    LAG(total_refund_amount) OVER (ORDER BY year_month) AS prev_month_refund
                FROM combined
            )
            SELECT
                year_month, total_orders, units_sold, return_events, units_returned,
                return_rate_pct, total_refund_amount, prev_month_refund,
                CASE WHEN prev_month_refund > 0
                     THEN ROUND((total_refund_amount - prev_month_refund) * 100.0 / prev_month_refund, 2)
                     ELSE NULL END AS refund_mom_change_pct
            FROM with_lag
            ORDER BY year_month;
            """,
            conn,
        )
    finally:
        conn.close()

    # Cross-check against Python pandas view CSVs
    py_prod = read_required_csv(powerbi_dir / "vw_product_return_rate.csv")
    py_cat = read_required_csv(powerbi_dir / "vw_category_returns.csv")
    py_reasons = read_required_csv(powerbi_dir / "vw_return_reasons_overall.csv").head(5)
    py_monthly = read_required_csv(powerbi_dir / "vw_monthly_returns.csv")
    py_orphans = read_required_csv(cleaned_dir / "orphan_returns.csv")

    prod_cmp = py_prod[["product_id", "units_sold", "units_returned", "return_rate_pct", "total_refund_amount"]].merge(
        sql_prod[["product_id", "units_sold", "units_returned", "return_rate_pct", "total_refund_amount"]],
        on="product_id",
        suffixes=("_py", "_sql"),
    )
    prod_exact = bool(
        len(prod_cmp) == len(py_prod)
        and (prod_cmp["units_sold_py"] == prod_cmp["units_sold_sql"]).all()
        and (prod_cmp["units_returned_py"] == prod_cmp["units_returned_sql"]).all()
        and (prod_cmp["return_rate_pct_py"] == prod_cmp["return_rate_pct_sql"]).all()
        and (prod_cmp["total_refund_amount_py"].round(2) == prod_cmp["total_refund_amount_sql"].round(2)).all()
    )

    cat_cmp = py_cat[["category", "units_sold", "units_returned", "return_rate_pct", "total_refund_amount"]].merge(
        sql_cat[["category", "units_sold", "units_returned", "return_rate_pct", "total_refund_amount"]],
        on="category",
        suffixes=("_py", "_sql"),
    )
    cat_exact = bool(
        len(cat_cmp) == len(py_cat)
        and (cat_cmp["units_sold_py"] == cat_cmp["units_sold_sql"]).all()
        and (cat_cmp["units_returned_py"] == cat_cmp["units_returned_sql"]).all()
        and (cat_cmp["return_rate_pct_py"] == cat_cmp["return_rate_pct_sql"]).all()
        and (cat_cmp["total_refund_amount_py"].round(2) == cat_cmp["total_refund_amount_sql"].round(2)).all()
    )

    reasons_cmp = py_reasons[["return_reason", "return_events", "units_returned", "total_refund_amount"]].merge(
        sql_reasons[["return_reason", "return_events", "units_returned", "total_refund_amount"]],
        on="return_reason",
        suffixes=("_py", "_sql"),
    )
    reasons_exact = bool(
        len(reasons_cmp) == len(py_reasons)
        and (reasons_cmp["return_events_py"] == reasons_cmp["return_events_sql"]).all()
        and (reasons_cmp["units_returned_py"] == reasons_cmp["units_returned_sql"]).all()
        and (reasons_cmp["total_refund_amount_py"].round(2) == reasons_cmp["total_refund_amount_sql"].round(2)).all()
    )

    monthly_cmp = py_monthly[["year_month", "units_sold", "units_returned", "return_rate_pct", "total_refund_amount"]].merge(
        sql_monthly[["year_month", "units_sold", "units_returned", "return_rate_pct", "total_refund_amount"]],
        on="year_month",
        suffixes=("_py", "_sql"),
    )
    monthly_exact = bool(
        len(monthly_cmp) == len(py_monthly)
        and (monthly_cmp["units_sold_py"] == monthly_cmp["units_sold_sql"]).all()
        and (monthly_cmp["units_returned_py"] == monthly_cmp["units_returned_sql"]).all()
        and (monthly_cmp["return_rate_pct_py"] == monthly_cmp["return_rate_pct_sql"]).all()
        and (monthly_cmp["total_refund_amount_py"].round(2) == monthly_cmp["total_refund_amount_sql"].round(2)).all()
    )

    orphan_exact = len(sql_orphans) == len(py_orphans)

    return {
        "product_parity": prod_exact,
        "category_parity": cat_exact,
        "reasons_parity": reasons_exact,
        "monthly_parity": monthly_exact,
        "orphan_count_parity": orphan_exact,
        "sql_prod": sql_prod,
        "sql_cat": sql_cat,
        "sql_reasons": sql_reasons,
        "sql_orphans": sql_orphans,
        "sql_monthly": sql_monthly,
    }


def load_to_oracle(dsn: str, user: str, password: str, cleaned_dir: Path = CLEANED_DIR) -> None:
    """Execute DDL and bulk-load all Star Schema tables into Oracle via python-oracledb."""
    try:
        import oracledb  # Lazy import so offline SQLite mode does not require driver
    except ImportError as exc:
        raise DatabaseLoadError("python-oracledb is required for Oracle mode: pip install oracledb") from exc

    frames = _prepare_frames(cleaned_dir)

    try:
        with oracledb.connect(user=user, password=password, dsn=dsn) as conn:
            cur = conn.cursor()

            ddl_text = (SQL_DIR / "01_ddl.sql").read_text(encoding="utf-8")
            for stmt in _split_oracle_statements(ddl_text):
                cur.execute(stmt)

            frames["DIM_PRODUCT"]["launch_date"] = pd.to_datetime(frames["DIM_PRODUCT"]["launch_date"]).dt.date
            frames["DIM_DATE"]["full_date"] = pd.to_datetime(frames["DIM_DATE"]["full_date"]).dt.date

            insert_specs = [
                (
                    "DIM_PRODUCT",
                    "INSERT INTO DIM_PRODUCT (product_id, product_name, category, sub_category, brand, unit_price, unit_cost, supplier_id, launch_date) VALUES (:1,:2,:3,:4,:5,:6,:7,:8,:9)",
                    frames["DIM_PRODUCT"][
                        ["product_id", "product_name", "category", "sub_category", "brand", "unit_price", "unit_cost", "supplier_id", "launch_date"]
                    ],
                ),
                (
                    "DIM_DATE",
                    "INSERT INTO DIM_DATE (date_key, full_date, year, quarter, month_num, month_name, year_month, day_of_month, day_of_week, is_weekend) VALUES (:1,:2,:3,:4,:5,:6,:7,:8,:9,:10)",
                    frames["DIM_DATE"],
                ),
                (
                    "DIM_REASON",
                    "INSERT INTO DIM_REASON (reason_id, return_reason, reason_category, is_controllable) VALUES (:1,:2,:3,:4)",
                    frames["DIM_REASON"],
                ),
                (
                    "FACT_ORDER_ITEMS",
                    "INSERT INTO FACT_ORDER_ITEMS (order_item_id, order_id, customer_id, product_id, order_date_key, channel, region, payment_method, quantity, unit_price, discount_pct, line_total) VALUES (:1,:2,:3,:4,:5,:6,:7,:8,:9,:10,:11,:12)",
                    frames["FACT_ORDER_ITEMS"],
                ),
                (
                    "FACT_RETURNS",
                    "INSERT INTO FACT_RETURNS (return_id, order_id, order_item_id, product_id, return_date_key, reason_id, raw_return_qty, clean_return_qty, effective_return_qty, raw_refund_amount, clean_refund_amount, refund_status, is_orphan, orphan_type, is_partial_return, is_repeated_return, is_over_return, dq_flag) VALUES (:1,:2,:3,:4,:5,:6,:7,:8,:9,:10,:11,:12,:13,:14,:15,:16,:17,:18)",
                    frames["FACT_RETURNS"],
                ),
            ]

            for name, sql, df in insert_specs:
                rows = df.where(pd.notna(df), None).values.tolist()
                cur.executemany(sql, rows, batcherrors=False)
                logger.info("Loaded %s rows into %s", f"{len(rows):,}", name)

            views_text = (SQL_DIR / "04_views.sql").read_text(encoding="utf-8")
            for stmt in _split_oracle_statements(views_text):
                cur.execute(stmt)

            conn.commit()
            logger.info("Oracle load and view creation committed successfully.")
    except Exception as exc:
        raise DatabaseLoadError(f"Failed loading Star Schema into Oracle ({dsn}): {exc}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description="Load Star Schema into Oracle or run offline SQLite parity check.")
    parser.add_argument("--mode", choices=["sqlite", "oracle"], default="sqlite")
    parser.add_argument("--dsn", default=os.getenv("ORACLE_DSN", "localhost:1521/XEPDB1"))
    parser.add_argument("--user", default=os.getenv("ORACLE_USER", "returns_user"))
    parser.add_argument("--password", default=os.getenv("ORACLE_PASSWORD", ""))
    args = parser.parse_args()

    if args.mode == "sqlite":
        res = run_sqlite_validation()
        logger.info("SQLite Star Schema Parity Check:")
        logger.info("  Product return rate Python == SQL: %s", res["product_parity"])
        logger.info("  Category return rate Python == SQL: %s", res["category_parity"])
        logger.info("  Top 5 reasons Python == SQL: %s", res["reasons_parity"])
        logger.info("  Monthly trend Python == SQL: %s", res["monthly_parity"])
        logger.info("  Orphan count Python == SQL (%d rows): %s", len(res["sql_orphans"]), res["orphan_count_parity"])
        print("\nTop 5 Return Reasons (SQL):")
        print(res["sql_reasons"].to_string(index=False))
        print("\nCategory Return Rates (SQL):")
        print(res["sql_cat"].to_string(index=False))
        if not (
            res["product_parity"]
            and res["category_parity"]
            and res["reasons_parity"]
            and res["monthly_parity"]
            and res["orphan_count_parity"]
        ):
            raise SystemExit(1)
    else:
        if not args.password:
            raise SystemExit("Provide --password or set ORACLE_PASSWORD for Oracle mode.")
        load_to_oracle(args.dsn, args.user, args.password)


if __name__ == "__main__":
    main()
