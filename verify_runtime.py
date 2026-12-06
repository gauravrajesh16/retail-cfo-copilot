"""Local and optional live Gemini verification for the Retail CFO Copilot.

Usage:
  python verify_runtime.py                 # local warehouse/query/API-key configuration checks
  python verify_runtime.py --live-gemini   # one real Gemini tool-call + synthesis request

The script never prints the API key. Keep the replacement key only in the local .env file.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys


def report(label: str, ok: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if ok else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
    return ok


def run_local_checks() -> bool:
    from config import GEMINI_API_KEY, GEMINI_MODEL
    from db import init_db
    from data_quality import run_data_quality_checks
    from query_engine import QueryPlanError, execute_dynamic_query

    ok = True
    ok &= report("Gemini model configured", bool(GEMINI_MODEL), GEMINI_MODEL)
    print("[INFO] Gemini API key present in local environment — " +
          ("yes; value is not displayed" if GEMINI_API_KEY else "no; add a rotated key to .env before live verification"))

    init_db()
    quality = run_data_quality_checks()
    ok &= report("Warehouse data quality", quality["overall_status"] == "PASS",
                 f"{quality['checks_passed']}/{quality['checks_total']} checks")

    multi = execute_dynamic_query(
        metrics=["revenue", "gross_profit", "labor"],
        dimensions=["region", "category"],
        month_from="2026-10", month_to="2026-10", limit=100,
    )
    required = set(multi["query_plan"]["required_tables"])
    expected_tables = {"fact_sales", "fact_operating_expense"}
    ok &= report("Dynamic multi-fact query", expected_tables.issubset(required) and bool(multi["rows"]),
                 f"{multi['returned_rows']} rows; tables={','.join(sorted(required))}")

    rejected = False
    try:
        execute_dynamic_query(
            metrics=["inventory_value", "plan_revenue"],
            dimensions=["region"], month_from="2026-10", month_to="2026-10",
        )
    except QueryPlanError:
        rejected = True
    ok &= report("Mixed-grain inventory query rejected safely", rejected)

    tests = subprocess.run([sys.executable, "-m", "pytest", "-q"], text=True, capture_output=True)
    test_summary = (tests.stdout.strip().splitlines()[-1] if tests.stdout.strip()
                    else tests.stderr.strip().splitlines()[-1] if tests.stderr.strip() else "No pytest output")
    ok &= report("Automated test suite", tests.returncode == 0, test_summary)
    return bool(ok)


def run_live_gemini_check() -> bool:
    from config import GEMINI_API_KEY, GEMINI_MODEL
    if not GEMINI_API_KEY:
        return report("Live Gemini integration", False, "No GEMINI_API_KEY found in local .env")

    # A multi-fact natural-language question forces a real Gemini function call, local
    # parameterized SQL execution, and a second Gemini synthesis response.
    from agent import ask_cfo
    question = "Compare revenue, gross profit and labor expense by region and product category for October 2026."
    result = ask_cfo(question)
    successful_tools = [trace for trace in result.get("traces", []) if trace.get("status") == "success"]
    dynamic_tool = any(trace.get("tool") == "dynamic_analytics_query" for trace in successful_tools)
    status_ok = result.get("status") in {"success", "partial", "synthesis_fallback", "semantic_recovery"}
    ok = bool(result.get("llm_used") and successful_tools and dynamic_tool and status_ok)
    detail = (
        f"model={GEMINI_MODEL}; status={result.get('status')}; "
        f"llm_calls={result.get('llm_calls')}; successful_tools={len(successful_tools)}; "
        f"error_type={result.get('error_type', 'none')}"
    )
    report("Live Gemini + dynamic tool call + local SQL + synthesis", ok, detail)
    if not ok:
        print("The live request did not complete the full expected path. Check the server log/traceback; "
              "do not paste your API key into chat or a log-sharing site.")
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-gemini", action="store_true", help="make one real Gemini tool-calling request")
    args = parser.parse_args()
    local_ok = run_local_checks()
    live_ok = run_live_gemini_check() if args.live_gemini else True
    print("\nAll requested checks passed." if local_ok and live_ok else "\nOne or more checks failed.")
    return 0 if local_ok and live_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
