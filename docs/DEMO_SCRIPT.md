# Interview demo script — Multi-table Retail CFO Copilot

## 1. Establish the architecture

Explain the path: Gemini understands the request and chooses an approved tool; the semantic catalog provides table/column/metric/join knowledge; the query planner builds parameterized SQL; Python computes metrics; Gemini explains retrieved evidence; the chart is generated from the returned rows.

Show the `AI runtime` sidebar and verify the provider/model/call count after a normal financial question. Do not claim Gemini was used if the runtime footer reports local fallback.

## 2. Show intent-specific analytics

Ask: `Why is Bengaluru Central's gross margin different from its same-format peers in October 2026?`

Explain the selected profitability tool, canonical store resolution, aggregate gross-margin formula and peer cohort. Clarify that peer differences are descriptive, not causal.

## 3. Show schema discovery

Ask: `What fact and dimension tables are available, and what does each contain?`

Explain the four fact tables and four dimensions, the registered metric catalog and approved relationships. Point out that physical schema is discovered from SQLite and enriched by the business metadata registry.

## 4. Show a dynamic multi-table query

Ask: `Compare revenue, planned revenue, gross margin and labor cost by region and product category for October 2026.`

Expected tool: `dynamic_analytics_query`.

Explain that the planner combines sales, budget and operating-expense facts at their shared month/store/product/segment grain and joins region/category dimensions. Filter values are parameterized. No model-generated SQL is executed.

## 5. Show time-series query and chart selection

Ask: `Show quarterly revenue and gross profit by region.`

Expected tool: `dynamic_analytics_query` with quarter/region dimensions. Explain that the chart specification follows the requested dimensions and actual result rows.

## 6. Show inventory at its own grain

Ask: `Show inventory value and on-hand units by store and category for October 2026.`

Expected tool: `dynamic_analytics_query` using `fact_inventory` and store/product/date dimensions.

Then ask: `Show inventory value and sales revenue in one total by customer segment.`

Expected behavior: the planner rejects the mixed-grain query instead of multiplying inventory values across customer segments.

## 7. Show data quality

Ask: `Run the warehouse data-quality and reconciliation checks.`

Expected tool: `data_quality_check`. Show row-count alignment, foreign-key integrity, grain uniqueness and staging-to-warehouse revenue reconciliation.

## 8. Show semantic clarification

Ask: `Show me the margin for S001.` The system should ask which margin measure is intended. Ask for a 5% price increase without a volume assumption; it should request the missing assumption.

## 9. Close with boundaries

State clearly: synthetic USD data; local SQLite; no SSO/RBAC/tenant isolation, immutable production audit, enterprise warehouse connection or formal Finance metric certification. Explain what must be integrated before production use.
