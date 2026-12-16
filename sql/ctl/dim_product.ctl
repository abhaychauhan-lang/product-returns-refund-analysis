OPTIONS (SKIP=1, ERRORS=50, DIRECT=FALSE)
LOAD DATA
INFILE 'data/cleaned/dim_product.csv'
TRUNCATE INTO TABLE DIM_PRODUCT
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
TRAILING NULLCOLS
(
    product_id,
    product_name,
    category,
    sub_category,
    brand,
    unit_price,
    unit_cost,
    supplier_id,
    launch_date DATE "YYYY-MM-DD"
)
