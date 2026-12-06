# Architecture — Retail CFO Copilot

## Request lifecycle

1. Streamlit receives the natural-language question and conversation history.
2. Semantic pre-flight resolves high-confidence store aliases, periods and selected ambiguity cases. Non-standard multi-metric, inventory and schema requests are left for Gemini tool selection.
3. Gemini receives the runtime data catalog and allowlisted function definitions.
4. Gemini selects an intent-specific analytics tool, `schema_discovery`, `data_quality_check`, or `dynamic_analytics_query`.
5. Application-side validation rejects unknown tools, unsupported arguments, invalid enumerations, invalid numeric ranges and unsafe query dimensions/filters.
6. For dynamic analytics, the metadata registry maps semantic metric/dimension keys to application-owned SQL expressions and approved join paths. The query planner builds parameterized SQL. Model-provided SQL is never accepted.
7. SQLite executes read-only SELECT statements over the normalized demo warehouse. Python returns result rows, a normalized query plan, evidence metadata and a visualization specification.
8. Tool results are returned to Gemini for the CFO explanation. The UI persists the answer and chart specification before rendering. Each chart receives a stable, unique Streamlit key derived from its assistant-message ID and chart index, so identical chart payloads in repeated or semantically equivalent questions do not collide. A failed chart remains in session history and is retried on the next Streamlit rerun; the warning is emitted once until rendering succeeds. Unexpected preflight/agent exceptions are converted to a structured response with a request reference.

## Warehouse model and grain

- `fact_sales`: month × store × product category × customer segment.
- `fact_budget`: same grain as sales.
- `fact_operating_expense`: same grain as sales.
- `fact_inventory`: month × store × product category (no customer segment).
- Dimensions: `dim_store`, `dim_product`, `dim_customer_segment`, `dim_date`.

The grain distinction is a core correctness constraint. Joining inventory directly to customer-segment sales and summing inventory would duplicate stock values. The planner refuses inventory combinations with any sales, budget or operating-expense metric, and disallows customer-segment inventory slices before SQL generation.

## Semantic catalog

`semantic_catalog.py` defines:
- table and column descriptions;
- metric formulas, source fact tables and output formats;
- dimension expressions and types;
- approved join paths and cardinality notes;
- semantic aliases for common business terms.

Runtime schema discovery uses SQLite catalog metadata (`sqlite_master` and `PRAGMA table_info`) and enriches the discovered physical schema with governed metadata. This is metadata-assisted schema discovery for the declared local SQLite model, not unrestricted discovery of arbitrary enterprise databases.

## Query planner contract

`query_engine.py` accepts approved metric keys, dimensions, filters, month bounds and a bounded result limit. It:
- validates all semantic keys and filter values;
- selects the fact table(s) required by the metric definitions;
- adds only preapproved dimension/fact joins;
- rejects unsupported grain combinations;
- parameterizes all filter values;
- never accepts SQL text from the model;
- defaults a non-time-series snapshot to the latest complete month;
- returns a query plan with required tables, grain, dimensions, metrics and join paths.

## Reliability and governance boundaries

Implemented in this local demo: bounded Gemini tool rounds, allowlisted function registry, application-side validation, parameterized generated SQL, safe reset guard, synthetic data, reconciliation checks, automated tests, structured agent error responses, message-scoped unique chart keys, persistent chart specifications and retry-on-rerun chart fault handling.

Requires enterprise integration: SSO/OIDC, tenant and row-level authorization, managed secrets, warehouse policies, immutable audit storage, source lineage/freshness, Finance-approved fiscal calendar and metric definitions, privacy review, centralized telemetry, deployment SLOs, HA/DR and security testing.


## Gemini runtime verification

The default model setting is `gemini-3.5-flash-lite`. The OpenAI-compatible Gemini endpoint is configured through `GEMINI_BASE_URL`; the agent performs bounded tool selection, validated local execution and a final synthesis call. A successful result requires at least one successful approved analytics tool for any financial-data question. A failed tool result cannot be converted into an unsupported model-only financial answer. If tool execution succeeded but the final narrative call fails, the UI keeps the verified result and presents a clearly labelled deterministic evidence summary.

Run `python verify_runtime.py` for local warehouse, multi-fact, mixed-grain and automated-test checks. Run `python verify_runtime.py --live-gemini` with a valid key stored only in `.env` to test a real Gemini tool-call and synthesis round trip.
