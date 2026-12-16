-- ============================================================================
-- 01_ddl.sql
-- Oracle SQL Star Schema DDL for Product Returns & Refund Analysis
-- Compatible with Oracle 12c / 19c / 21c XE
-- ============================================================================

-- Idempotent cleanup in reverse FK dependency order
BEGIN
    FOR t IN (
        SELECT table_name
        FROM user_tables
        WHERE table_name IN (
            'FACT_RETURNS',
            'FACT_ORDER_ITEMS',
            'DIM_REASON',
            'DIM_DATE',
            'DIM_PRODUCT'
        )
    ) LOOP
        EXECUTE IMMEDIATE 'DROP TABLE ' || t.table_name || ' CASCADE CONSTRAINTS PURGE';
    END LOOP;
END;
/

-- ----------------------------------------------------------------------------
-- 1. DIM_PRODUCT
-- ----------------------------------------------------------------------------
CREATE TABLE DIM_PRODUCT (
    product_id      VARCHAR2(20)    NOT NULL,
    product_name    VARCHAR2(120)   NOT NULL,
    category        VARCHAR2(60)    NOT NULL,
    sub_category    VARCHAR2(60),
    brand           VARCHAR2(60),
    unit_price      NUMBER(10, 2)   NOT NULL,
    unit_cost       NUMBER(10, 2)   NOT NULL,
    supplier_id     VARCHAR2(20),
    launch_date     DATE,
    CONSTRAINT pk_dim_product PRIMARY KEY (product_id),
    CONSTRAINT chk_prod_price CHECK (unit_price >= 0),
    CONSTRAINT chk_prod_cost  CHECK (unit_cost >= 0)
);

-- ----------------------------------------------------------------------------
-- 2. DIM_DATE
-- ----------------------------------------------------------------------------
CREATE TABLE DIM_DATE (
    date_key        NUMBER(8)       NOT NULL,
    full_date       DATE            NOT NULL,
    year            NUMBER(4)       NOT NULL,
    quarter         NUMBER(1)       NOT NULL,
    month_num       NUMBER(2)       NOT NULL,
    month_name      VARCHAR2(10)    NOT NULL,
    year_month      CHAR(7)         NOT NULL,
    day_of_month    NUMBER(2)       NOT NULL,
    day_of_week     VARCHAR2(10)    NOT NULL,
    is_weekend      NUMBER(1)       DEFAULT 0 NOT NULL,
    CONSTRAINT pk_dim_date PRIMARY KEY (date_key),
    CONSTRAINT uq_dim_date_full UNIQUE (full_date),
    CONSTRAINT chk_dim_date_qtr CHECK (quarter BETWEEN 1 AND 4),
    CONSTRAINT chk_dim_date_mon CHECK (month_num BETWEEN 1 AND 12),
    CONSTRAINT chk_dim_date_wkd CHECK (is_weekend IN (0, 1))
);

-- ----------------------------------------------------------------------------
-- 3. DIM_REASON
-- ----------------------------------------------------------------------------
CREATE TABLE DIM_REASON (
    reason_id       VARCHAR2(10)    NOT NULL,
    return_reason   VARCHAR2(50)    NOT NULL,
    reason_category VARCHAR2(40)    NOT NULL,
    is_controllable NUMBER(1)       DEFAULT 1 NOT NULL,
    CONSTRAINT pk_dim_reason PRIMARY KEY (reason_id),
    CONSTRAINT uq_dim_reason_name UNIQUE (return_reason),
    CONSTRAINT chk_reason_ctrl CHECK (is_controllable IN (0, 1))
);

-- ----------------------------------------------------------------------------
-- 4. FACT_ORDER_ITEMS (Grain: 1 row per order line / unique order_id+product_id)
-- ----------------------------------------------------------------------------
CREATE TABLE FACT_ORDER_ITEMS (
    order_item_id   VARCHAR2(20)    NOT NULL,
    order_id        VARCHAR2(20)    NOT NULL,
    customer_id     VARCHAR2(20)    NOT NULL,
    product_id      VARCHAR2(20)    NOT NULL,
    order_date_key  NUMBER(8)       NOT NULL,
    channel         VARCHAR2(30)    NOT NULL,
    region          VARCHAR2(20)    NOT NULL,
    payment_method  VARCHAR2(40),
    quantity        NUMBER(6)       NOT NULL,
    unit_price      NUMBER(10, 2)   NOT NULL,
    discount_pct    NUMBER(5, 4)    DEFAULT 0 NOT NULL,
    line_total      NUMBER(12, 2)   NOT NULL,
    CONSTRAINT pk_fact_order_items PRIMARY KEY (order_item_id),
    CONSTRAINT uq_oi_order_product UNIQUE (order_id, product_id),
    CONSTRAINT fk_oi_product FOREIGN KEY (product_id)     REFERENCES DIM_PRODUCT (product_id),
    CONSTRAINT fk_oi_date    FOREIGN KEY (order_date_key) REFERENCES DIM_DATE (date_key),
    CONSTRAINT chk_oi_qty    CHECK (quantity > 0),
    CONSTRAINT chk_oi_price  CHECK (unit_price >= 0),
    CONSTRAINT chk_oi_disc   CHECK (discount_pct BETWEEN 0 AND 1),
    CONSTRAINT chk_oi_total  CHECK (line_total >= 0)
);

