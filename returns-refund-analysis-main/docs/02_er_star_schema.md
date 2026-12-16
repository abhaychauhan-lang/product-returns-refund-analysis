# Entity-Relationship & Star Schema Design

## 1. Architecture Overview

The warehouse follows a **Conformed Star Schema (Galaxy / Constellation pattern)** with two fact tables sharing conformed `DIM_PRODUCT` and `DIM_DATE` dimensions, plus `DIM_REASON` for return root-cause analysis.

- **`FACT_ORDER_ITEMS`** (11,471 rows): Grain = 1 row per unique `(order_id, product_id)` line item.
- **`FACT_RETURNS`** (1,363 deduplicated rows): Grain = 1 row per deduplicated return transaction. `order_item_id` is **nullable** so the **34 orphan returns** remain queryable via `LEFT JOIN ... WHERE order_item_id IS NULL` without violating foreign-key integrity.

![Star Schema ER Diagram](er_diagram.png)

---

## 2. Mermaid ER Diagram

```mermaid
erDiagram
    DIM_PRODUCT ||--o{ FACT_ORDER_ITEMS : "sold in (1:N)"
    DIM_PRODUCT ||--o{ FACT_RETURNS : "returned in (1:N)"
    DIM_DATE ||--o{ FACT_ORDER_ITEMS : "order_date_key (1:N)"
    DIM_DATE ||--o{ FACT_RETURNS : "return_date_key (1:N)"
    DIM_REASON ||--o{ FACT_RETURNS : "classified by (1:N)"
    FACT_ORDER_ITEMS |o--o{ FACT_RETURNS : "order_item_id nullable (0..1:N)"

    DIM_PRODUCT {
        varchar product_id PK
        varchar product_name
        varchar category
        varchar sub_category
        varchar brand
        number unit_price
        number unit_cost
        varchar supplier_id
        date launch_date
    }

    DIM_DATE {
        number date_key PK
        date full_date UK
        number year
        number quarter
        number month_num
        varchar month_name
        char year_month
        number day_of_month
        varchar day_of_week
        number is_weekend
    }

    DIM_REASON {
        varchar reason_id PK
        varchar return_reason UK
        varchar reason_category
        number is_controllable
    }

    FACT_ORDER_ITEMS {
        varchar order_item_id PK
        varchar order_id
        varchar customer_id
        varchar product_id FK
        number order_date_key FK
        varchar channel
        varchar region
        varchar payment_method
        number quantity
        number unit_price
        number discount_pct
        number line_total
    }

    FACT_RETURNS {
        varchar return_id PK
        varchar order_id
        varchar order_item_id FK
        varchar product_id FK
        number return_date_key FK
        varchar reason_id FK
        number raw_return_qty
        number clean_return_qty
        number effective_return_qty
        number raw_refund_amount
        number clean_refund_amount
        varchar refund_status
        number is_orphan
        varchar orphan_type
        number is_partial_return
        number is_repeated_return
        number is_over_return
        varchar dq_flag
    }
```

---

## 3. Design Decisions & Edge-Case Handling

1. **Nullable `order_item_id` FK in `FACT_RETURNS`:** Allows orphan returns (`is_orphan = 1`, `MISSING_ORDER` or `ORDER_PRODUCT_MISMATCH`) to coexist in the warehouse for audit dashboards while excluding them (`WHERE is_orphan = 0`) from matched return-rate KPIs.
2. **Unique Constraint `(order_id, product_id)` on `FACT_ORDER_ITEMS`:** Prevents many-to-many join fan-out when joining `FACT_RETURNS` to `FACT_ORDER_ITEMS`.
3. **Dual Quantity Columns (`clean_return_qty` vs. `effective_return_qty`):** Preserves the customer's claimed quantity alongside the capped effective quantity (never exceeding `FACT_ORDER_ITEMS.quantity`), preventing repeated or erroneous over-returns from inflating SKU return rates.
