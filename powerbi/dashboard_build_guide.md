# Power BI Dashboard Build Guide

Step-by-step guide to build the interactive **Product Returns & Refund Analysis** report in Power BI Desktop using the export-ready files in `powerbi/powerbi_data/`.

---

## 1. Data Ingestion (Power BI Desktop)

1. Open **Power BI Desktop** → **Get Data** → **Text/CSV**.
2. Load the 5 Star Schema tables from `powerbi/powerbi_data/`:
   - `dim_product.csv` → rename query to `DIM_PRODUCT`
   - `dim_date.csv` → rename query to `DIM_DATE`
   - `dim_reason.csv` → rename query to `DIM_REASON`
   - `fact_order_items.csv` → rename query to `FACT_ORDER_ITEMS`
   - `fact_returns.csv` → rename query to `FACT_RETURNS`
3. *(Optional Audit Table)* Load `orphan_returns.csv` as `ORPHAN_RETURNS` for quick drill-through inspection, or filter `FACT_RETURNS[is_orphan] = 1`.
4. Verify column types in Power Query:
   - `DIM_DATE[full_date]` → **Date** (mark `DIM_DATE` as a **Date Table** via *Table Tools → Mark as date table* using `full_date`)
   - `DIM_DATE[date_key]`, `FACT_ORDER_ITEMS[order_date_key]`, `FACT_RETURNS[return_date_key]` → **Whole Number**
   - `FACT_ORDER_ITEMS[line_total]`, `FACT_RETURNS[clean_refund_amount]` → **Fixed Decimal Number (Currency ₹ INR)**
   - `FACT_ORDER_ITEMS[quantity]`, `FACT_RETURNS[effective_return_qty]` → **Whole Number**

---

## 2. Data Model & Relationships

Configure **Single-direction (1-to-Many)** active relationships in **Model View**:

| From (1) | To (*) | Cardinality | Cross-Filter | Status |
|---|---|---|---|---|
| `DIM_PRODUCT[product_id]` | `FACT_ORDER_ITEMS[product_id]` | 1 : * | Single | Active |
| `DIM_PRODUCT[product_id]` | `FACT_RETURNS[product_id]` | 1 : * | Single | Active |
| `DIM_DATE[date_key]` | `FACT_ORDER_ITEMS[order_date_key]` | 1 : * | Single | Active |
| `DIM_DATE[date_key]` | `FACT_RETURNS[return_date_key]` | 1 : * | Single | Active |
| `DIM_REASON[reason_id]` | `FACT_RETURNS[reason_id]` | 1 : * | Single | Active |

Create a **Category → Product Drill-Down Hierarchy** on `DIM_PRODUCT`:
- Right-click `DIM_PRODUCT[category]` → **Create hierarchy** → rename to `Product Hierarchy`
- Drag `DIM_PRODUCT[sub_category]` and `DIM_PRODUCT[product_name]` into `Product Hierarchy`.

Create a dedicated `_Measures` table (**Home → Enter Data → `_Measures`**) and paste all DAX formulas from [`dax_measures.md`](dax_measures.md).

---

## 3. Report Pages & Visual Layout

### Page 1: Executive Return KPIs & Category Drivers
- **Top KPI Cards (Row 1):**
  1. `Return Rate %` (Expected baseline: **9.09%**)
  2. `Total Refund Amount` (Expected matched: **₹1,78,33,780.26**)
  3. `Units Returned` (Expected: **1,735** out of **19,094** `Units Sold`)
  4. `Top Return Reason` (Expected: **Size/Fit**)
  5. `Avg Refund` + `Orphan Returns Count` (Expected orphan count: **34**)
- **Slicers (Left/Top Panel):**
  - `DIM_PRODUCT[category]` (Dropdown / Tile slicer)
  - `DIM_REASON[return_reason]` (Dropdown slicer)
  - `DIM_DATE[full_date]` (Between date range slicer) or `DIM_DATE[year_month]`
- **Visual 1 (Left — Clustered Bar Chart):** *Return Rate % by Category & Product (Drill-Down Enabled)*
  - Y-Axis: `Product Hierarchy` (`category` → `sub_category` → `product_name`)
  - X-Axis: `[Return Rate %]`
  - Tooltips: `[Units Sold]`, `[Units Returned]`, `[Total Refund Amount]`
  - Enable the **Drill Down** arrow in the visual header so stakeholders can click e.g. `Apparel & Footwear` (17.18%) to inspect `Running Mesh Sneakers` (28.31%).
- **Visual 2 (Right — Clustered Bar Chart):** *Top 10 Products by Return Rate %*
  - Y-Axis: `DIM_PRODUCT[product_name]`
  - X-Axis: `[Return Rate %]`
  - Visual-level filter: Top N = 10 by `[Return Rate %]`
- **Visual 3 (Bottom Left — Donut Chart):** *Top 5 Return Reasons*
  - Legend: `DIM_REASON[return_reason]`
  - Values: `[Return Events]`
  - Visual-level filter: Top N = 5 by `[Return Events]` (plus `DIM_REASON[return_reason] <> "Unknown"` if desired)
- **Visual 4 (Bottom Right — Line & Clustered Column Chart):** *Monthly Return Trend*
  - X-Axis: `DIM_DATE[year_month]` (sorted by `year_month`)
  - Column Y-Axis: `[Total Refund Amount]`
  - Line Y-Axis: `[Return Rate %]`
  - Tooltip: `[Return Rate MoM %]`, `[Refund Amount MoM %]`

### Page 2: Product Risk & Data Quality / Orphan Audit
- **Matrix Visual:** `DIM_PRODUCT[category]` → `DIM_PRODUCT[product_name]` with `[Units Sold]`, `[Units Returned]`, `[Return Rate %]`, `[Total Refund Amount]`, `[Refund % of Revenue]` (conditional formatting background scale on `Return Rate %`).
- **Orphan Returns KPI Card & Audit Table:**
  - Card 1: `[Orphan Returns Count]` (**34**)
  - Card 2: `[Orphan Refund Exposure]` (**₹3,50,468.60**)
  - Table Visual (filtered to `FACT_RETURNS[is_orphan] = 1`): `return_id`, `order_id`, `product_id`, `orphan_type`, `clean_refund_amount`, `refund_status`, `dq_flag`.

---

## 4. Formatting & UX Polish
- **Theme:** Clean light corporate palette — Navy (`#1B365D`) headers, Coral/Red (`#C0392B`) for high return alerts, Slate (`#2C3E50`) for neutral metrics.
- **Conditional Formatting:** Set data bars or color gradient on `[Return Rate %]` in tables (Green < 6%, Amber 6–12%, Red > 12%).
- **Sync Slicers:** Sync `Category` and `Date` slicers across Page 1 and Page 2.
- **Cross-Check After Build:** Verify Page 1 KPIs with no slicers active match `docs/05_manual_verification.md` and `powerbi/powerbi_data/vw_category_returns.csv` exactly.
