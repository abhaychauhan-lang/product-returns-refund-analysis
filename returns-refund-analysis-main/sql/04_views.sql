-- ============================================================================
-- 04_views.sql
-- Reporting Views for Oracle Analytics & Power BI Direct Export
-- ============================================================================

CREATE OR REPLACE VIEW VW_PRODUCT_RETURN_RATE AS
WITH sold_agg AS (
    SELECT
        product_id,
        COUNT(order_item_id)      AS order_lines,
        SUM(quantity)             AS units_sold,
        ROUND(SUM(line_total), 2) AS gross_revenue
    FROM FACT_ORDER_ITEMS
    GROUP BY product_id
),
ret_agg AS (
    SELECT
        product_id,
        COUNT(return_id)                   AS return_events,
        SUM(effective_return_qty)          AS units_returned,
        ROUND(SUM(clean_refund_amount), 2) AS total_refund_amount
    FROM FACT_RETURNS
    WHERE is_orphan = 0
    GROUP BY product_id
)
SELECT
    prod.product_id,
    prod.product_name,
    prod.category,
    prod.sub_category,
    prod.brand,
    prod.unit_price,
    prod.unit_cost,
    NVL(sold.order_lines, 0)         AS order_lines,
    NVL(sold.units_sold, 0)          AS units_sold,
    NVL(sold.gross_revenue, 0)       AS gross_revenue,
    NVL(ret.return_events, 0)        AS return_events,
    NVL(ret.units_returned, 0)       AS units_returned,
    NVL(ret.total_refund_amount, 0)  AS total_refund_amount,
    ROUND(NVL(ret.units_returned, 0) * 100.0 / NULLIF(sold.units_sold, 0), 2) AS return_rate_pct
FROM DIM_PRODUCT prod
LEFT JOIN sold_agg sold ON prod.product_id = sold.product_id
LEFT JOIN ret_agg  ret  ON prod.product_id = ret.product_id;

CREATE OR REPLACE VIEW VW_CATEGORY_RETURNS AS
SELECT
    category,
    COUNT(product_id)                  AS product_count,
    SUM(units_sold)                    AS units_sold,
    SUM(units_returned)                AS units_returned,
    ROUND(SUM(gross_revenue), 2)       AS gross_revenue,
    ROUND(SUM(total_refund_amount), 2) AS total_refund_amount,
    SUM(return_events)                 AS return_events,
    ROUND(SUM(units_returned) * 100.0 / NULLIF(SUM(units_sold), 0), 2)            AS return_rate_pct,
    ROUND(SUM(total_refund_amount) * 100.0 / NULLIF(SUM(gross_revenue), 0), 2)    AS refund_pct_of_revenue
FROM VW_PRODUCT_RETURN_RATE
GROUP BY category;

CREATE OR REPLACE VIEW VW_RETURN_REASONS AS
WITH reason_counts AS (
    SELECT
        prod.category,
        rsn.return_reason,
        COUNT(ret.return_id)                   AS return_events,
        SUM(ret.effective_return_qty)          AS units_returned,
        ROUND(SUM(ret.clean_refund_amount), 2) AS total_refund_amount
    FROM FACT_RETURNS ret
    JOIN DIM_PRODUCT prod ON ret.product_id = prod.product_id
    JOIN DIM_REASON  rsn  ON ret.reason_id  = rsn.reason_id
    WHERE ret.is_orphan = 0
    GROUP BY prod.category, rsn.return_reason
)
SELECT
    category,
    return_reason,
    return_events,
    units_returned,
    total_refund_amount,
    DENSE_RANK() OVER (PARTITION BY category ORDER BY return_events DESC) AS reason_rank
FROM reason_counts;

CREATE OR REPLACE VIEW VW_MONTHLY_RETURNS AS
WITH sold_m AS (
    SELECT
        dt.year_month,
        COUNT(DISTINCT oi.order_id) AS total_orders,
        SUM(oi.quantity)            AS units_sold,
        ROUND(SUM(oi.line_total), 2) AS gross_revenue
    FROM FACT_ORDER_ITEMS oi
    JOIN DIM_DATE dt ON oi.order_date_key = dt.date_key
    GROUP BY dt.year_month
),
ret_m AS (
    SELECT
        dt.year_month,
        COUNT(ret.return_id)                   AS return_events,
        SUM(ret.effective_return_qty)          AS units_returned,
        ROUND(SUM(ret.clean_refund_amount), 2) AS total_refund_amount
    FROM FACT_RETURNS ret
    JOIN DIM_DATE dt ON ret.return_date_key = dt.date_key
    WHERE ret.is_orphan = 0
    GROUP BY dt.year_month
),
merged_m AS (
    SELECT
        COALESCE(s.year_month, r.year_month) AS year_month,
        NVL(s.total_orders, 0)               AS total_orders,
        NVL(s.units_sold, 0)                 AS units_sold,
        NVL(s.gross_revenue, 0)              AS gross_revenue,
        NVL(r.return_events, 0)              AS return_events,
        NVL(r.units_returned, 0)             AS units_returned,
        NVL(r.total_refund_amount, 0)        AS total_refund_amount
    FROM sold_m s
    FULL OUTER JOIN ret_m r ON s.year_month = r.year_month
),
monthly_with_prev AS (
    SELECT
        year_month,
        total_orders,
        units_sold,
        gross_revenue,
        return_events,
        units_returned,
        total_refund_amount,
        CASE
            WHEN units_sold > 0 THEN ROUND(units_returned * 100.0 / units_sold, 2)
            ELSE 0
        END AS return_rate_pct,
        LAG(total_refund_amount) OVER (ORDER BY year_month) AS prev_month_refund
    FROM merged_m
)
SELECT
    year_month,
    total_orders,
    units_sold,
    gross_revenue,
    return_events,
    units_returned,
    total_refund_amount,
    return_rate_pct,
    prev_month_refund,
    ROUND((total_refund_amount - prev_month_refund) * 100.0 / NULLIF(prev_month_refund, 0), 2) AS refund_mom_change_pct
FROM monthly_with_prev;
