"""Conservative semantic pre-flight and entity resolution hints for Gemini."""
from __future__ import annotations
import re
from dataclasses import asdict, dataclass
from typing import Any

from db import available_months, available_stores

ALIASES = {
    "S001": ["bengaluru central", "bangalore central", "blr central", "bengaluru flagship"],
    "S002": ["bengaluru north", "bangalore north", "blr north"],
    "S003": ["mumbai west"], "S004": ["pune central"], "S005": ["delhi south"],
    "S006": ["hyderabad central"], "S007": ["chennai marina"],
    "S008": ["jaipur pink city"], "S009": ["kolkata east"],
    "S010": ["ahmedabad west"], "S011": ["kochi waterfront"], "S012": ["lucknow central"],
}

@dataclass
class QueryPlan:
    intent: str
    metric: str | None = None
    store_id: str | None = None
    store_ids: list[str] | None = None
    month: str | None = None
    region: str | None = None
    store_format: str | None = None
    category: str | None = None
    segment: str | None = None
    cost_type: str | None = None
    view: str | None = None
    group_by: str | None = None
    price_increase_pct: float | None = None
    volume_change_pct: float | None = None
    clarification: str | None = None


def _matching_store_ids(text: str) -> list[str]:
    q = re.sub(r"[^a-z0-9 ]", " ", text.lower())
    matches: set[str] = set()
    for store_id, aliases in ALIASES.items():
        if re.search(rf"\b{store_id.lower()}\b", q) or any(re.search(rf"\b{re.escape(alias)}\b", q) for alias in aliases):
            matches.add(store_id)
    # Include canonical store names from the runtime directory as well as maintained aliases.
    for row in available_stores().to_dict("records"):
        name = re.sub(r"[^a-z0-9 ]", " ", row["store_name"].lower()).strip()
        if name and re.search(rf"\b{re.escape(name)}\b", q):
            matches.add(row["store_id"])
    return sorted(matches)


def resolve_store(text: str) -> tuple[str | None, str | None]:
    matches = _matching_store_ids(text)
    if len(matches) > 1:
        return None, "I found multiple stores in your question. Which store or store group should I compare?"
    return (matches[0], None) if matches else (None, None)


