import json
import sys
import types
from types import SimpleNamespace

import pytest

from analytics import (
    cost_anomalies, price_scenario, profitability_analysis, revenue_analysis,
    store_comparison, store_directory,
)
from db import available_months, query_df
from semantic import deterministic_plan, resolve_store


def test_richer_synthetic_data_has_variation_across_stores_periods_and_categories():
    months = available_months()
    directory = store_directory()
    assert len(directory["stores"]) == 12
    assert len(months) == 11
    assert months[0] == "2026-11"
    df = query_df("SELECT month,store_id,category,revenue FROM store_financials")
    assert df.store_id.nunique() == 12
    assert df.category.nunique() == 3
    assert df.month.nunique() == 11
    assert df.revenue.nunique() > 100
    assert df.groupby("month").revenue.sum().nunique() > 5


def test_profitability_is_data_derived_and_has_findings_chart_and_evidence():
    result = profitability_analysis("S001", "2026-10")
    assert round((result["revenue"] - result["cogs"]) / result["revenue"] * 100, 2) == result["gross_margin_pct"]
    assert result["gross_margin_target_pct"] is None
    assert len(result["category_breakdown"]) == 3
    assert result["findings"]
    assert result["visualization"]["kind"] == "bar"
    assert result["visualization"]["data"] == result["category_breakdown"]
    assert result["evidence"]["evidence_id"].startswith("EVD-")


def test_profitability_trend_chart_uses_all_real_periods():
    result = profitability_analysis("S001", view="trend")
    chart = result["visualization"]
    assert chart["kind"] == "line"
    assert len(chart["data"]) == 11
    assert chart["data"][0]["month"] == "2026-01"
    assert chart["data"][-1]["month"] == "2026-11"


def test_revenue_variance_reconciles_and_negative_contributors_are_negative():
    result = revenue_analysis("2026-10", region="South")
    assert round(result["revenue"] - result["plan_revenue"], 2) == result["variance"]
    assert all(row["variance"] < 0 for row in result["negative_variance_contributors"])
    assert result["visualization"]["data"]


def test_revenue_breakdown_changes_group_and_chart_with_query():
    category = revenue_analysis("2026-10", region="South", view="breakdown", group_by="category")
    segment = revenue_analysis("2026-10", region="South", view="breakdown", group_by="segment")
    assert {row["category"] for row in category["group_breakdown"]} == {"Apparel", "Home", "Electronics"}
    assert {row["customer_segment"] for row in segment["group_breakdown"]} == {"18-24", "25-34", "35-54", "55+"}
    assert category["visualization"]["title"] != segment["visualization"]["title"]


def test_revenue_trend_uses_monthly_data_and_actual_plan_series():
    result = revenue_analysis(region="South", view="trend", group_by="total")
    chart = result["visualization"]
    assert chart["kind"] == "line"
    assert len(chart["data"]) == 11
    assert {"revenue", "plan_revenue"}.issubset(chart["data"][0])


def test_revenue_trend_by_category_returns_separate_actual_plan_series():
    result = revenue_analysis(region="South", view="trend", group_by="category")
    data = result["visualization"]["data"]
    assert {"Apparel · Actual", "Apparel · Plan"}.issubset({row["series"] for row in data})


def test_cost_peer_cohort_excludes_subject_and_has_financially_varied_rates():
    result = cost_anomalies("2026-10")
    spend = cost_anomalies("2026-10", region="South", view="spend_breakdown")
    assert "subject store is excluded" in result["method"]
    assert all(row["peer_count"] >= 2 for row in result["anomalies"])
    assert result["visualization"]["data"]
    assert spend["visualization"]["kind"] == "donut"
    assert spend["cost_summary"]


def test_price_scenario_arithmetic_and_chart():
    result = price_scenario("Apparel", 5, -3.2, "2026-10")
    assert result["scenario_revenue"] > 0
    assert round(result["scenario_revenue"] - result["baseline_revenue"], 2) == result["revenue_change"]
    assert len(result["visualization"]["data"]) == 2


