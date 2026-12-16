-- ============================================================================
-- 05_validation_queries.sql
-- Post-Load Audit & Python-vs-SQL Cross-Validation Queries
-- ============================================================================

-- 1. Accounting check: matched + orphan = total deduplicated returns
WITH counts AS (
    SELECT
        COUNT(*)                                         AS total_returns,
        SUM(CASE WHEN is_orphan = 0 THEN 1 ELSE 0 END)   AS matched_returns,
        SUM(CASE WHEN is_orphan = 1 THEN 1 ELSE 0 END)   AS orphan_returns
    FROM FACT_RETURNS
)
SELECT
    total_returns,
    matched_returns,
    orphan_returns,
    total_returns - (matched_returns + orphan_returns) AS reconciliation_diff
FROM counts;

-- 2. Verify no order line has effective_return_qty > ordered quantity
SELECT
    oi.order_id,
    oi.product_id,
    oi.quantity                   AS ordered_qty,
    SUM(ret.effective_return_qty) AS sum_effective_returned
FROM FACT_ORDER_ITEMS oi
JOIN FACT_RETURNS ret
    ON oi.order_item_id = ret.order_item_id
WHERE ret.is_orphan = 0
GROUP BY oi.order_id, oi.product_id, oi.quantity
HAVING SUM(ret.effective_return_qty) > oi.quantity;

-- 3. Top 5 overall return reasons (for Acceptance Criteria check)
SELECT
    rsn.return_reason,
    COUNT(ret.return_id)                   AS return_events,
    SUM(ret.effective_return_qty)          AS units_returned,
    ROUND(SUM(ret.clean_refund_amount), 2) AS total_refund_amount,
    ROUND(COUNT(ret.return_id) * 100.0 / SUM(COUNT(ret.return_id)) OVER (), 2) AS share_pct
FROM FACT_RETURNS ret
JOIN DIM_REASON rsn ON ret.reason_id = rsn.reason_id
WHERE ret.is_orphan = 0
GROUP BY rsn.return_reason
ORDER BY return_events DESC
FETCH FIRST 5 ROWS ONLY;

-- 4. Manual verification sample: 5 specific products across categories
SELECT
    product_id,
    product_name,
    category,
    units_sold,
    units_returned,
    return_rate_pct,
    total_refund_amount
FROM VW_PRODUCT_RETURN_RATE
WHERE product_id IN ('PROD-001', 'PROD-003', 'PROD-009', 'PROD-017', 'PROD-045')
ORDER BY product_id;

-- 5. Domain invariant check: zero rows should violate quantity or refund bounds
SELECT
    COUNT(*) AS invalid_return_rows
FROM FACT_RETURNS
WHERE clean_refund_amount < 0
   OR effective_return_qty < 0
   OR effective_return_qty > clean_return_qty
   OR (is_orphan = 1 AND effective_return_qty <> 0);