def extract_month(text: str) -> str | None:
    q = text.lower()
    found = re.search(r"\b(20\d{2})[-/](0?[1-9]|1[0-2])\b", q)
    if found:
        return f"{found.group(1)}-{int(found.group(2)):02d}"
    found = re.search(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\s+(20\d{2})\b", q)
    if found:
        months = {"january":"01","february":"02","march":"03","april":"04","may":"05","june":"06","july":"07","august":"08","september":"09","october":"10","november":"11","december":"12"}
        return f"{found.group(2)}-{months[found.group(1)]}"
    return None


def deterministic_plan(question: str) -> QueryPlan | None:
    """Return a safe hint/clarification; it never executes analytics itself."""
    month = extract_month(question)
    q = question.lower().replace("-", " ")
    # Leave non-standard multi-measure and inventory/schema requests to Gemini's metadata-driven planner.
    distinct_measure_groups = sum(bool(re.search(pattern, q)) for pattern in (
        r"\b(revenue|sales|turnover)\b", r"\b(gross margin|gross profit)\b",
        r"\b(labor|labour|rent|utilities)\b", r"\b(inventory|stock|stockout|on hand)\b"))
    if re.search(r"\b(inventory|stock|stockout|on hand|schema|tables?|columns?)\b", q) or distinct_measure_groups >= 2:
        return None
    if re.search(r"\b(net profit|net income|ebitda|ebit|bottom line|cash flow|free cash flow|contribution margin)\b", q):
        return QueryPlan("clarify", clarification="This demo dataset does not contain a governed net-income, EBITDA, EBIT, contribution-margin or cash-flow definition. Would you like gross profit, gross margin, or the limited operating-profit proxy (gross profit less labor, rent and utilities)?")

    if re.search(r"\bmargin\b", q) and not re.search(r"\b(gross|operating)\s+margin\b", q):
        return QueryPlan("clarify", clarification="Which margin do you mean: gross margin, or a different margin measure? This prototype only calculates gross margin and a clearly labelled operating-profit proxy.")

    if re.search(r"\b(least|most) profitable\b", q) and not re.search(r"\b(gross profit|gross margin|operating profit)\b", q):
        return QueryPlan("clarify", clarification="Do you want to rank stores by gross profit amount or gross margin percentage? Those rankings can differ.")

    if re.search(r"\b(profit|profitability)\b", q) and not re.search(r"\b(gross|operating)\s+(profit|profitability)\b", q) and not re.search(r"\b(gross profit|gross margin)\b", q):
        return QueryPlan("clarify", clarification="Which profitability measure should I use: gross profit, gross margin, or the limited operating-profit proxy? I will not choose a profit definition silently.")

    # A multi-store comparison may use canonical IDs, canonical names or maintained aliases.
    comparison_requested = bool(re.search(r"\b(compare|comparison|versus|vs\.?)\b", q))
    cost_requested = bool(re.search(r"\b(cost|labor|labour|rent|utilities|expense|anomal|unusually high|overspend)\b", q))
    matched_store_ids = _matching_store_ids(q)
    if comparison_requested and not cost_requested and len(matched_store_ids) > 1:
        metric = ("gross_margin" if re.search(r"\bgross\s+margin\b", q) else
                  "gross_profit" if re.search(r"\bgross\s+profit\b", q) else
                  "operating_profit_proxy" if re.search(r"\boperating\s+profit\b", q) else "revenue")
        return QueryPlan("store_comparison", metric=metric, store_ids=matched_store_ids, month=month)
    store_id, store_error = resolve_store(q)
    if store_error:
        return QueryPlan("clarify", clarification=store_error)

    if re.search(r"\b(price|pricing)\b", q) and re.search(r"\b(increase|raise|change|scenario|simulate|model|impact)\b", q):
        price_match = re.search(r"(?:price\s+)?(?:increase|raise|by)\s+([+-]?\d+(?:\.\d+)?)\s*%", q) or re.search(r"([+-]?\d+(?:\.\d+)?)\s*%\s*(?:price\s+)?(?:increase|raise)", q)
        volume_match = re.search(r"(?:volume|units|demand)\s+(?:change|decline|drop|fall|decrease|increase)?\s*(?:of|by)?\s*([+-]?\d+(?:\.\d+)?)\s*%", q)
        if not volume_match:
            volume_match = re.search(r"([+-]?\d+(?:\.\d+)?)\s*%\s*(?:volume|units)(?:\s+(?:decline|drop|fall|decrease|increase|change))?", q)
        cats = [c for c in ("apparel", "home", "electronics") if re.search(rf"\b{c}\b", q)]
        if not price_match or not volume_match or len(cats) != 1:
            return QueryPlan("clarify", clarification="For a price sensitivity analysis, provide exactly one category, a price change percentage and an expected volume change percentage. I will not assume a missing volume effect is zero.")
        volume = float(volume_match.group(1))
        if re.search(r"\b(decline|drop|fall|decrease)\b", q) and volume > 0:
            volume = -volume
        return QueryPlan("price_scenario", category=cats[0].title(), month=month,
                         price_increase_pct=float(price_match.group(1)), volume_change_pct=volume)

    regions = [r for r in ("north", "south", "west") if re.search(rf"\b{r}\b", q)]
    region = regions[0].title() if len(regions) == 1 else None
    store_format = next((f for f in ("flagship", "standard", "compact") if re.search(rf"\b{f}\b", q)), None)
    store_format = store_format.title() if store_format else None
    categories = [c for c in ("apparel", "home", "electronics") if re.search(rf"\b{c}\b", q)]
    category = categories[0].title() if len(categories) == 1 else None
    trend = bool(re.search(r"\b(trend|over time|historical|month over month|monthly trend)\b", q))
    compare = bool(re.search(r"\b(compare|comparison|versus|vs\.?|benchmark|peer)\b", q))

    if cost_requested:
        cost_view = "spend_breakdown" if re.search(r"\b(total|spend|how much|breakdown|mix)\b", q) else "peer_screen"
        cost_type = "labor" if re.search(r"\b(labor|labour|staff cost|staffing cost)\b", q) else (
            "rent" if re.search(r"\b(rent|occupancy cost)\b", q) else (
                "utilities" if re.search(r"\b(utilities|electricity|power cost)\b", q) else None))
        return QueryPlan("cost_anomalies", month=month, region=region, store_id=store_id,
                         store_format=store_format, cost_type=cost_type, view=cost_view)

    if compare and (store_id or store_format or re.search(r"\b(store|stores)\b", q)):
        metric = ("gross_margin" if re.search(r"\bgross\s+margin\b", q) else
                  "gross_profit" if re.search(r"\bgross\s+profit\b", q) else
                  "operating_profit_proxy" if re.search(r"\boperating\s+profit\b", q) else "revenue")
        all_scope = bool(re.search(r"\b(all stores|every store|chain wide|chainwide|across the chain)\b", q))
        if all_scope and not (store_id or store_format or region):
            return QueryPlan("store_comparison", metric=metric,
                             store_ids=available_stores().store_id.tolist(), month=month)
        if not (store_id or store_format or region):
            return QueryPlan("clarify", clarification="Which stores should I compare: named stores, a region, a store format, or all stores?")
        return QueryPlan("store_comparison", metric=metric, store_id=store_id, month=month,
                         region=region, store_format=store_format)

    if re.search(r"\b(store directory|list stores|all stores|show stores|which stores)\b", q) and not store_id:
        return QueryPlan("store_directory")

    if re.search(r"\b(revenue|sales|turnover|top line|top-line)\b", q):
        group_by = "category" if re.search(r"\b(by category|category split|product mix|category mix)\b", q) else (
            "segment" if re.search(r"\b(by segment|customer segment)\b", q) else (
                "region" if re.search(r"\b(by region|regional)\b", q) else "store"))
        view = "trend" if trend else ("breakdown" if re.search(r"\b(breakdown|split|by category|by store|by segment|by region)\b", q) else "snapshot")
        if view == "trend" and not re.search(r"\b(by store|by category|by segment|by region)\b", q):
            group_by = "total"
        return QueryPlan("revenue_analysis", metric="revenue", month=month, region=region,
                         category=category, view=view, group_by=group_by)

    if store_id and re.search(r"\b(gross|operating|profit|margin|performance|profitable)\b", q):
        view = "trend" if trend else "snapshot"
        return QueryPlan("profitability_analysis", metric="gross_margin" if "gross" in q or "margin" in q else "gross_profit",
                         store_id=store_id, month=month, view=view)
    return None


def plan_dict(plan: QueryPlan) -> dict[str, Any]:
    return asdict(plan)