def test_price_scenario_rejects_nan_and_ranges():
    with pytest.raises(ValueError):
        price_scenario("Apparel", float("nan"), 0, "2026-10")
    with pytest.raises(ValueError):
        price_scenario("Apparel", 5, -95, "2026-10")


def test_store_comparison_supports_peer_group_and_explicit_ids():
    flagship = store_comparison(store_format="Flagship", month="2026-10", metric="gross_margin")
    explicit = store_comparison(store_ids=["S001", "S005"], month="2026-10", metric="gross_margin")
    assert len(flagship["stores"]) >= 3
    assert {r["store_id"] for r in explicit["stores"]} == {"S001", "S005"}
    assert flagship["visualization"]["data"]


def test_unknown_store_fails_and_directory_lists_twelve():
    with pytest.raises(ValueError):
        profitability_analysis("S999", "2026-10")
    assert len(store_directory()["stores"]) == 12


@pytest.mark.parametrize("question,expected", [
    ("Why is S001's gross margin below target in October 2026?", "profitability_analysis"),
    ("Analyse Bengaluru Central gross profitability for October 2026", "profitability_analysis"),
    ("Show gross profitability for Bangalore Central in 2026-10", "profitability_analysis"),
    ("Compare sales against budget in South for October 2026", "revenue_analysis"),
    ("How did South region turnover perform versus plan in 2026-10?", "revenue_analysis"),
    ("Find unusually high labor costs in October 2026", "cost_anomalies"),
    ("Screen stores with elevated rent expenses for 2026-10", "cost_anomalies"),
    ("Show the South region revenue trend by category", "revenue_analysis"),
])
def test_semantic_phrasings_resolve_expected_workflow(question, expected):
    plan = deterministic_plan(question)
    assert plan and plan.intent == expected


def test_semantic_store_alias_resolution():
    assert resolve_store("Bangalore Central")[0] == "S001"
    assert resolve_store("BLR Central")[0] == "S001"


def test_ambiguous_margin_requires_clarification():
    plan = deterministic_plan("Show me the margin for S001")
    assert plan.intent == "clarify"


def test_net_income_is_not_guessed():
    plan = deterministic_plan("What is the bottom line for S001?")
    assert plan.intent == "clarify"
    assert "net-income" in plan.clarification or "net income" in plan.clarification


def test_price_scenario_requires_both_assumptions():
    plan = deterministic_plan("Model a 5% price increase in Apparel")
    assert plan.intent == "clarify"


def test_price_scenario_semantics():
    plan = deterministic_plan("Model a 5% price increase in Apparel with a 3.2% volume decline")
    assert plan.intent == "price_scenario"
    assert plan.volume_change_pct == -3.2


def test_explicit_two_store_comparison_is_not_treated_as_ambiguous_entity():
    plan = deterministic_plan("Compare S001 and S005 gross margin in October 2026")
    assert plan.intent == "store_comparison"
    assert set(plan.store_ids) == {"S001", "S005"}


def test_tool_boundary_rejects_unknown_arguments_and_tools():
    from agent import _dispatch
    with pytest.raises(ValueError):
        _dispatch("profitability_analysis", {"store_id": "S001", "raw_sql": "DROP TABLE store_financials"})
    with pytest.raises(ValueError):
        _dispatch("arbitrary_sql", {})


def test_tool_boundary_rejects_invalid_scenario_values():
    from agent import _dispatch
    with pytest.raises(ValueError):
        _dispatch("price_scenario", {"category": "Apparel", "price_increase_pct": float("inf"), "volume_change_pct": 0})


