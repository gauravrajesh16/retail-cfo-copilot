"""Metadata-driven, allowlisted multi-table analytics query planner and executor."""
from __future__ import annotations
from typing import Any
import pandas as pd
from db import query_df, available_months, available_regions, available_categories, available_stores
from semantic_catalog import METRICS, DIMENSIONS, ALIASES, discover_schema

FILTERS = {"region":"st.region", "store_format":"st.store_format", "store":"st.store_name",
           "store_id":"st.store_id", "category":"p.category", "customer_segment":"cs.segment_name"}

class QueryPlanError(ValueError):
    pass


def normalize_key(value: str, registry: dict[str, Any]) -> str:
    if not isinstance(value, str) or not value.strip():
        raise QueryPlanError("Metric and dimension names must be non-empty strings.")
    key = value.strip().lower().replace(" ", "_").replace("-", "_")
    key = ALIASES.get(key, key)
    if key not in registry:
        raise QueryPlanError(f"Unsupported semantic field: {value}")
    return key


def build_query_plan(metrics: list[str], dimensions: list[str] | None = None,
                      filters: dict[str, Any] | None = None, month_from: str | None = None,
                      month_to: str | None = None, limit: int = 100) -> dict[str, Any]:
    if (not isinstance(metrics, list) or not 1 <= len(metrics) <= 5
            or any(not isinstance(x, str) or not x.strip() for x in metrics)):
        raise QueryPlanError("Select between one and five approved metric names.")
    if dimensions is not None and (not isinstance(dimensions, list)
            or any(not isinstance(x, str) or not x.strip() for x in dimensions)):
        raise QueryPlanError("Dimensions must be a list of approved names.")
    dims = [normalize_key(x, DIMENSIONS) for x in (dimensions or [])]
    mets = [normalize_key(x, METRICS) for x in metrics]
    if len(set(dims)) != len(dims) or len(set(mets)) != len(mets):
        raise QueryPlanError("Duplicate metrics or dimensions are not allowed.")
    if len(dims) > 4:
        raise QueryPlanError("Select no more than four grouping dimensions.")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
        raise QueryPlanError("Result limit must be an integer between 1 and 500.")
    if filters is None:
        filters = {}
    if not isinstance(filters, dict) or any(not isinstance(k, str) for k in filters) or set(filters) - set(FILTERS):
        raise QueryPlanError("One or more filters are not approved.")
    for field_name, field_value in (("month_from", month_from), ("month_to", month_to)):
        if field_value is not None and (not isinstance(field_value, str) or not field_value.strip()):
            raise QueryPlanError(f"{field_name} must be a YYYY-MM string.")
    if any(not isinstance(v, str) or not v.strip() for v in filters.values()):
        raise QueryPlanError("Filter values must be non-empty strings.")
    valid_regions = set(available_regions())
    valid_categories = set(available_categories())
    stores_df = available_stores()
    valid_store_ids = set(stores_df.store_id)
    valid_store_names = set(stores_df.store_name)
    valid_formats = {"Flagship", "Standard", "Compact"}
    if filters.get("region") and filters["region"] not in valid_regions: raise QueryPlanError("Unknown region filter.")
    if filters.get("category") and filters["category"] not in valid_categories: raise QueryPlanError("Unknown category filter.")
    if filters.get("store_id") and filters["store_id"] not in valid_store_ids: raise QueryPlanError("Unknown store ID filter.")
    if filters.get("store") and filters["store"] not in valid_store_names: raise QueryPlanError("Unknown canonical store name filter.")
    if filters.get("store_format") and filters["store_format"] not in valid_formats: raise QueryPlanError("Unknown store format filter.")
    if filters.get("customer_segment") and filters["customer_segment"] not in {"18-24", "25-34", "35-54", "55+"}: raise QueryPlanError("Unknown customer segment filter.")
    # Snapshot queries default to the latest complete period; month-grouped queries default to full history.
    if not month_from and not month_to and not any(DIMENSIONS[d]["type"] == "time" for d in dims):
        latest = available_months()[0]
        month_from = month_to = latest
    if month_from and month_from not in available_months():
        raise QueryPlanError(f"Unavailable start month: {month_from}")
    if month_to and month_to not in available_months():
        raise QueryPlanError(f"Unavailable end month: {month_to}")
    if month_from and month_to and month_from > month_to:
        raise QueryPlanError("month_from must be on or before month_to.")

    required_tables = {t for m in mets for t in METRICS[m]["tables"]}
    if "fact_inventory" in required_tables and (any(DIMENSIONS[d]["table"] == "dim_customer_segment" for d in dims) or "customer_segment" in filters):
        raise QueryPlanError("Inventory is not recorded at customer-segment grain; remove customer_segment from grouping and filters.")
    if "fact_inventory" in required_tables and required_tables != {"fact_inventory"}:
        # Inventory is store-product-month grain. Budget and operating-expense facts
        # are store-product-segment-month grain too; mixing any of them can either
        # duplicate inventory or create an invalid/unjoined SQL expression.
        raise QueryPlanError(
            "Inventory metrics cannot be combined with sales, budget or operating-expense metrics "
            "in one query because their grains differ. Run separate analyses."
        )
    use_inventory = "fact_inventory" in required_tables
    base = "fact_inventory i" if use_inventory else "fact_sales s"
    joins = []
    if use_inventory:
        joins += ["JOIN dim_date d ON i.date_key=d.date_key", "JOIN dim_store st ON i.store_key=st.store_key", "JOIN dim_product p ON i.product_key=p.product_key"]
    else:
        joins += ["JOIN dim_date d ON s.date_key=d.date_key", "JOIN dim_store st ON s.store_key=st.store_key",
                  "JOIN dim_product p ON s.product_key=p.product_key", "JOIN dim_customer_segment cs ON s.segment_key=cs.segment_key"]
        if "fact_budget" in required_tables:
            joins.append("JOIN fact_budget b ON b.date_key=s.date_key AND b.store_key=s.store_key AND b.product_key=s.product_key AND b.segment_key=s.segment_key")
        if "fact_operating_expense" in required_tables:
            joins.append("JOIN fact_operating_expense e ON e.date_key=s.date_key AND e.store_key=s.store_key AND e.product_key=s.product_key AND e.segment_key=s.segment_key")
    selected = [f"{DIMENSIONS[d]['expression']} AS {d}" for d in dims]
    selected += [f"{METRICS[m]['expression']} AS {m}" for m in mets]
    where, params = [], []
    if month_from:
        where.append("d.month >= ?"); params.append(month_from)
    if month_to:
        where.append("d.month <= ?"); params.append(month_to)
    for key, value in filters.items():
        where.append(f"{FILTERS[key]} = ?"); params.append(value)
    sql = f"SELECT {', '.join(selected)} FROM {base} {' '.join(joins)}"
    if where: sql += " WHERE " + " AND ".join(where)
    if dims: sql += " GROUP BY " + ", ".join(DIMENSIONS[d]["expression"] for d in dims)
    order = ", ".join(DIMENSIONS[d]["expression"] for d in dims) if dims else mets[0]
    sql += f" ORDER BY {order} LIMIT {limit}"
    return {"metrics":mets,"dimensions":dims,"filters":filters,"month_from":month_from,"month_to":month_to,
            "limit":limit,"required_tables":sorted(required_tables),"sql":sql,"parameters":params,
            "join_paths":joins,"grain":"store × month × product × segment" if not use_inventory else "store × month × product"}


