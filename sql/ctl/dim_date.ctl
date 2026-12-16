OPTIONS (SKIP=1, ERRORS=50, DIRECT=FALSE)
LOAD DATA
INFILE 'data/cleaned/dim_date.csv'
TRUNCATE INTO TABLE DIM_DATE
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
TRAILING NULLCOLS
(
    date_key,
    full_date DATE "YYYY-MM-DD",
    year,
    quarter,
    month_num,
    month_name,
    year_month,
    day_of_month,
    day_of_week,
    is_weekend
)
