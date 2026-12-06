# Retail CFO Copilot — Multi-Table Semantic Analytics Edition

A local, interview-demonstration application for enterprise-style retail financial analytics. It combines Google Gemini function calling, a governed semantic catalog, schema discovery, a normalized multi-fact warehouse, safe metadata-driven SQL generation, deterministic financial calculations, data-quality checks, CFO-style explanation and query-specific visualizations.

> **Data notice:** All data is synthetic and generated deterministically. Monetary amounts are generated natively, stored and displayed in **US dollars (USD, $)**; no exchange-rate conversion is applied. This is not real company data, a financial reporting system, or an audited enterprise deployment.

## 1. What is implemented

### Conversational AI and agent orchestration

- Gemini interprets the question and selects an approved function/tool.
- Application code validates tool names and arguments, executes retrieval/calculation, and returns tool results to Gemini for the final CFO-style narrative.
- Deterministic pre-flight handles selected high-risk ambiguities and known business aliases.
- Multi-turn tool orchestration is bounded; raw model-generated SQL is never executed.
- If Gemini is not configured, supported deterministic workflows may use an explicitly labelled local fallback. Dynamic multi-table requests require Gemini; the UI must not claim Gemini was used when it was not.

### Warehouse model

The generated SQLite warehouse contains a star schema with four fact tables and four dimensions:

| Object | Grain / purpose |
|---|---|
| `fact_sales` | Month × store × product category × customer segment; revenue, COGS and units |
| `fact_budget` | Same grain; planned revenue |
| `fact_operating_expense` | Same grain; labor, rent and utilities |
| `fact_inventory` | Month × store × product category; on-hand units, inventory value and stockout days |
| `dim_store` | Store ID, name, region and format |
| `dim_product` | Product category and illustrative product attributes |
| `dim_customer_segment` | Customer-segment labels and mix |
| `dim_date` | Month, calendar year/month, quarter and demo fiscal year |

`store_financials` remains as a compatibility/staging table for the established deterministic analytics tools. The star-schema facts are materialized from that seed data. The dynamic query engine uses the normalized facts and dimensions.

### Semantic and metadata-driven query planning

- `semantic_catalog.py` inspects the live SQLite schema using SQLite catalog metadata and enriches it with approved table descriptions, column definitions, metric formulas, dimensions and join relationships.
- `query_engine.py` maps approved metric/dimension/filter keys to application-owned SQL expressions.
- The planner selects only approved tables and joins; values are parameterized. The model supplies semantic selections, never raw SQL.
- The planner supports multiple metrics, dimensions, filters, reporting-period ranges and bounded result sizes.
- Inventory has a different grain from sales/budget/expense. The planner explicitly rejects mixed-grain aggregation and customer-segment slicing for inventory instead of duplicating inventory values.
- Snapshot queries without an explicit period default to the latest complete month. A month trend groups over all available complete months.
- Dynamic visualizations are generated from the returned rows and selected dimensions/metrics.

### Approved dynamic metrics

`revenue`, `plan_revenue`, `revenue_variance`, `revenue_variance_pct`, `plan_attainment_pct`, `gross_profit`, `gross_margin_pct`, `units`, `labor`, `rent`, `utilities`, `labor_rate_pct`, `rent_rate_pct`, `utilities_rate_pct`, `operating_profit_proxy`, `inventory_value`, `on_hand_units`, `stockout_days_avg`.

### Approved dimensions

`month`, `year`, `quarter`, `region`, `store_format`, `store`, `store_id`, `category`, `customer_segment` (inventory cannot use customer segment because it is not recorded at that grain).

### Other analytics workflows

- Store profitability and monthly gross-margin trend.
- Revenue-versus-plan analysis and variance contributors.
- Cost screening against same-format peer medians, excluding the evaluated store.
- Store/peer comparisons.
- Price/volume sensitivity scenarios with explicit assumptions.
- Store directory and schema discovery.
- Data-quality checks for row counts, foreign keys, grain uniqueness, monetary validity and staging-to-warehouse revenue reconciliation.

## 2. Repository structure

