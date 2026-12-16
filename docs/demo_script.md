# 3–5 Minute Portfolio Demo Script

**Project:** Product Returns & Refund Analysis (Python + Oracle SQL + Power BI)  
**Target Duration:** ~4 minutes  

---

### [0:00 – 0:40] 1. Problem & Architecture Overview
- **Show:** `README.md` and `docs/er_diagram.png`.
- **Narration:**
  > "Hi, I'm [Name]. Today I'm walking through an end-to-end Retail & E-Commerce **Product Returns and Refund Analysis** project built with Python, Oracle SQL, and Power BI.
  > On ~5,000 orders and 19,094 units sold, returns are eroding over ₹1.78 Crore in revenue—about 10.7% of gross sales. Rather than treating raw return logs as clean, I designed this pipeline to catch real-world billing and data-engineering edge cases before visualizing KPIs."

### [0:40 – 1:45] 2. Python ETL, Edge Cases & Automated Tests
- **Show:** `python/clean_and_merge.py`, `docs/03_data_quality_report.md`, and terminal output of `pytest`.
- **Narration:**
  > "Raw returns had 1,381 rows with deliberate anomalies: 18 exact duplicates, 34 orphan returns with no matching order or order-product line, partial returns, repeated returns for the same order item, 16 over-return claims exceeding ordered quantity, plus negative/null refunds and mixed date formats.
  > In `clean_and_merge.py`, I deduplicated, parsed mixed dates, standardized return reasons, quarantined the 34 orphan rows into `orphan_returns.csv`, and capped cumulative returned quantities at ordered quantity so repeated returns never double-count or push return rates past 100%. Every return row is reconciled: `1,329 matched + 34 orphan = 1,363 unique returns`. All 7 automated `pytest` edge-case tests pass."

### [1:45 – 2:45] 3. Oracle SQL Star Schema & Python-SQL Parity
- **Show:** `sql/01_ddl.sql`, `sql/03_queries_return_rate.sql`, `sql/04_views.sql`, and `python/load_to_oracle.py --mode sqlite` output.
- **Narration:**
  > "Next, I modeled the cleaned outputs as a 5-table Star Schema—`DIM_PRODUCT`, `DIM_DATE`, `DIM_REASON`, `FACT_ORDER_ITEMS`, and `FACT_RETURNS`—with a nullable `order_item_id` FK so orphan rows stay auditable via `LEFT JOIN ... WHERE order_item_id IS NULL`.
  > In `03_queries_return_rate.sql`, I used CTEs with `LEAST(SUM(...), quantity)` to cap repeated returns in SQL, `RANK()` / `ROW_NUMBER()` for top reasons per category, and `LAG()` for month-over-month refund trends. Running the cross-validation confirms 100% numeric parity between Python and SQL across all 50 products and 7 categories."

### [2:45 – 3:50] 4. Power BI Dashboard & Business Recommendations
- **Show:** `powerbi/dashboard_build_guide.md` / Power BI Desktop report + `docs/04_insights_summary.md`.
- **Narration:**
  > "In Power BI, the conformed Star Schema powers executive KPIs—**9.09%** Return Rate, **₹1.78 Cr** in refunds, **1,735** returned units, and **Size/Fit** as the top reason—plus Category-to-Product drill-down and an Orphan Audit page.
  > Two strategic takeaways stand out: first, **Apparel & Footwear** leads unit return rate at **17.18%** (led by Running Mesh Sneakers at 27.42% due to Size/Fit), while **Electronics** drives **48.4% of total refund value (₹86.27 Lakh)** due to defects and high ticket prices. Second, enforcing RMA validation against ordered quantity immediately blocks ₹3.50 Lakh in orphan exposure and prevents over-returns. Thank you!"
