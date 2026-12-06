import pytest
from query_engine import build_query_plan, execute_dynamic_query, QueryPlanError
from semantic_catalog import discover_schema


def test_runtime_schema_discovery_exposes_star_schema_and_relationships():
    catalog = discover_schema()
    assert {"fact_sales", "fact_budget", "fact_operating_expense", "fact_inventory",
            "dim_store", "dim_product", "dim_customer_segment", "dim_date"}.issubset(catalog["tables"])
    assert catalog["currency"] == "USD"
    assert any(j["to"] == "dim_store" for j in catalog["approved_joins"])


def test_dynamic_query_joins_sales_budget_and_store_dimensions():
    result = execute_dynamic_query(
        metrics=["revenue", "plan_revenue", "revenue_variance", "gross_margin_pct"],
        dimensions=["region", "category"], filters={"region":"South"}, month_from="2026-10", month_to="2026-10")
    assert result["returned_rows"] == 3
    assert all(r["region"] == "South" for r in result["rows"])
    assert {"revenue", "plan_revenue", "revenue_variance", "gross_margin_pct"}.issubset(result["rows"][0])
    assert result["query_plan"]["required_tables"] == ["fact_budget", "fact_sales"]
    assert result["visualization"]["kind"] == "bar"


def test_dynamic_query_time_dimension_selects_line_chart():
    result = execute_dynamic_query(metrics=["revenue", "plan_revenue"], dimensions=["month"], filters={"store_id":"S001"})
    assert result["visualization"]["kind"] == "line"
    assert len(result["rows"]) == 11


def test_dynamic_query_supports_inventory_fact_and_different_grain():
    result = execute_dynamic_query(metrics=["inventory_value", "on_hand_units"], dimensions=["category", "region"], month_from="2026-10", month_to="2026-10")
    assert result["returned_rows"] == 9
    assert "fact_inventory" in result["query_plan"]["required_tables"]
    assert result["query_plan"]["grain"] == "store × month × product"


def test_inventory_and_sales_mixed_grain_is_rejected():
    with pytest.raises(QueryPlanError, match="grains differ"):
        build_query_plan(["revenue", "inventory_value"], ["region"])


def test_inventory_cannot_be_grouped_by_customer_segment():
    with pytest.raises(QueryPlanError, match="customer-segment grain"):
        build_query_plan(["inventory_value"], ["customer_segment"])


@pytest.mark.parametrize("metrics", [["DROP TABLE fact_sales"], ["revenue", "revenue"], [], ["revenue", "bogus"]])
def test_dynamic_query_rejects_unapproved_metrics(metrics):
    with pytest.raises((QueryPlanError, ValueError)):
        build_query_plan(metrics)


def test_dynamic_query_rejects_unsafe_filters_and_period_order():
    with pytest.raises(QueryPlanError):
        build_query_plan(["revenue"], filters={"region":"South' OR 1=1 --"})
    with pytest.raises(QueryPlanError):
        build_query_plan(["revenue"], month_from="2026-10", month_to="2026-02")


def test_snapshot_dynamic_query_defaults_to_latest_complete_period():
    result = execute_dynamic_query(metrics=["revenue"], dimensions=["category"])
    assert result["query_plan"]["month_from"] == "2026-11"
    assert result["query_plan"]["month_to"] == "2026-11"


def test_usd_currency_values_are_stored_in_star_facts():
    result = execute_dynamic_query(metrics=["revenue"], dimensions=["region"], month_from="2026-11", month_to="2026-11")
    assert all(row["revenue"] > 0 for row in result["rows"])
    # The synthetic monthly chain total is expressed in dollars, not legacy rupee-scale values.
    assert sum(row["revenue"] for row in result["rows"]) < 200_000


def test_agent_dynamic_query_tool_is_allowlisted_and_dispatchable():
    from agent import _dispatch, _tools
    names = {item["function"]["name"] for item in _tools()}
    assert {"schema_discovery", "dynamic_analytics_query"}.issubset(names)
    result = _dispatch("dynamic_analytics_query", {"metrics":["revenue"],"dimensions":["region"],"month_from":"2026-10","month_to":"2026-10"})
    assert result["returned_rows"] == 3
    schema = _dispatch("schema_discovery", {})
    assert "fact_sales" in schema["schema"]["tables"]


