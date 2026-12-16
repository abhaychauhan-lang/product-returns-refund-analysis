# Power BI DAX Measures — Product Returns & Refund Analysis

All measures assume the Star Schema tables from `powerbi/powerbi_data/` are loaded with conformed dimension relationships:
- `DIM_PRODUCT[product_id]` → `FACT_ORDER_ITEMS[product_id]` (1:*, active)
- `DIM_PRODUCT[product_id]` → `FACT_RETURNS[product_id]` (1:*, active)
- `DIM_DATE[date_key]` → `FACT_ORDER_ITEMS[order_date_key]` (1:*, active)
- `DIM_DATE[date_key]` → `FACT_RETURNS[return_date_key]` (1:*, active)
- `DIM_REASON[reason_id]` → `FACT_RETURNS[reason_id]` (1:*, active)

> **Important Modeling Note:** Keep any relationship between `FACT_ORDER_ITEMS` and `FACT_RETURNS` **inactive** (or omitted) to avoid ambiguous filter paths when `DIM_PRODUCT` and `DIM_DATE` filter both fact tables simultaneously.

---

## Core Sales & Return Volume Measures

```dax
Total Orders =
DISTINCTCOUNT ( FACT_ORDER_ITEMS[order_id] )
```

```dax
Units Sold =
SUM ( FACT_ORDER_ITEMS[quantity] )
```

```dax
Gross Revenue =
SUM ( FACT_ORDER_ITEMS[line_total] )
```

```dax
Units Returned =
CALCULATE (
    SUM ( FACT_RETURNS[effective_return_qty] ),
    FACT_RETURNS[is_orphan] = 0
)
```

```dax
Return Events =
CALCULATE (
    COUNTROWS ( FACT_RETURNS ),
    FACT_RETURNS[is_orphan] = 0
)
```

---

## Return Rate & Financial Impact Measures

```dax
Return Rate % =
DIVIDE ( [Units Returned], [Units Sold], 0 )
```
*(Format as Percentage with 2 decimal places, e.g. `9.09%`. Matches Python & Oracle SQL `units_returned / units_sold`.)*

```dax
Total Refund Amount =
CALCULATE (
    SUM ( FACT_RETURNS[clean_refund_amount] ),
    FACT_RETURNS[is_orphan] = 0
)
```
*(Format as Indian Rupee `₹#,##0.00`.)*

```dax
Avg Refund =
DIVIDE ( [Total Refund Amount], [Return Events], 0 )
```
*(Format as Indian Rupee `₹#,##0.00`.)*

```dax
Refund % of Revenue =
DIVIDE ( [Total Refund Amount], [Gross Revenue], 0 )
```

---

## Time Intelligence (Month-over-Month)

```dax
Return Rate Prev Month =
CALCULATE (
    [Return Rate %],
    DATEADD ( DIM_DATE[full_date], -1, MONTH )
)
```

```dax
Return Rate MoM % =
VAR CurrentRate = [Return Rate %]
VAR PrevRate    = [Return Rate Prev Month]
RETURN
IF (
    NOT ISBLANK ( PrevRate ) && PrevRate > 0,
    DIVIDE ( CurrentRate - PrevRate, PrevRate ),
    BLANK ()
)
```
*(Note: Measures relative MoM % change in Return Rate. For percentage-point delta, use `CurrentRate - PrevRate`.)*

```dax
Refund Amount MoM % =
VAR CurrentRefund = [Total Refund Amount]
VAR PrevRefund =
    CALCULATE (
        [Total Refund Amount],
        DATEADD ( DIM_DATE[full_date], -1, MONTH )
    )
RETURN
IF (
    NOT ISBLANK ( PrevRefund ) && PrevRefund > 0,
    DIVIDE ( CurrentRefund - PrevRefund, PrevRefund ),
    BLANK ()
)
```

---

## Root Cause & Data Quality Measures

```dax
Top Return Reason =
VAR ReasonTable =
    SUMMARIZE (
        FILTER ( FACT_RETURNS, FACT_RETURNS[is_orphan] = 0 ),
        DIM_REASON[return_reason],
        "Events", COUNTROWS ( FACT_RETURNS )
    )
VAR TopRow =
    TOPN ( 1, ReasonTable, [Events], DESC )
RETURN
MAXX ( TopRow, DIM_REASON[return_reason] )
```

```dax
Orphan Returns Count =
CALCULATE (
    COUNTROWS ( FACT_RETURNS ),
    FACT_RETURNS[is_orphan] = 1
)
```

```dax
Orphan Refund Exposure =
CALCULATE (
    SUM ( FACT_RETURNS[clean_refund_amount] ),
    FACT_RETURNS[is_orphan] = 1
)
```

```dax
Over-Return Rows Count =
CALCULATE (
    COUNTROWS ( FACT_RETURNS ),
    FACT_RETURNS[is_over_return] = 1
)
```
