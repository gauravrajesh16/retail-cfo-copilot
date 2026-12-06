# Architecture review remediation matrix

| Review area | Implementation in this version | Remaining production work |
|---|---|---|
| Gemini usage | Gemini tool selection and post-tool synthesis; explicit local fallback label | Live provider/key/quota verification in the user's environment |
| Semantic understanding | Store aliases, clarification guards, multi-measure routing to dynamic planner | Broader business vocabulary and measured semantic evaluation against Finance-owned golden questions |
| Multiple fact/dimension tables | Four fact tables and four dimensions | Replace SQLite demo with approved enterprise warehouse/lakehouse |
| Schema discovery | Runtime SQLite table/column introspection enriched by metadata catalog | Catalog integration for warehouse-specific metadata and permissions |
| Metric definitions | Approved metric expression registry | Finance owner, approval workflow, effective dates, versioning and sign-off |
| Relationship graph | Explicit approved join registry and grain notes | Automated lineage/cardinality validation against production model |
| Dynamic SQL | Application-generated parameterized SELECT from allowlisted keys only | Warehouse-specific dialect, cost estimation, query governor and policy enforcement |
| Mixed grain | Inventory is rejected with any non-inventory fact (sales, budget or operating expense); unsupported segment inventory queries rejected before SQL execution | Broader conformed dimensions and governed aggregate strategy |
| Dynamic charts | Chart specifications generated from actual result rows; stable per-message Plotly keys prevent collisions for repeated/equivalent questions; saved chart specs are retained and retried after transient render failures | Accessibility, export, advanced multi-axis and browser-level dashboard UX testing |
| Data quality | Row-count, FK, uniqueness, nonnegative and reconciliation checks | Source freshness, completeness SLAs, independent control totals and alerting |
| Currency | Synthetic USD monetary data and `$` formatting | Currency master and governed FX conversion if multi-currency data is introduced |
| Financial calculations | Deterministic Python/SQL formulas; no model arithmetic | Finance validation of all metric definitions and reconciliation to GL/ERP |
| Security | Allowlisted tools, argument validation, parameterized SQL, no raw model SQL | SSO, RBAC/ABAC, tenant isolation, immutable audit and threat testing |
| Observability | Request IDs, evidence fingerprints and tool traces | Centralized OpenTelemetry, retention, dashboards and alerting |
| Testing | 72 automated tests including failed-tool grounding, synthesis fallback, duplicate chart replay, transient render retry, all supported Plotly chart shapes and multimetric regressions; 987-metric-combination smoke matrix; local/live runtime verification script | Live integration, load, adversarial, privacy and browser-level UAT suites |

## Honest capability statement

This is a sophisticated local architecture demonstration. It is not a certified or production-connected enterprise platform. Schema discovery is scoped to the declared SQLite demo warehouse; it does not automatically ingest arbitrary schemas. Dynamic SQL is generated from a governed metadata catalog, not from unrestricted LLM-authored SQL.