```text
retail_cfo_ai_prototype/
├── agent.py                 # Gemini orchestration, function registry and validation
├── verify_runtime.py        # Local and optional live Gemini end-to-end verification
├── semantic.py              # Conservative semantic pre-flight and store aliases
├── semantic_catalog.py      # Runtime schema discovery and governed metadata
├── query_engine.py          # Safe multi-table query planner and executor
├── data_quality.py          # Warehouse integrity and reconciliation checks
├── analytics.py             # Deterministic CFO analytics and chart payloads
├── db.py                    # Synthetic data generator and normalized warehouse
├── app.py                   # Streamlit user interface and dynamic chart renderer
├── ui_helpers.py            # Isolated optional-chart rendering and UI resilience
├── config.py                # Environment configuration
├── tests/
│   ├── conftest.py
│   ├── test_analytics.py
│   ├── test_app_ui.py
│   ├── test_query_engine.py
│   └── test_ui_helpers.py
├── docs/
│   ├── ARCHITECTURE.md
│   ├── DEMO_SCRIPT.md
│   └── REVIEW_FIX_MATRIX.md
├── data/.gitkeep
├── .env.example
└── requirements.txt
```

## 3. Run on macOS / Linux

### Prerequisites

- Python 3.10+ (3.11 or 3.12 recommended)
- A Google AI Studio Gemini API key for model-based interpretation and synthesis
- Internet access for Gemini API calls

### Install

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`:

```dotenv
GEMINI_API_KEY=your_google_ai_studio_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
DATABASE_PATH=data/retail_cfo.db
LOG_LEVEL=INFO
FINANCE_GROSS_MARGIN_TARGET_PCT=
COST_ANOMALY_THRESHOLD_PCT=12.5
```

The default is `gemini-3.5-flash-lite`, matching the model you selected. Confirm model access and quota in your Google AI Studio project. Never commit `.env` or expose your key in screenshots. After rotating any key that was pasted into chat, place the replacement only in your local `.env` file.

Initialize the database and star schema:

```bash
python -c "from db import init_db; init_db(); print('Retail CFO USD star-schema warehouse ready')"
```

Start the application:

```bash
streamlit run app.py
```

Open `http://localhost:8501`.

After rotating any key previously shared in a chat, put the replacement in `.env` and run the live integration check before starting your demo:

```bash
python verify_runtime.py --live-gemini
```

That check sends one real natural-language question through Gemini tool selection, the local dynamic SQL planner, and Gemini synthesis. It prints the model/status/tool counts but never prints the key.

### Windows PowerShell

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python -c "from db import init_db; init_db(); print('Retail CFO USD star-schema warehouse ready')"
streamlit run app.py
```

## 4. Run tests and data-quality checks

```bash
python -m pytest -q
python verify_runtime.py
python -c "from data_quality import run_data_quality_checks; import json; print(json.dumps(run_data_quality_checks(), indent=2))"
```

Tests use isolated temporary SQLite databases, mocked Gemini calls and a headless Streamlit contract harness; they do not require or consume Gemini API quota. The UI regression tests cover repeated and semantically equivalent questions, unique Plotly element keys, chart replay from conversation history, and retrying a transient chart-render failure without deleting its saved specification. Real Plotly figures are built for the supported standard and dynamic chart shapes. The suite does not verify live provider credentials, account access, latency or quotas. Use `python verify_runtime.py --live-gemini` after adding a newly rotated key to `.env` to run one live end-to-end Gemini tool-call and synthesis check from your own machine.

The current reviewed source passes **72 automated tests**. A local analytics matrix also exercised 987 combinations of one to three approved metrics: valid combinations executed and inventory mixed-grain combinations were rejected before SQL execution.

## 5. Interview demonstration prompts

### Standard intent-specific workflows

- `Why is Bengaluru Central's gross margin different from its same-format peers in October 2026?`
- `Show the gross margin trend for Bangalore Central over the available months.`
- `Show the South region revenue versus plan trend by category.`
- `Screen stores with elevated rent expenses in October 2026.`
- `Model a 5% price increase in Apparel with a 3.2% volume decline.`

### Schema discovery and dynamic multi-table analytics