-- ----------------------------------------------------------------------------
-- 5. FACT_RETURNS (Grain: 1 row per deduplicated return transaction)
-- Note: order_item_id is NULLABLE so orphan returns can be stored and queried
--       via LEFT JOIN without violating referential integrity.
-- ----------------------------------------------------------------------------
CREATE TABLE FACT_RETURNS (
    return_id            VARCHAR2(20)   NOT NULL,
    order_id             VARCHAR2(20)   NOT NULL,
    order_item_id        VARCHAR2(20)   NULL,
    product_id           VARCHAR2(20)   NOT NULL,
    return_date_key      NUMBER(8)      NOT NULL,
    reason_id            VARCHAR2(10)   NOT NULL,
    raw_return_qty       NUMBER(8, 2),
    clean_return_qty     NUMBER(6)      NOT NULL,
    effective_return_qty NUMBER(6)      NOT NULL,
    raw_refund_amount    NUMBER(12, 2),
    clean_refund_amount  NUMBER(12, 2)  NOT NULL,
    refund_status        VARCHAR2(20)   NOT NULL,
    is_orphan            NUMBER(1)      DEFAULT 0 NOT NULL,
    orphan_type          VARCHAR2(30)   NOT NULL,
    is_partial_return    NUMBER(1)      DEFAULT 0 NOT NULL,
    is_repeated_return   NUMBER(1)      DEFAULT 0 NOT NULL,
    is_over_return       NUMBER(1)      DEFAULT 0 NOT NULL,
    dq_flag              VARCHAR2(200)  NOT NULL,
    CONSTRAINT pk_fact_returns PRIMARY KEY (return_id),
    CONSTRAINT fk_ret_oi      FOREIGN KEY (order_item_id)   REFERENCES FACT_ORDER_ITEMS (order_item_id),
    CONSTRAINT fk_ret_product FOREIGN KEY (product_id)      REFERENCES DIM_PRODUCT (product_id),
    CONSTRAINT fk_ret_date    FOREIGN KEY (return_date_key) REFERENCES DIM_DATE (date_key),
    CONSTRAINT fk_ret_reason  FOREIGN KEY (reason_id)       REFERENCES DIM_REASON (reason_id),
    CONSTRAINT chk_ret_cqty   CHECK (clean_return_qty >= 0),
    CONSTRAINT chk_ret_eqty   CHECK (effective_return_qty >= 0),
    CONSTRAINT chk_ret_camt   CHECK (clean_refund_amount >= 0),
    CONSTRAINT chk_ret_orphan CHECK (is_orphan IN (0, 1)),
    CONSTRAINT chk_ret_part   CHECK (is_partial_return IN (0, 1)),
    CONSTRAINT chk_ret_rep    CHECK (is_repeated_return IN (0, 1)),
    CONSTRAINT chk_ret_over   CHECK (is_over_return IN (0, 1))
);

-- ----------------------------------------------------------------------------
-- Indexes for analytical query & join performance
-- ----------------------------------------------------------------------------
CREATE INDEX idx_oi_product      ON FACT_ORDER_ITEMS (product_id);
CREATE INDEX idx_oi_order_date   ON FACT_ORDER_ITEMS (order_date_key);
CREATE INDEX idx_oi_channel_reg  ON FACT_ORDER_ITEMS (channel, region);

CREATE INDEX idx_ret_product     ON FACT_RETURNS (product_id);
CREATE INDEX idx_ret_date        ON FACT_RETURNS (return_date_key);
CREATE INDEX idx_ret_reason      ON FACT_RETURNS (reason_id);
CREATE INDEX idx_ret_order_item  ON FACT_RETURNS (order_item_id);
CREATE INDEX idx_ret_order_prod  ON FACT_RETURNS (order_id, product_id);
CREATE INDEX idx_ret_orphan_flag ON FACT_RETURNS (is_orphan);
