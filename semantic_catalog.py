"""Governed metadata catalog and runtime SQLite schema discovery.

LLMs never receive permission to invent joins or arbitrary SQL. This catalog exposes
approved tables, columns, metrics, dimensions and join paths to the planner.
"""
from __future__ import annotations
import sqlite3
from typing import Any
from db import get_connection

TABLES = {
    "fact_sales": "Sales fact at month × store × product category × customer segment grain.",
    "fact_budget": "Budget fact at month × store × product category × customer segment grain.",
    "fact_operating_expense": "Operating expense fact at month × store × product category × customer segment grain.",
    "fact_inventory": "Inventory fact at month × store × product category grain; it does not have customer segment grain.",
    "dim_store": "Store attributes including canonical ID, name, region and format.",
    "dim_product": "Product category attributes and illustrative average selling price.",
    "dim_customer_segment": "Customer segment attributes.",
    "dim_date": "Calendar month, year, quarter and demo fiscal year attributes.",
}

COLUMNS = {
    "fact_sales.revenue_usd": "Recognized synthetic sales revenue in USD.",
    "fact_sales.cogs_usd": "Cost of goods sold in USD.",
    "fact_sales.units": "Units sold.",
    "fact_budget.plan_revenue_usd": "Planned revenue in USD.",
    "fact_operating_expense.labor_usd": "Allocated labor expense in USD.",
    "fact_operating_expense.rent_usd": "Allocated rent expense in USD.",
    "fact_operating_expense.utilities_usd": "Allocated utility expense in USD.",
    "fact_inventory.on_hand_units": "Synthetic month-end inventory units.",
    "fact_inventory.inventory_value_usd": "Illustrative inventory value in USD.",
    "fact_inventory.stockout_days": "Synthetic estimated stockout days in the month.",
}

METRICS = {
    "revenue": {"label":"Revenue", "expression":"SUM(s.revenue_usd)", "tables":["fact_sales"], "format":"currency"},
    "plan_revenue": {"label":"Planned revenue", "expression":"SUM(b.plan_revenue_usd)", "tables":["fact_budget"], "format":"currency"},
    "revenue_variance": {"label":"Revenue variance", "expression":"SUM(s.revenue_usd)-SUM(b.plan_revenue_usd)", "tables":["fact_sales","fact_budget"], "format":"currency"},
    "revenue_variance_pct": {"label":"Revenue variance %", "expression":"100.0*(SUM(s.revenue_usd)-SUM(b.plan_revenue_usd))/NULLIF(SUM(b.plan_revenue_usd),0)", "tables":["fact_sales","fact_budget"], "format":"percent"},
    "plan_attainment_pct": {"label":"Plan attainment %", "expression":"100.0*SUM(s.revenue_usd)/NULLIF(SUM(b.plan_revenue_usd),0)", "tables":["fact_sales","fact_budget"], "format":"percent"},
    "gross_profit": {"label":"Gross profit", "expression":"SUM(s.revenue_usd)-SUM(s.cogs_usd)", "tables":["fact_sales"], "format":"currency"},
    "gross_margin_pct": {"label":"Gross margin", "expression":"100.0*(SUM(s.revenue_usd)-SUM(s.cogs_usd))/NULLIF(SUM(s.revenue_usd),0)", "tables":["fact_sales"], "format":"percent"},
    "units": {"label":"Units sold", "expression":"SUM(s.units)", "tables":["fact_sales"], "format":"number"},
    "labor": {"label":"Labor expense", "expression":"SUM(e.labor_usd)", "tables":["fact_operating_expense"], "format":"currency"},
    "rent": {"label":"Rent expense", "expression":"SUM(e.rent_usd)", "tables":["fact_operating_expense"], "format":"currency"},
    "utilities": {"label":"Utilities expense", "expression":"SUM(e.utilities_usd)", "tables":["fact_operating_expense"], "format":"currency"},
    "labor_rate_pct": {"label":"Labor as % of revenue", "expression":"100.0*SUM(e.labor_usd)/NULLIF(SUM(s.revenue_usd),0)", "tables":["fact_operating_expense","fact_sales"], "format":"percent"},
    "rent_rate_pct": {"label":"Rent as % of revenue", "expression":"100.0*SUM(e.rent_usd)/NULLIF(SUM(s.revenue_usd),0)", "tables":["fact_operating_expense","fact_sales"], "format":"percent"},
    "utilities_rate_pct": {"label":"Utilities as % of revenue", "expression":"100.0*SUM(e.utilities_usd)/NULLIF(SUM(s.revenue_usd),0)", "tables":["fact_operating_expense","fact_sales"], "format":"percent"},
    "operating_profit_proxy": {"label":"Operating-profit proxy", "expression":"SUM(s.revenue_usd)-SUM(s.cogs_usd)-SUM(e.labor_usd)-SUM(e.rent_usd)-SUM(e.utilities_usd)", "tables":["fact_sales","fact_operating_expense"], "format":"currency"},
    "inventory_value": {"label":"Inventory value", "expression":"SUM(i.inventory_value_usd)", "tables":["fact_inventory"], "format":"currency"},
    "on_hand_units": {"label":"On-hand units", "expression":"SUM(i.on_hand_units)", "tables":["fact_inventory"], "format":"number"},
    "stockout_days_avg": {"label":"Average stockout days", "expression":"AVG(i.stockout_days)", "tables":["fact_inventory"], "format":"number"},
}

