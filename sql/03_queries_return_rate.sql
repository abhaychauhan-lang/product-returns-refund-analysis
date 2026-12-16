-- ============================================================================
-- 03_queries_return_rate.sql
-- Core Analytical Queries in Oracle SQL
-- ============================================================================

-- ----------------------------------------------------------------------------
-- Q1. Return Rate by Product (handles repeated & over-returns via CTE capping)
--     Filters to products with >= 100 units sold using HAVING.
-- ----------------------------------------------------------------------------
WITH line_returns AS (
    SELECT
        oi.order_item_id,
        oi.product_id,
        oi.quantity                                              AS ordered_qty,
        LEAST(NVL(SUM(ret.clean_return_qty), 0), oi.quantity)    AS capped_returned_qty,
        NVL(SUM(ret.clean_refund_amount), 0)                     AS line_refund_amount,
        COUNT(ret.return_id)                                     AS return_events
    FROM FACT_ORDER_ITEMS oi
    LEFT JOIN FACT_RETURNS ret
        ON oi.order_item_id = ret.order_item_id
       AND ret.is_orphan = 0
    GROUP BY oi.order_item_id, oi.product_id, oi.quantity
)
SELECT
    prod.product_id,
    prod.product_name,
    prod.category,
    SUM(lr.ordered_qty)                                                         AS units_sold,
    SUM(lr.capped_returned_qty)                                                 AS units_returned,
    ROUND(SUM(lr.capped_returned_qty) * 100.0 / NULLIF(SUM(lr.ordered_qty), 0), 2) AS return_rate_pct,
    ROUND(SUM(lr.line_refund_amount), 2)                                        AS total_refund_amount,
    SUM(lr.return_events)                                                       AS return_events
FROM DIM_PRODUCT prod
JOIN line_returns lr
    ON prod.product_id = lr.product_id
GROUP BY prod.product_id, prod.product_name, prod.category
HAVING SUM(lr.ordered_qty) >= 100
ORDER BY return_rate_pct DESC, total_refund_amount DESC;

-- ----------------------------------------------------------------------------
-- Q2. Return Rate by Category
-- ----------------------------------------------------------------------------
WITH line_returns AS (
    SELECT
        oi.order_item_id,
        oi.product_id,
        oi.quantity                                              AS ordered_qty,
        oi.line_total,
        LEAST(NVL(SUM(ret.clean_return_qty), 0), oi.quantity)    AS capped_returned_qty,
        NVL(SUM(ret.clean_refund_amount), 0)                     AS line_refund_amount
    FROM FACT_ORDER_ITEMS oi
    LEFT JOIN FACT_RETURNS ret
        ON oi.order_item_id = ret.order_item_id
       AND ret.is_orphan = 0
    GROUP BY oi.order_item_id, oi.product_id, oi.quantity, oi.line_total
)
SELECT
    prod.category,
    COUNT(DISTINCT prod.product_id)                                              AS product_count,
    SUM(lr.ordered_qty)                                                          AS units_sold,
    SUM(lr.capped_returned_qty)                                                  AS units_returned,
    ROUND(SUM(lr.capped_returned_qty) * 100.0 / NULLIF(SUM(lr.ordered_qty), 0), 2) AS return_rate_pct,
    ROUND(SUM(lr.line_total), 2)                                                 AS gross_revenue,
    ROUND(SUM(lr.line_refund_amount), 2)                                         AS total_refund_amount,
    ROUND(SUM(lr.line_refund_amount) * 100.0 / NULLIF(SUM(lr.line_total), 0), 2) AS refund_pct_of_revenue
FROM DIM_PRODUCT prod
JOIN line_returns lr
    ON prod.product_id = lr.product_id
GROUP BY prod.category
HAVING SUM(lr.ordered_qty) > 0
ORDER BY return_rate_pct DESC;

-- ----------------------------------------------------------------------------
-- Q3A. Top 5 Products by Return Rate (%)
-- ----------------------------------------------------------------------------
SELECT
    product_id,
    product_name,
    category,
    units_sold,
    units_returned,
    return_rate_pct,
    total_refund_amount
