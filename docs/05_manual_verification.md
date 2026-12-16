# Manual Calculation Verification (5 Sample Products)

To independently verify that **Python (pandas)**, **Oracle SQL (`sql/04_views.sql` / SQLite parity)**, and **Power BI DAX (`DIVIDE([Units Returned], [Units Sold])`)** compute identical return rates and handle partial, repeated, and over-returns accurately, five representative SKUs across four categories were audited by hand from `data/cleaned/fact_order_items.csv` and `data/cleaned/returns_enriched.csv`.

---

## 1. Step-by-Step Hand Calculations

### 1. `PROD-001` — Classic Cotton Crewneck Tee *(Apparel & Footwear)*
- **Units Sold (sum of `quantity` across 251 order lines):**
  - `(131 × 1) + (76 × 2) + (33 × 3) + (11 × 4) = 131 + 152 + 99 + 44 = 426`
- **Units Returned (51 matched return events; 1 invalid-qty row zeroed):**
  - `(1 × 0) + (41 × 1) + (6 × 2) + (3 × 3) = 0 + 41 + 12 + 9 = 62`
- **Manual Return Rate %:**
  - `62 / 426 × 100 = 14.55399...%` → **`14.55%`**

---

### 2. `PROD-003` — Running Mesh Sneakers *(Apparel & Footwear — includes Repeated & Over-Returns)*
- **Units Sold (sum of `quantity` across 227 order lines):**
  - `(129 × 1) + (63 × 2) + (23 × 3) + (12 × 4) = 129 + 126 + 69 + 48 = 372`
- **Raw Clean Return Qty vs. Capped Effective Return Qty (85 matched events):**
  - Raw claimed return sum = `105` units.
  - **Edge Case Deductions (2 over-return rows):**
    - `ORD-000012` (ordered `3`): `RET-000007` returned `3`, then repeated `RET-001289` claimed `1` → **capped to `0`** (`-1` deduction).
    - `ORD-000183` (ordered `1`): `RET-000053` claimed `3` → **capped to `1`** (`-2` deduction).
  - **Repeated Valid Returns (preserved without double counting):**
    - `ORD-000063` (ordered `2`): `RET-000024` (`1`) + `RET-001299` (`1`) = `2` effective.
    - `ORD-000170` (ordered `2`): `RET-000050` (`1`) + `RET-001305` (`1`) = `2` effective.
  - Effective Returned Units = `105 - 1 - 2 = 102` (check distribution: `(1 × 0) + (70 × 1) + (11 × 2) + (2 × 3) + (1 × 4) = 0 + 70 + 22 + 6 + 4 = 102`).
- **Manual Return Rate %:**
  - `102 / 372 × 100 = 27.41935...%` → **`27.42%`**

---

### 3. `PROD-009` — Noise-Cancelling Wireless Earbuds *(Electronics)*
- **Units Sold (sum of `quantity` across 229 order lines):**
  - `(126 × 1) + (60 × 2) + (34 × 3) + (9 × 4) = 126 + 120 + 102 + 36 = 384`
- **Units Returned (45 matched return events):**
  - `(34 × 1) + (8 × 2) + (3 × 3) = 34 + 16 + 9 = 59`
- **Manual Return Rate %:**
  - `59 / 384 × 100 = 15.36458...%` → **`15.36%`**

---

### 4. `PROD-017` — Stainless Steel French Press *(Home & Kitchen — includes Repeated Return)*
- **Units Sold (sum of `quantity` across 250 order lines):**
  - `(142 × 1) + (66 × 2) + (32 × 3) + (10 × 4) = 142 + 132 + 96 + 40 = 410`
- **Units Returned (21 matched return events, including `ORD-000562` repeated `1 + 1 = 2 <= 2 ordered`):**
  - `(20 × 1) + (1 × 2) = 20 + 2 = 22`
- **Manual Return Rate %:**
  - `22 / 410 × 100 = 5.36585...%` → **`5.37%`**

---

### 5. `PROD-045` — Hardcover Dotted Bullet Journal *(Books & Stationery)*
- **Units Sold (sum of `quantity` across 247 order lines):**
  - `(143 × 1) + (61 × 2) + (29 × 3) + (14 × 4) = 143 + 122 + 87 + 56 = 408`
- **Units Returned (9 matched return events):**
  - `(8 × 1) + (1 × 3) = 8 + 3 = 11`
- **Manual Return Rate %:**
  - `11 / 408 × 100 = 2.69607...%` → **`2.70%`**

---

## 2. Manual vs. Python vs. SQL Reconciliation Table

| Product ID | Product | Sold | Returned | Manual % | Python % | SQL % | Match |
|---|---|---:|---:|---:|---:|---:|:---:|
| `PROD-001` | Classic Cotton Crewneck Tee | 426 | 62 | 14.55% | 14.55% | 14.55% | PASS |
| `PROD-003` | Running Mesh Sneakers | 372 | 102 | 27.42% | 27.42% | 27.42% | PASS |
| `PROD-009` | Noise-Cancelling Wireless Earbuds | 384 | 59 | 15.36% | 15.36% | 15.36% | PASS |
| `PROD-017` | Stainless Steel French Press | 410 | 22 | 5.37% | 5.37% | 5.37% | PASS |
| `PROD-045` | Hardcover Dotted Bullet Journal | 408 | 11 | 2.70% | 2.70% | 2.70% | PASS |

**Power BI DAX Parity:** `[Return Rate %] = DIVIDE([Units Returned], [Units Sold], 0)` evaluates `SUM(FACT_RETURNS[effective_return_qty])` filtered to `is_orphan = 0` divided by `SUM(FACT_ORDER_ITEMS[quantity])` over conformed `DIM_PRODUCT[product_id]`, producing the exact same ratios (`14.55%`, `27.42%`, `15.36%`, `5.37%`, `2.70%`).
