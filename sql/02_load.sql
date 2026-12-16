-- ============================================================================
-- 02_load.sql
-- Oracle Data Loading Guide & Post-Load Verification
--
-- Option A (Recommended): Run python/load_to_oracle.py using python-oracledb
--   python python/load_to_oracle.py --dsn localhost:1521/XEPDB1 --user returns_user --password <pw>
--
-- Option B: SQL*Loader (sqlldr) using the control files in sql/ctl/
--   Run from the project root directory in dependency order:
--     sqlldr userid=returns_user/<pw>@localhost:1521/XEPDB1 control=sql/ctl/dim_product.ctl log=logs/dim_product.log
--     sqlldr userid=returns_user/<pw>@localhost:1521/XEPDB1 control=sql/ctl/dim_date.ctl log=logs/dim_date.log
--     sqlldr userid=returns_user/<pw>@localhost:1521/XEPDB1 control=sql/ctl/dim_reason.ctl log=logs/dim_reason.log
--     sqlldr userid=returns_user/<pw>@localhost:1521/XEPDB1 control=sql/ctl/fact_order_items.ctl log=logs/fact_order_items.log
--     sqlldr userid=returns_user/<pw>@localhost:1521/XEPDB1 control=sql/ctl/fact_returns.ctl log=logs/fact_returns.log
-- ============================================================================

-- Refresh optimizer statistics after bulk load
BEGIN
    DBMS_STATS.GATHER_TABLE_STATS(USER, 'DIM_PRODUCT');
    DBMS_STATS.GATHER_TABLE_STATS(USER, 'DIM_DATE');
    DBMS_STATS.GATHER_TABLE_STATS(USER, 'DIM_REASON');
    DBMS_STATS.GATHER_TABLE_STATS(USER, 'FACT_ORDER_ITEMS');
    DBMS_STATS.GATHER_TABLE_STATS(USER, 'FACT_RETURNS');
END;
/

-- Quick post-load row count audit
SELECT 'DIM_PRODUCT'      AS table_name, COUNT(*) AS row_count FROM DIM_PRODUCT
UNION ALL
SELECT 'DIM_DATE'         AS table_name, COUNT(*) AS row_count FROM DIM_DATE
UNION ALL
SELECT 'DIM_REASON'       AS table_name, COUNT(*) AS row_count FROM DIM_REASON
UNION ALL
SELECT 'FACT_ORDER_ITEMS' AS table_name, COUNT(*) AS row_count FROM FACT_ORDER_ITEMS
UNION ALL
SELECT 'FACT_RETURNS'     AS table_name, COUNT(*) AS row_count FROM FACT_RETURNS;