def test_agent_local_fallback_is_explicitly_not_gemini(monkeypatch):
    import agent
    monkeypatch.setattr(agent, "GEMINI_API_KEY", "")
    result = agent.ask_cfo("Show S001 gross margin for October 2026")
    assert result["llm_used"] is False
    assert result["provider"] == "local analytics only"
    assert "Gemini was not used" in result["answer"]
    assert result["visualizations"]


def test_agent_uses_gemini_for_tool_selection_and_synthesis(monkeypatch):
    import agent
    monkeypatch.setattr(agent, "GEMINI_API_KEY", "test-key")
    calls = []

    tool_call = SimpleNamespace(
        id="call_1",
        function=SimpleNamespace(name="profitability_analysis", arguments=json.dumps({"store_id": "S001", "month": "2026-10", "view": "snapshot"})),
    )
    assistant_tool_message = SimpleNamespace(
        tool_calls=[tool_call],
        content=None,
        model_dump=lambda exclude_none=True: {"role": "assistant", "tool_calls": [{"id": "call_1", "type": "function", "function": {"name": "profitability_analysis", "arguments": tool_call.function.arguments}}]},
    )
    assistant_final_message = SimpleNamespace(tool_calls=None, content="**Executive readout:** Gemini-grounded interpretation from returned tool data.")

    class FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            message = assistant_tool_message if len(calls) == 1 else assistant_final_message
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=FakeCompletions())

    fake_module = types.SimpleNamespace(OpenAI=FakeOpenAI)
    monkeypatch.setitem(sys.modules, "openai", fake_module)
    result = agent.ask_cfo("Why is Bengaluru Central's gross margin different in October 2026?")
    assert result["llm_used"] is True
    assert result["llm_calls"] == 2
    assert result["model"] == agent.GEMINI_MODEL
    assert len(result["traces"]) == 1
    assert result["visualizations"]
    assert any(message["role"] == "tool" for message in calls[1]["messages"])


def test_cost_question_can_filter_a_single_cost_line():
    result = cost_anomalies("2026-10", cost_type="labor", view="peer_screen")
    assert result["cost_type"] == "labor"
    assert {row["cost_type"] for row in result["comparison_sample"]} == {"labor"}
    assert len(result["cost_summary"]) == 1
    assert result["cost_summary"][0]["cost_type"] == "labor"


def test_revenue_commentary_never_calls_negative_variance_positive():
    result = revenue_analysis("2026-10", region="South", view="breakdown", group_by="category")
    assert all(row["variance"] < 0 for row in result["group_breakdown"])
    assert any("No group exceeded plan" in finding for finding in result["findings"])
    assert not any("Highest positive variance" in finding for finding in result["findings"])


def test_semantic_cost_question_preserves_requested_cost_type():
    assert deterministic_plan("Which stores have unusually high labor costs in October 2026?").cost_type == "labor"
    assert deterministic_plan("Show me the rent expense screening").cost_type == "rent"
    assert deterministic_plan("Analyze utilities costs").cost_type == "utilities"


def test_multi_store_aliases_resolve_for_a_comparison_request():
    plan = deterministic_plan("Compare Bengaluru Central and Delhi South gross margin in October 2026")
    assert plan.intent == "store_comparison"
    assert set(plan.store_ids) == {"S001", "S005"}


def test_cost_peer_screen_can_focus_on_one_store_and_keep_peer_cohort():
    result = cost_anomalies("2026-10", store_id="S001", cost_type="rent")
    assert result["store_id"] == "S001"
    assert all(row["store_id"] == "S001" for row in result["comparison_sample"])
    assert all(row["cost_type"] == "rent" for row in result["comparison_sample"])
    assert all(row["peer_count"] >= 2 for row in result["comparison_sample"])


def test_store_specific_cost_peer_question_routes_to_cost_screen_not_revenue_comparison():
    plan = deterministic_plan("How does S001 rent cost compare with peer stores in October 2026?")
    assert plan.intent == "cost_anomalies"
    assert plan.store_id == "S001"
    assert plan.cost_type == "rent"


