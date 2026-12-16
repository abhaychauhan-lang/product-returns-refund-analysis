# Product Returns & Refund Analysis (Retail & E-Commerce)

An end-to-end, industry-grade analytics and data engineering portfolio project using **Python (pandas)**, **Oracle SQL (Star Schema)**, and **Power BI (DAX)**.

---

## Project Overview

Product returns erode retail margins through direct refund payouts, reverse logistics, and inventory write-downs. On a realistic 2-year dataset (**5,000 orders · 11,471 order lines · 19,094 units sold · ₹16,69,73,998.65 gross revenue**), this project builds an auditable ETL pipeline, relational Star Schema warehouse, automated test suite, and Power BI reporting layer to uncover return drivers and close reconciliation leaks.

### Headline Findings
- **Overall Unit Return Rate:** **9.09%** (`1,735` effective units returned / `19,094` sold) across **1,329** matched return events (**₹1,78,33,780.26** refunded; **10.68%** of gross revenue).
- **Volume vs. Value Concentration:** **Apparel & Footwear** leads return rate at **17.18%** (driven by `Size/Fit`), while **Electronics** drives **48.4% of total refund value (₹86,26,874.24)** (driven by `Defective` and `Not as Described`).
- **Top Risk SKU:** *Running Mesh Sneakers (`PROD-003`)* hits a **27.42%** return rate; *HD Webcam with Ring Light (`PROD-014`)* leads refund leakage at **₹23,38,878.35**.
- **Edge-Case & Fraud Control:** Deduplicated **18** duplicate rows, quarantined **34 orphan returns** (**₹3,50,468.60** exposure), and capped **16 over-return rows** without double-counting repeated returns.

---

## Tech Stack
- **Python 3.x:** `pandas`, `numpy`, `matplotlib`, `seaborn`, `pytest`, `sqlite3`, `oracledb`
- **Oracle SQL (12c / 19c / 21c XE):** Star Schema DDL (`PK`, `FK`, `CHECK`, indexes), SQL*Loader `.ctl` files, CTEs, Window Functions (`RANK`, `ROW_NUMBER`, `DENSE_RANK`, `LAG`), analytical views
- **Power BI:** Conformed Star Schema model, DAX time-intelligence & KPI measures, Category → Product drill-down guide

---

## Folder Structure

```text
returns-refund-analysis/
├── README.md
├── requirements.txt
├── .gitignore
├── docs/
│   ├── 01_problem_statement_kpis.md
│   ├── 02_er_star_schema.md
│   ├── er_diagram.png
│   ├── 03_data_quality_report.md
│   ├── 04_insights_summary.md
│   ├── 05_manual_verification.md
│   └── demo_script.md
├── data/
│   ├── raw/                        # orders.csv, order_items.csv, products.csv, returns.csv
│   └── cleaned/                    # Star schema CSVs, orphan_returns.csv, returns_enriched.csv
├── python/
│   ├── generate_data.py            # Synthetic data generator (seed=42) + edge cases
│   ├── clean_and_merge.py          # Cleaning, reconciliation, capping, Star Schema export
│   ├── data_quality_checks.py      # Automated DQ assertions + markdown report generator
│   ├── load_to_oracle.py           # python-oracledb loader & SQLite cross-validator
│   ├── tests/test_returns.py       # pytest suite for all edge cases & invariants
│   └── notebook_returns_analysis.ipynb
├── sql/
│   ├── 01_ddl.sql                  # Oracle Star Schema DDL
│   ├── 02_load.sql                 # SQL*Loader instructions & stats refresh
│   ├── ctl/                        # SQL*Loader .ctl control files
│   ├── 03_queries_return_rate.sql  # Return rate, top 5, window functions, orphans
│   ├── 04_views.sql                # 4 reporting views
│   └── 05_validation_queries.sql   # Reconciliation & manual-verification SQL
└── powerbi/
    ├── dax_measures.md
    ├── dashboard_build_guide.md
    └── powerbi_data/               # Export-ready tables & pre-aggregated views
```

---

## Setup & How to Run

### 1. Environment Setup
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Generate, Clean & Validate Data (Python)
```bash
python python/generate_data.py
python python/clean_and_merge.py
python python/data_quality_checks.py
```

### 3. Run Automated Tests (`pytest`)
```bash
pytest -v python/tests/test_returns.py
```

### 4. SQL Cross-Validation (Offline SQLite or Live Oracle DB)
```bash
# Offline SQLite Star Schema parity verification (no Oracle server needed):
python python/load_to_oracle.py --mode sqlite

# Live Oracle Database (after creating user/schema):
python python/load_to_oracle.py --mode oracle --dsn localhost:1521/XEPDB1 --user returns_user --password <your_password>
```
Or execute `sql/01_ddl.sql`, load via `sqlldr` using `sql/ctl/*.ctl`, then run `sql/04_views.sql`, `sql/03_queries_return_rate.sql`, and `sql/05_validation_queries.sql`.

### 5. Launch Interactive Web Dashboard (FastAPI)
```bash
python webapp/app.py
# Or on Windows double-click: run_dashboard.bat
```
Open **http://127.0.0.1:8000** in your browser for interactive Category/Reason/Channel/Month slicers, Category → Product drill-down, SVG monthly trend charts, Product Risk Explorer, and the Data Quality & Orphan Audit tab.

### 6. Build Power BI Dashboard
Follow [`powerbi/dashboard_build_guide.md`](powerbi/dashboard_build_guide.md) using the CSVs in `powerbi/powerbi_data/` and DAX measures in [`powerbi/dax_measures.md`](powerbi/dax_measures.md).

---

## Dashboard Previews *(Add Screenshots After Building `.pbix`)*
> Replace placeholders below with exported screenshots from Power BI Desktop:
> - `![Executive Return KPIs](docs/screenshots/page1_executive_kpis.png)`
> - `![Orphan & Product Risk Audit](docs/screenshots/page2_orphan_audit.png)`

---

## Key Documentation
- [Problem Statement & KPI Definitions](docs/01_problem_statement_kpis.md)
- [ER & Star Schema Architecture](docs/02_er_star_schema.md)
- [Data Quality Report](docs/03_data_quality_report.md)
- [Business Insights & Recommendations](docs/04_insights_summary.md)
- [Manual Calculation Verification (5 Products)](docs/05_manual_verification.md)
- [3–5 Min Demo Walkthrough Script](docs/demo_script.md)
