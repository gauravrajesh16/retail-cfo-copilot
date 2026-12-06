"""Read-only integrity and reconciliation checks for the local demo warehouse."""
from __future__ import annotations
from db import get_connection


def run_data_quality_checks() -> dict:
    conn = get_connection()
    checks = []
    try:
        expected = conn.execute("SELECT COUNT(*) FROM store_financials").fetchone()[0]
        for table in ("fact_sales", "fact_budget", "fact_operating_expense"):
            actual = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            checks.append({"check":f"{table} row-count reconciliation", "status":"PASS" if actual == expected else "FAIL",
                           "expected_rows":expected,"actual_rows":actual})
        fk_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
        checks.append({"check":"Foreign-key integrity", "status":"PASS" if not fk_errors else "FAIL", "violations":len(fk_errors)})
        duplicate_sales = conn.execute("""SELECT COUNT(*) FROM (SELECT date_key,store_key,product_key,segment_key,COUNT(*) n
            FROM fact_sales GROUP BY 1,2,3,4 HAVING n>1)""").fetchone()[0]
        checks.append({"check":"Sales grain uniqueness", "status":"PASS" if duplicate_sales == 0 else "FAIL", "duplicate_grains":duplicate_sales})
        staging_revenue = conn.execute("SELECT ROUND(SUM(revenue),2) FROM store_financials").fetchone()[0] or 0
        warehouse_revenue = conn.execute("SELECT ROUND(SUM(revenue_usd),2) FROM fact_sales").fetchone()[0] or 0
        delta = round(abs(staging_revenue-warehouse_revenue),2)
        checks.append({"check":"Staging-to-warehouse revenue reconciliation", "status":"PASS" if delta <= 0.05 else "FAIL",
                       "staging_usd":staging_revenue,"warehouse_usd":warehouse_revenue,"absolute_difference_usd":delta})
        invalid_money = conn.execute("""SELECT COUNT(*) FROM fact_sales WHERE revenue_usd<0 OR cogs_usd<0
            UNION ALL SELECT COUNT(*) FROM fact_budget WHERE plan_revenue_usd<0
            UNION ALL SELECT COUNT(*) FROM fact_operating_expense WHERE labor_usd<0 OR rent_usd<0 OR utilities_usd<0""").fetchall()
        invalid_count = sum(r[0] for r in invalid_money)
        checks.append({"check":"Non-negative monetary facts", "status":"PASS" if invalid_count == 0 else "FAIL", "invalid_rows":invalid_count})
        inventory_rows = conn.execute("SELECT COUNT(*) FROM fact_inventory").fetchone()[0]
        checks.append({"check":"Inventory fact populated", "status":"PASS" if inventory_rows > 0 else "FAIL", "rows":inventory_rows})
    finally:
        conn.close()
    return {"overall_status":"PASS" if all(c["status"] == "PASS" for c in checks) else "FAIL",
            "checks_passed":sum(c["status"] == "PASS" for c in checks),"checks_total":len(checks),
            "checks":checks,"currency":"USD","scope":"Local synthetic demonstration warehouse; not an external source audit."}
