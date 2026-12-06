# Verification Report — Retail CFO Copilot

**Reviewed:** 6 December 2026  
**Model configured by default:** `gemini-3.5-flash-lite`

## Results from this review

| Area | Result |
|---|---:|
| Automated tests | 72 passed |
| Warehouse data-quality checks | 8/8 passed |
| Approved one-, two- and three-metric combinations | 987 checked |
| Query combinations executed successfully | 582 |
| Incompatible combinations rejected by validation | 405 |
| Unexpected query exceptions in that matrix | 0 |
| Dynamic multi-fact smoke query | Passed; returned rows from sales and operating-expense facts |
| Incompatible inventory/sales fact combination | Rejected before SQL execution |
| Streamlit app startup contract (headless test double) | Passed |
| Multi-metric line chart with a second grouping dimension | Passed |
| Repeated/equivalent question chart replay with unique Streamlit keys | Passed |
| Transient chart-render failure preserves spec and retries successfully on next rerun | Passed |
| Standard bar/line/donut, multi-measure and dynamic inventory chart shapes | Passed |
| Failed-tool grounding and synthesis-fallback regressions | Passed |
| Python compile check and ZIP integrity | Passed |

## Reliability changes included

- A model-only financial answer is not accepted when no approved analytics tool has succeeded.
- A failed tool trace cannot be mistaken for a successful retrieval.
- If retrieval succeeds but Gemini's final synthesis call fails, the successful evidence and chart are retained and a clearly labelled deterministic summary is displayed.
- Optional chart-rendering failures remain isolated from the answer, including when previous conversation messages are replayed.
- Plotly charts receive stable per-message keys to prevent duplicate-element collisions when repeated or semantically equivalent questions return the same chart specification.
- Chart specifications remain in session history after a failed render and are retried automatically on subsequent app reruns; warnings are deduplicated until a successful render.
- Runtime captions distinguish provider failure, retrieval failure, local fallback and synthesis fallback.
- The app and diagnostics never print the API key.

## Live-provider validation still required on the user's machine

This build environment did not have the Streamlit/OpenAI runtime packages installed and could not resolve external API hosts. A live request to Google Gemini therefore could not be performed here. The Gemini call, tool selection and synthesis paths were covered with mocked API responses, but that does not prove the user's Google project has access, quota or valid credentials.

After creating a replacement key, store it only in the local `.env` file and run:

```bash
python verify_runtime.py --live-gemini
```

The command sends one live multi-table finance question through Gemini tool selection, local validated SQL execution and Gemini synthesis. It prints model/status/tool counts, never the key. Do not paste an API key into source files, screenshots, or chat.

## Scope boundary

The app remains a local prototype backed by deterministic synthetic USD data in SQLite. It is not connected to a real retailer's ERP, general ledger, identity provider or production warehouse. Production readiness still requires SSO, authorization, centralized audit/telemetry, approved financial definitions, operational monitoring, deployment controls, security testing and user acceptance testing.