- `What fact and dimension tables are available, and what does each contain?`
- `Compare revenue, planned revenue, gross margin and labor cost by region and product category for October 2026.`
- `Show quarterly revenue and gross profit by region.`
- `Show inventory value and on-hand units by store and category for October 2026.`
- `Which stores have the highest stockout days by product category?`
- `Run the warehouse data-quality and reconciliation checks.`

Expected behavior: Gemini selects `schema_discovery`, `dynamic_analytics_query` or `data_quality_check` as appropriate. The dynamic query plan identifies approved metrics, dimensions, filters, period and required fact tables. The application generates parameterized SQL and returns rows; Gemini explains the results. A time dimension produces a line chart; categorical dimensions produce a bar chart. Inventory requests use the inventory fact at its own grain.

### Deliberate negative / safety demonstrations

- `Show me the margin for S001.` — clarify the measure if ambiguous.
- `What is the bottom line for S001?` — do not invent net income/EBITDA.
- `Model a 5% price increase in Apparel.` — ask for expected volume impact.
- `Show inventory value and sales revenue in one total by customer segment.` — reject incompatible fact grains rather than return duplicated measures.
- Ask for an unsupported metric or dimension — reject it rather than execute arbitrary SQL.

## 6. Finance definitions and limitations

- Revenue variance = actual revenue − plan revenue.
- Gross profit = revenue − COGS.
- Gross margin = total gross profit / total revenue; never average percentages across stores to obtain a consolidated margin.
- Operating-profit proxy = gross profit − labor − rent − utilities only. It is not statutory operating income, EBIT, EBITDA or net income.
- Cost anomaly = configured cost-to-revenue threshold compared with same-format peers, excluding the evaluated store. It is a screening signal, not proof of cause.
- Price scenario assumes constant unit COGS and mix; it is sensitivity analysis, not a forecast or recommendation.
- Inventory values, stockout days and financial data are synthetic, generated for architecture demonstration.
- Currency is USD throughout the demo. There is no multi-currency/FX conversion service or currency master.
- Demo periods are January–November 2026; December is omitted as incomplete.

## 7. Security and production boundary

Implemented locally: allowlisted tools, strict top-level tool argument schemas, application-side validation, parameterized SQL, fixed metadata expressions, bounded row limits, no arbitrary model-authored SQL, safe database initialization guard, synthetic-data isolation in tests, and read-only analytics.

Not implemented as production enterprise controls: SSO/OIDC, real user/tenant/row-level authorization, secrets manager, warehouse-native access policies, immutable centralized audit retention, production lineage/freshness SLAs, Finance-approved metric governance, privacy review, model threat testing, OpenTelemetry deployment, HA/DR, and production release controls. These require the target enterprise environment and should not be claimed as delivered by this local ZIP.

The evidence fingerprints in the existing analytics functions are identifiers for returned payloads, not immutable audit logs or source-system lineage. The demo's fiscal-year field is a simple calendar-year placeholder, not a Finance-approved fiscal calendar.

## 8. Troubleshooting: answer appears together with a generic request error

The Streamlit interface and Gemini orchestration have separate error paths. Every assistant message receives a stable message ID, and each Plotly chart receives a unique key derived from that message ID and its chart index. This prevents duplicate-element collisions when identical chart specifications appear in repeated or semantically equivalent questions. The full chart specification is retained in session history; a transient render failure is retried automatically on the next app rerun, and its warning is shown only once until a render succeeds. An unexpected agent/preflight exception is returned as a structured error with a reference ID and a matching server-log entry. Missing Gemini credentials are shown as a configuration warning, not an application error; only recognized workflows are available through the labelled local fallback.

Start Streamlit from a terminal so you can inspect the full Python traceback:

```bash
streamlit run app.py
```

If a chart-specific warning persists after a rerun, copy the first traceback printed in that terminal. The app retains the underlying chart data and will retry it automatically; the same warning is suppressed until the next successful render. If an application error appears, copy the reference ID shown in the message and the matching server traceback. Redact API keys, tokens, and other secrets before sharing logs. The project does not log the Gemini API key.
