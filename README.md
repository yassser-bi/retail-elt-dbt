# Retail Sales ELT Pipeline: SAP exports + online shop → Snowflake → dbt

![CI](https://github.com/yassser-bi/retail-elt-dbt/actions/workflows/ci.yml/badge.svg)

An end-to-end ELT pipeline for a common setup at German mid-sized companies: reporting has to combine **SAP ERP exports** with **online shop orders**. The pipeline loads both sources into a Snowflake warehouse, turns them into reporting tables with dbt, and checks that every reported figure matches the source records.

The data is synthetic but realistic. SAP files use SAP field names (`VBELN`, `POSNR`, `KUNNR`, `MATNR`, `NETWR`), semicolon-separated CSV, German number format (`1.234,50`) and `YYYYMMDD` dates.

## Architecture

```mermaid
flowchart LR
    A[SAP exports<br/>CSV ; German format] --> L
    B[Online shop<br/>JSON Lines] --> L
    L[Python loader<br/>SHA-256 per file<br/>PUT + COPY INTO] --> R[(Snowflake RAW<br/>append-only + lineage cols)]
    L --> AU[(RAW.LOAD_AUDIT)]
    R --> S[dbt staging<br/>typing + latest version per key]
    S --> SN[dbt snapshot<br/>customer history]
    S --> I[intermediate<br/>ERP + shop unioned]
    I --> F[fct_order_lines<br/>incremental MERGE]
    SN --> DC[dim_customer SCD2]
    S --> DP[dim_product]
    F --> RPT[fct_daily_revenue_by_channel]
    F -. reconciliation tests .-> R
```

Airflow runs it daily at 06:00 Europe/Berlin: `load → dbt source freshness → dbt build → dbt docs generate`.

## How double counting is prevented

| Situation | Example in the sample data | Where it is handled |
|---|---|---|
| **First load** | Day 1: 40 customers, 25 materials, 30 orders, 20 shop orders | Loader appends everything to RAW; dbt builds the marts from scratch |
| **Later changes** | Day 2: 8 order items re-exported with a new quantity and `AEDAT` set; 2 customers moved; 3 shop orders updated | Staging keeps the latest version per business key (`ROW_NUMBER()` over change date, load time). `fct_order_lines` is incremental and **MERGEs on `order_line_id`**, so the row is updated, not added |
| **Resent file, same bytes** | Day 3: `sap_sales_orders_20261103_resend.csv` is a copy of day 2's file | Loader computes a SHA-256 of the file content and skips any hash already in `RAW.LOAD_AUDIT`. It never reaches RAW |
| **Overlapping export** | Day 3's file repeats 5 unchanged items from day 2 | Bytes differ, so the file loads, but staging dedup + MERGE keep one row per item |
| **Customer history** | Day 2 address changes | dbt snapshot → `dim_customer` as SCD type 2 (`valid_from`, `valid_to`, `is_current`) |

## Tests

`dbt build` runs every test after the model it belongs to; a failing test stops the models downstream of it.

- **Generic tests**: `unique` + `not_null` on every key, `accepted_values` on channel and currency, `relationships` from facts to `dim_customer` and `dim_product`.
- **Reconciliation tests** (`dbt/tests/`) compare the mart with the RAW source, computed independently of the staging models:
  - `assert_erp_lines_reconcile_with_source`: per order date, ERP line count and net revenue in `fct_order_lines` equal the latest version of each SAP item in RAW.
  - `assert_shop_orders_reconcile_with_source`: per shop order, line count and net total match the latest order document.
  - `assert_no_file_loaded_twice`: no file content hash appears twice in the load audit.
- **Source freshness**: warn if a source has not been loaded for 24 h.
- **Python unit tests** (`tests/`): file routing, hashing, resend detection, SQL injection guard, and the generator's edge cases.

## Documentation

Every model and column is described in the `*.yml` files. `make docs` serves the dbt docs site with the **lineage graph**, which traces any reporting table back to the raw source table and file. Each fact row also carries `_source_file` and `_loaded_at`, so a single figure can be traced to the exact file it came from.

| Table | Grain | Content |
|---|---|---|
| `fct_order_lines` | one order line | ERP + shop order lines, quantity, net amount (EUR, excl. VAT), source lineage |
| `fct_daily_revenue_by_channel` | day × channel | orders, lines, units, net revenue, running total, share of day |
| `dim_customer` | customer version | SAP customer master with history (SCD2) |
| `dim_product` | product | SAP material master; shop SKU = SAP material number |

## Run it

Requirements: Python 3.11+, a Snowflake account (the free 30-day trial is enough).

```bash
git clone https://github.com/yassser-bi/retail-elt-dbt.git && cd retail-elt-dbt
python -m venv .venv && source .venv/bin/activate
make install
cp .env.example .env          # fill in your Snowflake account, user, password
```

1. In a Snowflake worksheet, run `ingestion/sql/01_setup_snowflake.sql`.
2. Generate the sample files: `make data`
3. Replay the days one by one to watch the incremental logic:

```bash
python -m ingestion.loader --landing data/landing/2026-11-02 && make build   # first load
python -m ingestion.loader --landing data/landing/2026-11-03 && make build   # changes
python -m ingestion.loader --landing data/landing/2026-11-04 && make build   # resend + overlap
```

The third load logs `SKIP ... already loaded` for both `_resend` files, and all reconciliation tests pass.

4. `make docs` to browse table documentation and lineage.

Optional, Airflow: `cd airflow && docker compose up`, then open http://localhost:8080 and trigger `retail_elt_daily`.

## Repository layout

```
data_generator/     synthetic SAP + shop files with changes, resends, overlaps
ingestion/          Python loader (hash check, PUT, COPY INTO, audit) + Snowflake setup SQL
dbt/
  models/staging/   typing, German number/date parsing, latest-version dedup
  models/intermediate/
  models/marts/     facts, dimensions, reporting table
  snapshots/        customer history
  tests/            reconciliation tests against RAW
  macros/           parse_sap_date, parse_german_decimal
airflow/            DAG + docker-compose for local Airflow
tests/              pytest unit tests
.github/workflows/  CI: ruff, pytest, dbt parse
```

## Stack

Python · SQL · Snowflake · dbt · Airflow · Docker · GitHub Actions
