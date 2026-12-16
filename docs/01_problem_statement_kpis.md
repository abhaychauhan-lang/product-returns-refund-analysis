# Problem Statement & KPI Definitions

## 1. Business Problem Statement

An omnichannel retail and e-commerce business processing **5,000 orders (19,094 units, ₹16,69,73,998.65 gross revenue)** over 2024–2025 is experiencing margin erosion from product returns and refund leakage. Specifically, leadership lacks visibility into:

1. **Which categories and SKUs** drive disproportionate return volume vs. total refund dollars.
2. **Root causes** (e.g., sizing issues, product defects, listing inaccuracies, transit damage) that are controllable vs. customer preference.
3. **Channel & seasonal spikes** (holiday Q4 vs. Q1 post-holiday return wave).
4. **Data-quality & reconciliation gaps**, including **orphan returns** (refunds issued without a matching order or order-product line), **repeated returns**, and **over-returns** where claimed return quantity exceeds ordered quantity.

## 2. Analytical Objectives

- Build an auditable **Python (pandas)** cleaning & reconciliation pipeline that resolves duplicates, mixed dates, messy reason text, nulls, negative refunds, repeated returns, and over-returns.
- Model the clean dataset as an **Oracle SQL Star Schema** (`DIM_PRODUCT`, `DIM_DATE`, `DIM_REASON`, `FACT_ORDER_ITEMS`, `FACT_RETURNS`) with analytical views.
- Deliver a **Power BI** semantic model (DAX measures + interactive dashboard guide) with 100% numeric parity across Python, SQL, and DAX.

---

## 3. KPI Definitions (Formula, Grain & Business Meaning)

| KPI Name | Formula | Grain | Business Meaning & Edge-Case Rule |
|---|---|---|---|
| **Total Orders** | `COUNT(DISTINCT order_id)` | Order | Total fulfilled orders in the selected period/slice. |
| **Units Sold** | `SUM(FACT_ORDER_ITEMS.quantity)` | Order Line | Total item units shipped to customers (`19,094` overall). |
| **Units Returned (Effective)** | `SUM(FACT_RETURNS.effective_return_qty)` where `is_orphan = 0` | Order Line (capped) | Net valid units returned. Cumulative returns per `(order_id, product_id)` are capped at `ordered_qty` so repeated/over-returns cannot inflate rate > 100%. |
| **Return Rate %** | `(Units Returned / Units Sold) * 100` | Product / Category / Month | Core operational quality & merchandising KPI (`9.09%` overall). |
| **Total Refund Amount** | `SUM(FACT_RETURNS.clean_refund_amount)` where `is_orphan = 0` | Return Transaction | Total INR value refunded on matched orders (`₹1,78,33,780.26`). Negative/null raw refunds are cleaned/imputed. |
| **Avg Refund** | `Total Refund Amount / Return Events` | Return Event | Average INR payout per matched return transaction (`₹13,418.95`). |
| **Refund % of Revenue** | `(Total Refund Amount / Gross Revenue) * 100` | Product / Category | Financial revenue leakage (`10.68%` overall). |
| **Return Rate MoM %** | `(Rate_t - Rate_{t-1}) / Rate_{t-1} * 100` | Month (`year_month`) | Month-over-month directional shift in return propensity (computed with `LAG` in SQL and `DATEADD` in DAX). |
| **Orphan Returns Count** | `COUNT(return_id)` where `is_orphan = 1` | Return Transaction | Returns with no matching `(order_id, product_id)` in `order_items` (`34` rows, `₹3,50,468.60` exposure). Quarantined for audit. |
| **Top Return Reason** | Mode of `DIM_REASON.return_reason` by `Return Events` | Reason / Category | Primary root cause driving return frequency (`Size/Fit` overall at `22.42%`). |
