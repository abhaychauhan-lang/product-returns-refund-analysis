OPTIONS (SKIP=1, ERRORS=50, DIRECT=FALSE)
LOAD DATA
INFILE 'data/cleaned/fact_returns.csv'
TRUNCATE INTO TABLE FACT_RETURNS
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
TRAILING NULLCOLS
(
    return_id,
    order_id,
    order_item_id NULLIF order_item_id=BLANKS,
    product_id,
    return_date_key,
    reason_id,
    raw_return_qty NULLIF raw_return_qty=BLANKS,
    clean_return_qty,
    effective_return_qty,
    raw_refund_amount NULLIF raw_refund_amount=BLANKS,
    clean_refund_amount,
    refund_status,
    is_orphan,
    orphan_type,
    is_partial_return,
    is_repeated_return,
    is_over_return,
    dq_flag CHAR(200)
)