FROM VW_PRODUCT_RETURN_RATE
ORDER BY return_rate_pct DESC, total_refund_amount DESC
FETCH FIRST 5 ROWS ONLY;

-- ----------------------------------------------------------------------------
-- Q3B. Top 5 Products by Refund Value (INR / ₹)
-- ----------------------------------------------------------------------------
SELECT
    product_id,
    product_name,
    category,
    units_sold,
    units_returned,
    return_rate_pct,
    total_refund_amount
FROM VW_PRODUCT_RETURN_RATE
ORDER BY total_refund_amount DESC, return_rate_pct DESC
FETCH FIRST 5 ROWS ONLY;

-- ----------------------------------------------------------------------------
-- Q4. Top Return Reasons by Category (Window Functions: RANK & ROW_NUMBER)
-- ----------------------------------------------------------------------------
WITH reason_agg AS (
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
    RANK()       OVER (PARTITION BY category ORDER BY return_events DESC)                           AS reason_rank,
    ROW_NUMBER() OVER (PARTITION BY category ORDER BY return_events DESC, total_refund_amount DESC) AS reason_rownum
FROM reason_agg
ORDER BY category, reason_rank;

-- ----------------------------------------------------------------------------
-- Q5. Monthly Return Trend with single-pass LAG() CTE for MoM Change
-- ----------------------------------------------------------------------------
WITH monthly_sold AS (
    SELECT
        dt.year_month,
        COUNT(DISTINCT oi.order_id) AS total_orders,
        SUM(oi.quantity)            AS units_sold
    FROM FACT_ORDER_ITEMS oi
    JOIN DIM_DATE dt ON oi.order_date_key = dt.date_key
    GROUP BY dt.year_month
),
monthly_ret AS (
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
combined AS (
    SELECT
        COALESCE(ms.year_month, mr.year_month) AS year_month,
        NVL(ms.total_orders, 0)                AS total_orders,
        NVL(ms.units_sold, 0)                  AS units_sold,
        NVL(mr.return_events, 0)               AS return_events,
        NVL(mr.units_returned, 0)              AS units_returned,
        NVL(mr.total_refund_amount, 0)         AS total_refund_amount,
        CASE
            WHEN NVL(ms.units_sold, 0) > 0
            THEN ROUND(NVL(mr.units_returned, 0) * 100.0 / ms.units_sold, 2)
            ELSE 0
        END AS return_rate_pct
    FROM monthly_sold ms
    FULL OUTER JOIN monthly_ret mr
        ON ms.year_month = mr.year_month
),
monthly_with_prev AS (
    SELECT
        year_month,
        total_orders,
        units_sold,
        return_events,
        units_returned,
        return_rate_pct,
        total_refund_amount,
        LAG(total_refund_amount) OVER (ORDER BY year_month) AS prev_month_refund
    FROM combined
)
SELECT
    year_month,
    total_orders,
    units_sold,
    return_events,
    units_returned,
    return_rate_pct,
    total_refund_amount,
    prev_month_refund,
    ROUND((total_refund_amount - prev_month_refund) * 100.0 / NULLIF(prev_month_refund, 0), 2) AS refund_mom_change_pct
FROM monthly_with_prev
ORDER BY year_month;

-- ----------------------------------------------------------------------------
-- Q6. Orphan Returns Detection via LEFT JOIN ... WHERE order_item_id IS NULL
-- ----------------------------------------------------------------------------
SELECT
    ret.return_id,
    ret.order_id,
    ret.product_id,
    prod.product_name,
    prod.category,
    dt.full_date AS return_date,
    rsn.return_reason,
    ret.raw_return_qty,
    ret.clean_refund_amount,
    ret.orphan_type,
    ret.dq_flag
FROM FACT_RETURNS ret
LEFT JOIN FACT_ORDER_ITEMS oi
    ON ret.order_id   = oi.order_id
   AND ret.product_id = oi.product_id
JOIN DIM_PRODUCT prod ON ret.product_id      = prod.product_id
JOIN DIM_DATE    dt   ON ret.return_date_key = dt.date_key
JOIN DIM_REASON  rsn  ON ret.reason_id       = rsn.reason_id
WHERE oi.order_item_id IS NULL
ORDER BY ret.return_id;