DIMENSIONS = {
    "month": {"label":"Month", "expression":"d.month", "table":"dim_date", "type":"time"},
    "year": {"label":"Calendar year", "expression":"d.calendar_year", "table":"dim_date", "type":"time"},
    "quarter": {"label":"Quarter", "expression":"d.quarter", "table":"dim_date", "type":"time"},
    "region": {"label":"Region", "expression":"st.region", "table":"dim_store", "type":"category"},
    "store_format": {"label":"Store format", "expression":"st.store_format", "table":"dim_store", "type":"category"},
    "store": {"label":"Store", "expression":"st.store_name", "table":"dim_store", "type":"category"},
    "store_id": {"label":"Store ID", "expression":"st.store_id", "table":"dim_store", "type":"category"},
    "category": {"label":"Product category", "expression":"p.category", "table":"dim_product", "type":"category"},
    "customer_segment": {"label":"Customer segment", "expression":"cs.segment_name", "table":"dim_customer_segment", "type":"category"},
}

ALIASES = {
    "sales": "revenue", "turnover": "revenue", "top_line": "revenue", "budget": "plan_revenue",
    "gross_margin": "gross_margin_pct", "margin": "gross_margin_pct", "gross_profit_amount": "gross_profit",
    "staff_cost": "labor", "labor_cost": "labor", "occupancy_cost": "rent",
    "stock": "on_hand_units", "inventory": "inventory_value", "stockouts": "stockout_days_avg",
    "customer": "customer_segment", "product": "category", "store_name": "store",
}

JOINS = [
    {"from":"fact_sales", "to":"dim_date", "on":"s.date_key=d.date_key", "cardinality":"many_to_one"},
    {"from":"fact_sales", "to":"dim_store", "on":"s.store_key=st.store_key", "cardinality":"many_to_one"},
    {"from":"fact_sales", "to":"dim_product", "on":"s.product_key=p.product_key", "cardinality":"many_to_one"},
    {"from":"fact_sales", "to":"dim_customer_segment", "on":"s.segment_key=cs.segment_key", "cardinality":"many_to_one"},
    {"from":"fact_budget", "to":"fact_sales", "on":"b.date_key=s.date_key AND b.store_key=s.store_key AND b.product_key=s.product_key AND b.segment_key=s.segment_key", "cardinality":"one_to_one_at_declared_grain"},
    {"from":"fact_operating_expense", "to":"fact_sales", "on":"e.date_key=s.date_key AND e.store_key=s.store_key AND e.product_key=s.product_key AND e.segment_key=s.segment_key", "cardinality":"one_to_one_at_declared_grain"},
    {"from":"fact_inventory", "to":"dim_date", "on":"i.date_key=d.date_key", "cardinality":"many_to_one"},
    {"from":"fact_inventory", "to":"dim_store", "on":"i.store_key=st.store_key", "cardinality":"many_to_one"},
    {"from":"fact_inventory", "to":"dim_product", "on":"i.product_key=p.product_key", "cardinality":"many_to_one"},
]


def discover_schema() -> dict[str, Any]:
    """Inspect the live SQLite catalog, then enrich it with governed business metadata."""
    conn = get_connection()
    try:
        rows = conn.execute("SELECT name,type FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
        discovered = {}
        for name, kind in rows:
            if name not in TABLES and name not in {"store_financials", "app_metadata"}:
                continue
            cols = conn.execute(f"PRAGMA table_info('{name}')").fetchall()
            discovered[name] = {
                "object_type": kind,
                "description": TABLES.get(name, "Compatibility view or application metadata."),
                "columns": [{"name": c[1], "data_type": c[2], "nullable": not bool(c[3]), "primary_key": bool(c[5]),
                             "business_description": COLUMNS.get(f"{name}.{c[1]}", "No additional business definition registered.")} for c in cols],
            }
        return {"tables":discovered, "metrics":METRICS, "dimensions":DIMENSIONS, "approved_joins":JOINS,
                "currency":"USD", "catalog_version":"1.0", "sql_policy":"Application-generated SELECT only; no model-authored SQL."}
    finally:
        conn.close()
