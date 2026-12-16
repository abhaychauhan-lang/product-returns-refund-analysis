OPTIONS (SKIP=1, ERRORS=50, DIRECT=FALSE)
LOAD DATA
INFILE 'data/cleaned/fact_order_items.csv'
TRUNCATE INTO TABLE FACT_ORDER_ITEMS
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
TRAILING NULLCOLS
(
    order_item_id,
    order_id,
    customer_id,
    product_id,
    order_date_key,
    channel,
    region,
    payment_method,
    quantity,
    unit_price,
    discount_pct,
    line_total
)
