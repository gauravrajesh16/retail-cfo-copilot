"""Deterministic, query-driven finance analytics with grounded findings and chart data."""
from __future__ import annotations

import hashlib
import json
import math
import uuid
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from config import COST_ANOMALY_THRESHOLD_PCT, GROSS_MARGIN_TARGET_PCT
from db import available_months, available_stores, query_df

ANOMALY_THRESHOLD_PCT = COST_ANOMALY_THRESHOLD_PCT


def _month(month: str | None) -> str:
    months = available_months()
    if not months:
        raise ValueError("No financial data is available.")
    chosen = month or months[0]
    if chosen not in months:
        raise ValueError(f"Month {chosen} is unavailable. Available periods: {', '.join(reversed(months))}.")
    return chosen


def _number(value: Any, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a finite number.") from None
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number.")
    return number


def _safe_records(df: pd.DataFrame) -> list[dict[str, Any]]:
    return json.loads(df.to_json(orient="records", double_precision=4))


def _evidence(payload: dict[str, Any]) -> dict[str, Any]:
    raw = json.dumps(payload, sort_keys=True, default=str).encode()
    return {
        "evidence_id": "EVD-" + hashlib.sha256(raw).hexdigest()[:12].upper(),
        "request_id": str(uuid.uuid4()),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "local_synthetic_retail_finance_dataset",
        "data_type": "illustrative synthetic data",
        "metric_version": "retail-cfo-demo-v2",
        "limitations": "Payload fingerprint is not source-system lineage or an immutable audit record.",
    }


def _chart(kind: str, title: str, data: list[dict[str, Any]], x: str, y: str | list[str],
           x_label: str, y_label: str, *, color: str | None = None,
           barmode: str = "group", note: str | None = None) -> dict[str, Any]:
    return {
        "kind": kind, "title": title, "data": data, "x": x, "y": y,
        "x_label": x_label, "y_label": y_label, "color": color,
        "barmode": barmode, "note": note,
    }


def profitability_analysis(store_id: str, month: str | None = None,
                           view: str = "snapshot", chart_type: str = "auto") -> dict[str, Any]:
    month = _month(month)
    sid = str(store_id).strip().upper()
    current = query_df(
        """SELECT store_id,store_name,region,store_format,SUM(revenue) revenue,
        SUM(plan_revenue) plan_revenue,SUM(cogs) cogs,SUM(labor) labor,
        SUM(rent) rent,SUM(utilities) utilities,SUM(units) units
        FROM store_financials WHERE month=? AND store_id=?
        GROUP BY store_id,store_name,region,store_format""", (month, sid))
    if current.empty:
        raise ValueError(f"Store {sid} has no records for {month}.")
    r = current.iloc[0]
    rev, plan, cogs = float(r.revenue), float(r.plan_revenue), float(r.cogs)
    if rev <= 0:
        raise ValueError("Revenue must be positive to calculate profitability metrics.")
    gp = rev - cogs
    op_proxy = gp - sum(float(r[k]) for k in ("labor", "rent", "utilities"))

    category = query_df(
        """SELECT category,SUM(revenue) revenue,SUM(plan_revenue) plan_revenue,
        SUM(cogs) cogs,SUM(labor) labor,SUM(rent) rent,SUM(utilities) utilities,
        SUM(units) units FROM store_financials WHERE month=? AND store_id=?
        GROUP BY category ORDER BY revenue DESC""", (month, sid))
    category["gross_profit"] = category.revenue - category.cogs
    category["gross_margin_pct"] = category.gross_profit / category.revenue * 100
    category["revenue_share_pct"] = category.revenue / rev * 100
    category["variance_vs_plan"] = category.revenue - category.plan_revenue
    category_rows = _safe_records(category.round(2))

    history = query_df(
        """SELECT month,SUM(revenue) revenue,SUM(plan_revenue) plan_revenue,
        SUM(cogs) cogs,SUM(labor) labor,SUM(rent) rent,SUM(utilities) utilities
        FROM store_financials WHERE store_id=? GROUP BY month ORDER BY month""", (sid,))
    history["gross_profit"] = history.revenue - history.cogs
    history["gross_margin_pct"] = history.gross_profit / history.revenue * 100
    history["operating_profit_proxy"] = history.gross_profit - history.labor - history.rent - history.utilities
    history_rows = _safe_records(history.round(2))

    peers = query_df(
        """SELECT store_id,SUM(revenue) revenue,SUM(cogs) cogs,SUM(labor) labor,
        SUM(rent) rent,SUM(utilities) utilities FROM store_financials
        WHERE month=? AND store_format=? AND store_id<>? GROUP BY store_id""",
        (month, r.store_format, sid))
    peer_revenue = float(peers.revenue.sum()) if not peers.empty else 0.0
    peer_gm = ((float((peers.revenue - peers.cogs).sum()) / peer_revenue * 100)
               if peer_revenue > 0 else None)
    cost_rates = {k: round(float(r[k]) / rev * 100, 2) for k in ("labor", "rent", "utilities")}
    peer_cost_rates = {
        k: (round(float(peers[k].sum()) / peer_revenue * 100, 2) if peer_revenue > 0 else None)
        for k in ("labor", "rent", "utilities")
    }
    margin = gp / rev * 100
    variance_pct = (rev / plan - 1) * 100 if plan else None
    target_gap = round(margin - GROSS_MARGIN_TARGET_PCT, 2) if GROSS_MARGIN_TARGET_PCT is not None else None

    findings = [
        f"Revenue was {'above' if rev >= plan else 'below'} plan by ${abs(rev-plan):,.0f} ({variance_pct:+.2f}% versus plan)." if variance_pct is not None else "Plan comparison is unavailable.",
        f"Gross margin was {margin:.2f}%, calculated as total gross profit divided by total revenue.",
        f"{category.iloc[0].category} contributed the largest revenue share ({category.iloc[0].revenue_share_pct:.1f}%).",
    ]
    weakest = category.sort_values("gross_margin_pct").iloc[0]
    strongest = category.sort_values("gross_margin_pct", ascending=False).iloc[0]
    if len(category) > 1:
        findings.append(f"{weakest.category} had the lowest category gross margin ({weakest.gross_margin_pct:.2f}%), while {strongest.category} was highest ({strongest.gross_margin_pct:.2f}%).")
    highest_cost = max(cost_rates, key=cost_rates.get)
    findings.append(f"Among the three modeled operating cost lines, {highest_cost} was the largest as a share of revenue ({cost_rates[highest_cost]:.2f}%).")
    if peer_gm is not None:
        findings.append(f"Gross margin was {margin-peer_gm:+.2f} percentage points versus the same-format peer aggregate ({peer_gm:.2f}%). This is descriptive, not causal.")
    if target_gap is not None:
        findings.append(f"Against the configured Finance target of {GROSS_MARGIN_TARGET_PCT:.2f}%, the gap was {target_gap:+.2f} percentage points.")
    if view == "trend" and len(history) >= 2:
        first_period, last_period = history.iloc[0], history.iloc[-1]
        margin_change = float(last_period.gross_margin_pct - first_period.gross_margin_pct)
        findings.append(
            f"Gross margin moved {margin_change:+.2f} percentage points from "
            f"{first_period.month} ({first_period.gross_margin_pct:.2f}%) to "
            f"{last_period.month} ({last_period.gross_margin_pct:.2f}%)."
        )
        lowest_period = history.loc[history.gross_margin_pct.idxmin()]
        highest_period = history.loc[history.gross_margin_pct.idxmax()]
        findings.append(
            f"The lowest monthly gross margin was {lowest_period.gross_margin_pct:.2f}% in {lowest_period.month}; "
            f"the highest was {highest_period.gross_margin_pct:.2f}% in {highest_period.month}."
        )

    if view == "trend":
        chart = _chart("line", f"{r.store_name}: gross margin trend", history_rows,
                       "month", "gross_margin_pct", "Reporting month", "Gross margin (%)",
                       note="Calculated from monthly aggregate gross profit divided by monthly revenue.")
    else:
        chart = _chart("bar", f"{r.store_name}: gross margin by category — {month}", category_rows,
                       "category", "gross_margin_pct", "Product category", "Gross margin (%)",
                       note="Category margin is computed from category-level aggregate revenue and COGS.")
    if chart_type in {"line", "bar"} and chart_type != chart["kind"]:
        chart["kind"] = chart_type

    result = {
        "store_id": sid, "store_name": r.store_name, "region": r.region,
        "store_format": r.store_format, "month": month,
        "revenue": round(rev, 2), "plan_revenue": round(plan, 2),
        "revenue_variance": round(rev-plan, 2), "revenue_variance_pct": round(variance_pct, 2) if variance_pct is not None else None,
        "cogs": round(cogs, 2), "gross_profit": round(gp, 2),
        "gross_margin_pct": round(margin, 2), "gross_margin_target_pct": GROSS_MARGIN_TARGET_PCT,
        "margin_gap_pp": target_gap,
        "operating_profit_proxy": round(op_proxy, 2),
        "operating_margin_proxy_pct": round(op_proxy/rev*100, 2),
        "operating_costs": {k: round(float(r[k]), 2) for k in ("labor", "rent", "utilities")},
        "cost_rates_pct": cost_rates, "peer_cost_rates_pct": peer_cost_rates,
        "same_format_peer_gross_margin_pct": round(peer_gm, 2) if peer_gm is not None else None,
        "peer_count": int(len(peers)), "units": int(r.units),
        "category_breakdown": category_rows, "monthly_history": history_rows,
        "findings": findings,
        "metric_definitions": {
            "gross_profit": "Revenue less cost of goods sold (COGS).",
            "gross_margin": "Gross profit divided by revenue; aggregated using total gross profit / total revenue.",
            "operating_profit_proxy": "Gross profit less labor, rent and utilities only; not statutory operating income, EBIT or net income.",
        },
        "caveats": [
            "The dataset is synthetic and illustrative.",
            "Operating profit is a limited proxy and excludes other operating expenses, depreciation, interest and tax.",
            "Same-format peer comparison is descriptive and does not establish why performance differs.",
        ],
        "visualization": chart,
    }
    result["evidence"] = _evidence(result)
    return result


def revenue_analysis(month: str | None = None, region: str | None = None,
                     category: str | None = None, segment: str | None = None,
                     view: str = "snapshot", group_by: str = "store",
                     chart_type: str = "auto") -> dict[str, Any]:
    if view not in {"snapshot", "trend", "breakdown"}:
        raise ValueError("View must be snapshot, trend or breakdown.")
    dims = {"store": ("store_id", "store_name"), "category": ("category", "category"),
            "segment": ("customer_segment", "customer_segment"), "region": ("region", "region")}
    allowed_groupings = {"store", "category", "segment", "region", "total"}
    if group_by not in allowed_groupings:
        raise ValueError("group_by must be total, store, category, segment or region.")
    if view != "trend" and group_by == "total":
        raise ValueError("group_by=total is supported only for a trend view.")
    chosen_month = _month(month) if view != "trend" else None
    where, params = [], []
    if chosen_month:
        where.append("month=?"); params.append(chosen_month)
    for col, value in (("region", region), ("category", category), ("customer_segment", segment)):
        if value:
            where.append(f"{col}=?"); params.append(value)
    clause = " AND ".join(where) if where else "1=1"
    totals = query_df(
        f"SELECT SUM(revenue) revenue,SUM(plan_revenue) plan_revenue,SUM(units) units FROM store_financials WHERE {clause}",
        tuple(params))
    if totals.empty or pd.isna(totals.iloc[0].revenue):
        raise ValueError("No financial records found for the requested scope; this is not a zero result.")
    total = totals.iloc[0]
    rev, plan = float(total.revenue), float(total.plan_revenue)

    if view == "trend":
        if group_by == "total":
            group_cols, order = "month", "month"
        elif group_by == "store":
            group_cols, order = "month,store_id,store_name", "month,store_name"
        elif group_by == "category":
            group_cols, order = "month,category", "month,category"
        elif group_by == "segment":
            group_cols, order = "month,customer_segment", "month,customer_segment"
        else:
            group_cols, order = "month,region", "month,region"
        data = query_df(
            f"""SELECT {group_cols},SUM(revenue) revenue,SUM(plan_revenue) plan_revenue,
            SUM(revenue)-SUM(plan_revenue) variance FROM store_financials
            WHERE {clause} GROUP BY {group_cols} ORDER BY {order}""", tuple(params))
        chart_data = _safe_records(data.round(2))
        if group_by == "total":
            chart = _chart("line", "Revenue and plan trend", chart_data,
                           "month", ["revenue", "plan_revenue"], "Reporting month", "Revenue ($)",
                           note="Overall actual and plan totals, aggregated month by month.")
        else:
            dimension = {"store": "store_name", "category": "category", "segment": "customer_segment", "region": "region"}[group_by]
            long_rows = []
            for item in chart_data:
                for measure, label in (("revenue", "Actual"), ("plan_revenue", "Plan")):
                    long_rows.append({"month": item["month"], "series": f"{item[dimension]} · {label}", "value": item[measure]})
            chart = _chart("line", f"Revenue and plan trend by {group_by}", long_rows,
                           "month", "value", "Reporting month", "Revenue ($)", color="series",
                           note="Separate actual and plan lines for each selected dimension value.")
    else:
        key, label = dims[group_by]
        group_cols = f"{key}" + (f",{label}" if label != key else "")
        data = query_df(
            f"""SELECT {group_cols},SUM(revenue) revenue,SUM(plan_revenue) plan_revenue,
            SUM(revenue)-SUM(plan_revenue) variance,SUM(units) units
            FROM store_financials WHERE {clause} GROUP BY {group_cols} ORDER BY variance""", tuple(params))
        data["variance_pct"] = data.apply(lambda row: (row.variance / row.plan_revenue * 100) if row.plan_revenue else None, axis=1)
        data["attainment_pct"] = data.apply(lambda row: (row.revenue / row.plan_revenue * 100) if row.plan_revenue else None, axis=1)
        chart_data = _safe_records(data.round(2))
        axis_key = label if label != key else key
        chart_kind = "bar" if chart_type == "auto" else chart_type
        chart = _chart(chart_kind, f"Revenue actual vs plan by {group_by} — {chosen_month}", chart_data,
                       axis_key, ["revenue", "plan_revenue"], group_by.title(), "Revenue ($)",
                       note="Actual and plan are aggregated from the selected dataset slice.")

    variance = rev - plan
    variance_pct = variance / plan * 100 if plan else None
    if view == "trend":
        first = data.groupby("month", as_index=False).agg(revenue=("revenue", "sum"), plan_revenue=("plan_revenue", "sum"))
        monthly = first.sort_values("month")
        if len(monthly) >= 2:
            change = (float(monthly.iloc[-1].revenue) / float(monthly.iloc[0].revenue) - 1) * 100 if monthly.iloc[0].revenue else None
            trend_finding = f"Revenue changed by {change:+.1f}% between {monthly.iloc[0].month} and {monthly.iloc[-1].month}." if change is not None else "Trend change could not be calculated."
        else:
            trend_finding = "There are not enough periods to calculate a trend."
        findings = [trend_finding, f"Across the selected periods, total revenue was ${rev:,.0f} against plan of ${plan:,.0f}."]
    else:
        findings = [f"Revenue was {'above' if variance >= 0 else 'below'} plan by ${abs(variance):,.0f} ({variance_pct:+.2f}% of plan)." if variance_pct is not None else "Plan comparison is unavailable."]
        if not data.empty:
            negative_rows = data[data.variance < 0].sort_values("variance")
            positive_rows = data[data.variance > 0].sort_values("variance", ascending=False)
            display_column = label if label in data.columns else key
            if not negative_rows.empty:
                worst = negative_rows.iloc[0]
                findings.append(f"Largest negative variance was {worst[display_column]} at ${float(worst.variance):,.0f}.")
            if not positive_rows.empty:
                best = positive_rows.iloc[0]
                findings.append(f"Highest positive variance was {best[display_column]} at ${float(best.variance):,.0f}.")
            elif not negative_rows.empty:
                least_negative = negative_rows.iloc[-1]
                findings.append(f"No group exceeded plan; the smallest shortfall was {least_negative[display_column]} at ${float(least_negative.variance):,.0f}.")
    negative = data[data.variance < 0].copy() if "variance" in data else pd.DataFrame()
    result = {
        "view": view, "month": chosen_month or "all available periods",
        "filters": {"region": region, "category": category, "customer_segment": segment, "group_by": group_by},
        "revenue": round(rev, 2), "plan_revenue": round(plan, 2),
        "variance": round(variance, 2), "variance_pct": round(variance_pct, 2) if variance_pct is not None else None,
        "units": int(total.units or 0), "group_breakdown": chart_data,
        "negative_variance_contributors": _safe_records(negative.sort_values("variance").head(10).round(2)) if not negative.empty else [],
        "findings": findings,
        "caveats": ["Sales/turnover are mapped to recorded revenue for this synthetic demonstration.",
                    "A variance identifies where performance differs from plan; it does not prove the operational cause."],
        "visualization": chart,
    }
    result["evidence"] = _evidence(result)
    return result


def cost_anomalies(month: str | None = None, region: str | None = None,
                   store_id: str | None = None, store_format: str | None = None,
                   view: str = "peer_screen", cost_type: str | None = None,
                   chart_type: str = "auto") -> dict[str, Any]:
    month = _month(month)
    if view not in {"peer_screen", "spend_breakdown"}:
        raise ValueError("Cost view must be peer_screen or spend_breakdown.")
    if cost_type not in (None, "labor", "rent", "utilities"):
        raise ValueError("Cost type must be labor, rent, utilities or omitted for all cost lines.")
    # Evaluate the requested stores, but compute peer cohorts across all regions to avoid filter-induced bias.
    evaluated = query_df(
        """SELECT store_id,store_name,region,store_format,SUM(revenue) revenue,
        SUM(labor) labor,SUM(rent) rent,SUM(utilities) utilities
        FROM store_financials WHERE month=? GROUP BY store_id,store_name,region,store_format""", (month,))
    if region:
        evaluated = evaluated[evaluated.region.str.casefold() == region.casefold()]
    if store_id:
        evaluated = evaluated[evaluated.store_id.str.upper() == str(store_id).upper()]
    if store_format:
        if store_format not in {"Flagship", "Standard", "Compact"}:
            raise ValueError("Unsupported store format.")
        evaluated = evaluated[evaluated.store_format == store_format]
    if evaluated.empty:
        raise ValueError("No records found for the requested region and period.")
    full_cohort = query_df(
        """SELECT store_id,store_name,region,store_format,SUM(revenue) revenue,
        SUM(labor) labor,SUM(rent) rent,SUM(utilities) utilities
        FROM store_financials WHERE month=? GROUP BY store_id,store_name,region,store_format""", (month,))
    selected_costs = [cost_type] if cost_type else ["labor", "rent", "utilities"]
    anomalies, all_rates = [], []
    for cost in selected_costs:
        evaluated[f"{cost}_rate"] = evaluated[cost] / evaluated.revenue * 100
        full_cohort[f"{cost}_rate"] = full_cohort[cost] / full_cohort.revenue * 100
        for _, row in evaluated.iterrows():
            cohort = full_cohort[(full_cohort.store_format == row.store_format) & (full_cohort.store_id != row.store_id)]
            if len(cohort) < 2:
                continue
            median = float(cohort[f"{cost}_rate"].median())
            rate = float(row[f"{cost}_rate"])
            item = {"store_id": row.store_id, "store_name": row.store_name, "region": row.region,
                    "store_format": row.store_format, "cost_type": cost, "cost_rate_pct": round(rate, 2),
                    "peer_median_rate_pct": round(median, 2), "peer_count": int(len(cohort)),
                    "above_peer_pct": round((rate / median - 1) * 100, 2) if median > 0 else None}
            all_rates.append(item)
            if median > 0 and rate > median * (1 + ANOMALY_THRESHOLD_PCT / 100):
                anomalies.append(item)
    anomalies.sort(key=lambda item: item["above_peer_pct"] or 0, reverse=True)
    chart_rows = sorted(all_rates, key=lambda item: item["above_peer_pct"] or 0, reverse=True)[:18]
    totals = {cost: float(evaluated[cost].sum()) for cost in selected_costs}
    total_revenue = float(evaluated.revenue.sum())
    cost_summary = [{"cost_type": cost, "amount": round(amount, 2),
                     "cost_rate_pct": round(amount / total_revenue * 100, 2) if total_revenue else None}
                    for cost, amount in totals.items()]
    if view == "spend_breakdown" and cost_type is None:
        chart = _chart("donut", f"Operating cost mix — {month}", cost_summary,
                       "cost_type", "amount", "Cost line", "Amount ($)",
                       note="Cost totals are aggregated over the selected store/region scope.")
    elif view == "spend_breakdown" and cost_type:
        spend_rows = [{"store_name": row.store_name, "amount": round(float(row[cost_type]), 2)}
                      for _, row in evaluated.sort_values(cost_type, ascending=False).iterrows()]
        chart = _chart("bar", f"{cost_type.title()} spend by store — {month}", spend_rows,
                       "store_name", "amount", "Store", "Amount ($)",
                       note=f"{cost_type.title()} spending by store for the selected scope.")
    else:
        chart = _chart("bar", f"Cost rates versus same-format peer median — {month}", chart_rows,
                       "store_name", "cost_rate_pct", "Store and cost line", "Cost as % of revenue",
                       color="cost_type", note="Peer medians are calculated from same-format stores excluding the evaluated store.")
    cost_labels = {"labor": "Labor", "rent": "Rent", "utilities": "Utilities"}
    findings = [f"Total {cost_labels[cost].lower()} was ${amount:,.0f} ({amount/total_revenue*100:.2f}% of revenue)."
                if total_revenue else f"{cost_labels[cost]} total is unavailable."
                for cost, amount in totals.items()]
    findings.append(f"{len(anomalies)} store-cost observations exceeded the {ANOMALY_THRESHOLD_PCT:.1f}% screening threshold." if anomalies else "No evaluated store-cost observations crossed the screening threshold in this scope.")
    if anomalies:
        top = anomalies[0]
        findings.append(f"Largest relative deviation was {top['store_name']} {top['cost_type']} at {top['above_peer_pct']:.1f}% above its same-format peer median.")
    result = {
        "month": month, "region": region, "store_id": store_id,
        "store_format": store_format, "view": view,
        "cost_type": cost_type, "cost_summary": cost_summary,
        "total_operating_costs": round(sum(totals.values()), 2),
        "anomalies": anomalies[:20], "comparison_sample": chart_rows,
        "method": f"Flag when cost-to-revenue rate is more than {ANOMALY_THRESHOLD_PCT:.1f}% above the median of at least two other same-format stores. Peer cohort spans all regions; the subject store is excluded.",
        "findings": findings,
        "caveats": ["Anomaly screening is descriptive and does not prove cause or identify a savings opportunity.",
                    "Small peer cohorts are excluded; the threshold is a demo parameter that requires Finance approval."],
        "visualization": chart,
    }
    result["evidence"] = _evidence(result)
    return result


def price_scenario(category: str, price_increase_pct: float, volume_change_pct: float,
                   month: str | None = None, chart_type: str = "auto") -> dict[str, Any]:
    month = _month(month)
    price_change = _number(price_increase_pct, "Price change")
    volume_change = _number(volume_change_pct, "Volume change")
    if not -50 <= price_change <= 100:
        raise ValueError("Price change must be between -50% and 100%.")
    if not -90 <= volume_change <= 100:
        raise ValueError("Volume change must be between -90% and 100%.")
    category_name = str(category).strip().title()
    if category_name not in {"Apparel", "Home", "Electronics"}:
        raise ValueError("Category must be Apparel, Home or Electronics.")
    df = query_df(
        "SELECT SUM(revenue) revenue,SUM(cogs) cogs,SUM(units) units FROM store_financials WHERE month=? AND category=?",
        (month, category_name))
    if df.empty or pd.isna(df.iloc[0].revenue) or float(df.iloc[0].revenue) <= 0:
        raise ValueError(f"No records for {category_name} in {month}.")
    row = df.iloc[0]
    baseline_revenue, baseline_cogs, baseline_units = float(row.revenue), float(row.cogs), int(row.units)
    baseline_gp = baseline_revenue - baseline_cogs
    scenario_revenue = baseline_revenue * (1 + price_change / 100) * (1 + volume_change / 100)
    scenario_cogs = baseline_cogs * (1 + volume_change / 100)
    scenario_gp = scenario_revenue - scenario_cogs
    rev_change, gp_change = scenario_revenue - baseline_revenue, scenario_gp - baseline_gp
    findings = [
        f"Scenario revenue changes by ${rev_change:,.0f} ({rev_change / baseline_revenue * 100:+.2f}%) versus baseline.",
        f"Scenario gross profit changes by ${gp_change:,.0f} ({gp_change / baseline_gp * 100:+.2f}%) versus baseline." if baseline_gp else "Baseline gross profit is zero; percentage change is unavailable.",
        f"The modeled scenario gross margin is {scenario_gp / scenario_revenue * 100:.2f}%." if scenario_revenue else "Scenario revenue is zero, so margin is unavailable.",
    ]
    chart_data = [
        {"metric": "Revenue", "baseline": round(baseline_revenue, 2), "scenario": round(scenario_revenue, 2)},
        {"metric": "Gross profit", "baseline": round(baseline_gp, 2), "scenario": round(scenario_gp, 2)},
    ]
    result = {
        "month": month, "category": category_name, "baseline_revenue": round(baseline_revenue, 2),
        "baseline_cogs": round(baseline_cogs, 2), "baseline_units": baseline_units,
        "baseline_gross_profit": round(baseline_gp, 2), "price_increase_pct": price_change,
        "volume_change_pct": volume_change, "scenario_revenue": round(scenario_revenue, 2),
        "scenario_cogs": round(scenario_cogs, 2), "scenario_gross_profit": round(scenario_gp, 2),
        "revenue_change": round(rev_change, 2), "gross_profit_change": round(gp_change, 2),
        "scenario_gross_margin_pct": round(scenario_gp / scenario_revenue * 100, 2) if scenario_revenue else None,
        "findings": findings,
        "assumptions": ["Price and volume effects are applied multiplicatively.",
                        "COGS varies with unit volume; unit cost and category mix are held constant.",
                        "Labor, rent, taxes, competitor response, elasticity uncertainty and cross-category substitution are excluded.",
                        "This is sensitivity analysis, not a forecast, recommendation or executed price change."],
        "visualization": _chart("bar", f"{category_name}: baseline versus scenario — {month}", chart_data,
                                 "metric", ["baseline", "scenario"], "Financial measure", "Amount ($)"),
    }
    result["evidence"] = _evidence(result)
    return result


def store_comparison(store_ids: list[str] | None = None, region: str | None = None,
                     store_format: str | None = None, month: str | None = None,
                     metric: str = "gross_margin") -> dict[str, Any]:
    month = _month(month)
    allowed_metrics = {"gross_margin", "revenue", "gross_profit", "operating_profit_proxy"}
    if metric not in allowed_metrics:
        raise ValueError(f"Metric must be one of: {', '.join(sorted(allowed_metrics))}.")
    if store_ids and len(set(store_ids)) != len(store_ids):
        raise ValueError("Store IDs must be unique.")
    if store_ids and len(store_ids) > 12:
        raise ValueError("A comparison can include at most 12 stores.")
    where, params = ["month=?"], [month]
    if store_ids:
        where.append("store_id IN (" + ",".join("?" for _ in store_ids) + ")")
        params.extend([str(x).upper() for x in store_ids])
    if region:
        where.append("region=?"); params.append(region)
    if store_format:
        where.append("store_format=?"); params.append(store_format)
    df = query_df(
        f"""SELECT store_id,store_name,region,store_format,SUM(revenue) revenue,
        SUM(plan_revenue) plan_revenue,SUM(cogs) cogs,SUM(labor) labor,
        SUM(rent) rent,SUM(utilities) utilities FROM store_financials
        WHERE {' AND '.join(where)} GROUP BY store_id,store_name,region,store_format ORDER BY revenue DESC""", tuple(params))
    if df.empty:
        raise ValueError("No stores matched the comparison filters.")
    df["gross_profit"] = df.revenue - df.cogs
    df["gross_margin"] = df.gross_profit / df.revenue * 100
    df["operating_profit_proxy"] = df.gross_profit - df.labor - df.rent - df.utilities
    df["revenue_variance_pct"] = (df.revenue / df.plan_revenue - 1) * 100
    label_map = {"gross_margin": "Gross margin (%)", "revenue": "Revenue ($)",
                 "gross_profit": "Gross profit ($)", "operating_profit_proxy": "Operating profit proxy ($)"}
    rows = _safe_records(df.round(2))
    value_col = metric
    findings = [f"Compared {len(df)} stores for {month} using {metric.replace('_', ' ')}."]
    best = df.sort_values(value_col, ascending=False).iloc[0]
    worst = df.sort_values(value_col).iloc[0]
    findings.append(f"Highest {metric.replace('_', ' ')} was {best.store_name} ({float(best[value_col]):,.2f}); lowest was {worst.store_name} ({float(worst[value_col]):,.2f}).")
    result = {"month": month, "metric": metric, "metric_label": label_map[metric], "stores": rows,
              "findings": findings,
              "caveats": ["Store comparisons are descriptive. Mix, footfall, local costs and store maturity may differ.",
                          "Operating profit proxy excludes other operating expenses, depreciation, interest and tax."],
              "visualization": _chart("bar", f"Store comparison: {label_map[metric]} — {month}", rows,
                                       "store_name", value_col, "Store", label_map[metric], color="region")}
    result["evidence"] = _evidence(result)
    return result


def store_directory() -> dict[str, Any]:
    df = available_stores()
    aliases = {
        "S001": ["Bengaluru Central", "Bangalore Central", "BLR Central", "Bengaluru Flagship"],
        "S002": ["Bengaluru North", "Bangalore North", "BLR North"],
        "S003": ["Mumbai West"], "S004": ["Pune Central"], "S005": ["Delhi South"],
        "S006": ["Hyderabad Central"], "S007": ["Chennai Marina"],
        "S008": ["Jaipur Pink City"], "S009": ["Kolkata East"],
        "S010": ["Ahmedabad West"], "S011": ["Kochi Waterfront"], "S012": ["Lucknow Central"],
    }
    records = _safe_records(df)
    for record in records:
        record["aliases"] = aliases.get(record["store_id"], [record["store_name"]])
    result = {"stores": records, "available_months": list(reversed(available_months()))}
    result["evidence"] = _evidence(result)
    return result