def test_cost_cohort_question_can_filter_a_store_format():
    result = cost_anomalies("2026-10", store_format="Flagship", cost_type="utilities")
    assert all(row["store_format"] == "Flagship" for row in result["comparison_sample"])
    assert {row["cost_type"] for row in result["comparison_sample"]} == {"utilities"}


def test_profitability_trend_includes_period_change_finding():
    result = profitability_analysis("S001", view="trend")
    assert any("Gross margin moved" in finding for finding in result["findings"])


def test_public_agent_entrypoint_converts_unexpected_preflight_error_to_structured_result(monkeypatch):
    import agent

    def fail_preflight(_question):
        raise RuntimeError("simulated unexpected preflight failure")

    monkeypatch.setattr(agent, "deterministic_plan", fail_preflight)
    result = agent.ask_cfo("Please analyze this question")

    assert result["status"] == "internal_error"
    assert result["request_id"]
    assert "Reference:" in result["answer"]
    assert result["visualizations"] == []


def test_financial_answer_is_not_accepted_when_all_tool_calls_fail(monkeypatch):
    import agent
    monkeypatch.setattr(agent, "GEMINI_API_KEY", "test-key")
    bad_call = SimpleNamespace(
        id="bad_call",
        function=SimpleNamespace(name="dynamic_analytics_query", arguments=json.dumps({"metrics": ["not_approved"], "dimensions": ["region"]})),
    )
    assistant_tool = SimpleNamespace(
        tool_calls=[bad_call], content=None,
        model_dump=lambda exclude_none=True: {"role": "assistant", "tool_calls": []},
    )
    unsupported_answer = SimpleNamespace(tool_calls=None, content="S001 made $9 million net income.")

    class FakeCompletions:
        def __init__(self): self.count = 0
        def create(self, **kwargs):
            self.count += 1
            return SimpleNamespace(choices=[SimpleNamespace(message=assistant_tool if self.count == 1 else unsupported_answer)])
    class FakeOpenAI:
        def __init__(self, **kwargs): self.chat = SimpleNamespace(completions=FakeCompletions())
    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=FakeOpenAI))

    result = agent.ask_cfo("Compare revenue, gross profit and labor expense by region and category for October 2026.")
    assert result["status"] == "retrieval_not_completed"
    assert result["traces"] and result["traces"][0]["status"] == "error"
    assert "will not provide an unsupported financial answer" in result["answer"]
    assert "9 million" not in result["answer"]


def test_successful_financial_retrieval_survives_gemini_synthesis_failure(monkeypatch):
    import agent
    monkeypatch.setattr(agent, "GEMINI_API_KEY", "test-key")
    call = SimpleNamespace(
        id="good_call",
        function=SimpleNamespace(name="profitability_analysis", arguments=json.dumps({"store_id": "S001", "month": "2026-10", "view": "snapshot"})),
    )
    assistant_tool = SimpleNamespace(
        tool_calls=[call], content=None,
        model_dump=lambda exclude_none=True: {"role": "assistant", "tool_calls": [{"id": "good_call", "type": "function", "function": {"name": "profitability_analysis", "arguments": call.function.arguments}}]},
    )
    class FakeCompletions:
        def __init__(self): self.count = 0
        def create(self, **kwargs):
            self.count += 1
            if self.count == 1:
                return SimpleNamespace(choices=[SimpleNamespace(message=assistant_tool)])
            raise RuntimeError("simulated synthesis transport failure")
    class FakeOpenAI:
        def __init__(self, **kwargs): self.chat = SimpleNamespace(completions=FakeCompletions())
    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=FakeOpenAI))

    result = agent.ask_cfo("Show S001 gross margin for October 2026")
    assert result["status"] == "synthesis_fallback"
    assert result["traces"] and result["traces"][0]["status"] == "success"
    assert result["visualizations"]
    assert "Gemini retrieved the financial evidence" in result["answer"]