def test_semantic_router_leaves_inventory_and_custom_multi_metric_to_dynamic_planner():
    from semantic import deterministic_plan
    assert deterministic_plan("Show inventory value and stock on hand by category") is None
    assert deterministic_plan("Compare revenue, gross margin and labor cost by region and category") is None
    assert deterministic_plan("Show revenue versus plan in South for October 2026").intent == "revenue_analysis"


def test_data_quality_audit_passes_all_demo_warehouse_checks():
    from data_quality import run_data_quality_checks
    result = run_data_quality_checks()
    assert result["overall_status"] == "PASS"
    assert result["checks_passed"] == result["checks_total"]
    assert result["currency"] == "USD"


def test_data_quality_tool_is_exposed_to_gemini():
    from agent import _tools, _dispatch
    names = {item["function"]["name"] for item in _tools()}
    assert "data_quality_check" in names
    assert _dispatch("data_quality_check", {})["overall_status"] == "PASS"


def test_quarterly_grouping_uses_full_available_history():
    result = execute_dynamic_query(metrics=["revenue"], dimensions=["quarter", "region"])
    assert {row["quarter"] for row in result["rows"]} == {"Q1", "Q2", "Q3", "Q4"}
    assert result["query_plan"]["month_from"] is None


def test_query_df_connection_is_read_only():
    from db import query_df
    with pytest.raises(Exception):
        query_df("DELETE FROM fact_sales")


def test_gemini_agent_can_select_dynamic_multi_fact_tool_and_synthesize(monkeypatch):
    import json, sys, types, agent
    from types import SimpleNamespace
    monkeypatch.setattr(agent, "GEMINI_API_KEY", "test-key")
    calls = []
    args = {"metrics":["revenue","gross_margin_pct","labor"],"dimensions":["region","category"],
            "month_from":"2026-10","month_to":"2026-10"}
    tc = SimpleNamespace(id="dynamic_1", function=SimpleNamespace(name="dynamic_analytics_query", arguments=json.dumps(args)))
    assistant_tool = SimpleNamespace(tool_calls=[tc], content=None,
        model_dump=lambda exclude_none=True: {"role":"assistant","tool_calls":[{"id":"dynamic_1","type":"function","function":{"name":"dynamic_analytics_query","arguments":json.dumps(args)}}]})
    assistant_final = SimpleNamespace(tool_calls=None, content="The multi-table result shows the requested regional and category pattern.")
    class FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(message=assistant_tool if len(calls)==1 else assistant_final)])
    class FakeOpenAI:
        def __init__(self, **kwargs): self.chat=SimpleNamespace(completions=FakeCompletions())
    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=FakeOpenAI))
    result = agent.ask_cfo("Compare revenue, gross margin and labor cost by region and category in October 2026.")
    assert result["llm_used"] is True
    assert result["llm_calls"] == 2
    assert result["traces"][0]["tool"] == "dynamic_analytics_query"
    required = result["traces"][0]["result"]["query_plan"]["required_tables"]
    assert {"fact_sales", "fact_operating_expense"}.issubset(required)
    assert result["visualizations"][0]["data"]

@pytest.mark.parametrize("metrics", [
    ["inventory_value", "plan_revenue"],
    ["inventory_value", "labor"],
    ["inventory_value", "operating_profit_proxy"],
])
def test_inventory_cannot_mix_with_any_other_fact_family(metrics):
    with pytest.raises(QueryPlanError, match="grains differ"):
        build_query_plan(metrics, ["region"])


def test_dynamic_query_rejects_non_string_semantics_and_periods_cleanly():
    for invalid_metrics in ([1], [None], "revenue"):
        with pytest.raises(QueryPlanError):
            build_query_plan(invalid_metrics)
    with pytest.raises(QueryPlanError, match="month_from"):
        build_query_plan(["revenue"], month_from=202610)