def execute_dynamic_query(metrics: list[str], dimensions: list[str] | None = None,
                          filters: dict[str, Any] | None = None, month_from: str | None = None,
                          month_to: str | None = None, limit: int = 100) -> dict[str, Any]:
    plan = build_query_plan(metrics, dimensions, filters, month_from, month_to, limit)
    df = query_df(plan["sql"], tuple(plan["parameters"]))
    rows = df.to_dict(orient="records")
    visualization = None
    if plan["dimensions"] and rows:
        first_dim = plan["dimensions"][0]
        chart_kind = "line" if DIMENSIONS[first_dim]["type"] == "time" else "bar"
        visualization = {"kind":chart_kind,
                         "title":f"{' / '.join(METRICS[m]['label'] for m in plan['metrics'])} by {DIMENSIONS[first_dim]['label']}",
                         "data":rows,"x":first_dim,"y":plan["metrics"] if len(plan["metrics"]) > 1 else plan["metrics"][0],
                         "x_label":DIMENSIONS[first_dim]["label"],
                         "y_label":" / ".join(METRICS[m]['label'] for m in plan["metrics"]),
                         "color":plan["dimensions"][1] if len(plan["dimensions"]) > 1 else None,
                         "barmode":"group","note":"Generated from validated metadata-driven query results; all values are USD unless the metric is a percentage or unit count."}
    return {"query_plan":{k:v for k,v in plan.items() if k not in {"sql","parameters"}},
            "returned_rows":len(rows),"rows":rows,"visualization":visualization,
            "schema_snapshot":discover_schema()["catalog_version"]}
