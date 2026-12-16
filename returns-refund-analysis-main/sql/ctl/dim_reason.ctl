OPTIONS (SKIP=1, ERRORS=50, DIRECT=FALSE)
LOAD DATA
INFILE 'data/cleaned/dim_reason.csv'
TRUNCATE INTO TABLE DIM_REASON
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
TRAILING NULLCOLS
(
    reason_id,
    return_reason,
    reason_category,
    is_controllable
)
