"""Headless Streamlit contract tests; real rendering is covered by local manual startup."""
import runpy
import sys
import types
from contextlib import nullcontext


class _SessionState(dict):
    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError as exc:
            raise AttributeError(key) from exc

    def __setattr__(self, key, value):
        self[key] = value


class _FakeStreamlit(types.ModuleType):
    def __init__(self, prompt=None):
        super().__init__("streamlit")
        self.session_state = _SessionState()
        self.sidebar = self
        self.prompt = prompt
        self.markdowns = []
        self.captions = []
        self.warnings = []
        self.errors = []
        self.figures = []
        self.active_chart_keys = []
        self.all_chart_keys = []
        self.fail_next_plotly = 0

    def __enter__(self): return self
    def __exit__(self, *args): return False
    def set_page_config(self, **kwargs): pass
    def markdown(self, value, **kwargs): self.markdowns.append(str(value))
    def header(self, *args, **kwargs): pass
    def subheader(self, *args, **kwargs): pass
    def title(self, *args, **kwargs): pass
    def caption(self, value, **kwargs): self.captions.append(str(value))
    def divider(self): pass
    def metric(self, *args, **kwargs): pass
    def button(self, *args, **kwargs): return False
    def chat_input(self, *args, **kwargs):
        prompt, self.prompt = self.prompt, None
        return prompt
    def chat_message(self, *args, **kwargs): return nullcontext()
    def spinner(self, *args, **kwargs): return nullcontext()
    def expander(self, *args, **kwargs): return nullcontext()
    def columns(self, count, **kwargs): return [self for _ in range(count)]
    def success(self, *args, **kwargs): pass
    def warning(self, value, **kwargs): self.warnings.append(str(value))
    def error(self, value, **kwargs): self.errors.append(str(value))
    def plotly_chart(self, figure, **kwargs):
        key = kwargs.get("key")
        if not key:
            raise RuntimeError("A unique Streamlit chart key is required")
        if key in self.active_chart_keys:
            raise RuntimeError(f"Duplicate Streamlit chart key: {key}")
        if self.fail_next_plotly:
            self.fail_next_plotly -= 1
            raise RuntimeError("Simulated transient Plotly component failure")
        self.active_chart_keys.append(key)
        self.all_chart_keys.append(key)
        self.figures.append(figure)

    def begin_run(self, prompt=None):
        # Streamlit rebuilds the element registry on every script rerun.
        self.prompt = prompt
        self.active_chart_keys = []
        self.warnings = []
        self.errors = []
    def json(self, *args, **kwargs): pass
    def rerun(self): pass


def _load_app(monkeypatch, fake_st):
    monkeypatch.setitem(sys.modules, "streamlit", fake_st)
    return runpy.run_path("app.py", run_name="retail_cfo_app_test")


def test_streamlit_app_loads_and_renders_multimetric_line_chart(monkeypatch):
    fake_st = _FakeStreamlit()
    app_namespace = _load_app(monkeypatch, fake_st)

    app_namespace["render_chart"]({
        "kind": "line",
        "title": "Revenue and gross profit by month and region",
        "data": [
            {"month": "2026-09", "region": "North", "revenue": 100, "gross_profit": 40},
            {"month": "2026-09", "region": "South", "revenue": 120, "gross_profit": 50},
            {"month": "2026-10", "region": "North", "revenue": 110, "gross_profit": 44},
            {"month": "2026-10", "region": "South", "revenue": 130, "gross_profit": 56},
        ],
        "x": "month", "y": ["revenue", "gross_profit"], "color": "region",
        "x_label": "Month", "y_label": "USD",
    }, chart_key="test-multimetric-line")
    assert len(fake_st.figures) == 1
    assert not fake_st.errors


def test_streamlit_app_labels_synthesis_fallback_without_generic_error(monkeypatch):
    import agent
    monkeypatch.setattr(agent, "ask_cfo", lambda *args, **kwargs: {
        "answer": "Verified evidence summary.", "traces": [], "visualizations": [],
        "model": "gemini-3.5-flash-lite", "provider": "Google Gemini API",
        "llm_used": True, "llm_calls": 2, "request_id": "test-reference",
        "status": "synthesis_fallback", "error_type": "TimeoutError",
    })
    fake_st = _FakeStreamlit(prompt="Compare revenue, gross profit and labor by region and category.")
    _load_app(monkeypatch, fake_st)

    assert any("Verified evidence summary." in item for item in fake_st.markdowns)
    assert any("deterministic summary of the returned evidence" in item for item in fake_st.captions)
    assert not fake_st.errors


def _same_chart_result():
    return {
        "answer": "Revenue by region is available from the validated query results.",
        "traces": [],
        "visualizations": [{
            "kind": "bar",
            "title": "Revenue by region",
            "data": [
                {"region": "North", "revenue": 100.0},
                {"region": "South", "revenue": 120.0},
            ],
            "x": "region", "y": "revenue", "x_label": "Region", "y_label": "Revenue ($)",
        }],
        "model": "gemini-3.5-flash-lite", "provider": "Google Gemini API",
        "llm_used": True, "llm_calls": 2, "request_id": "chart-test-request",
        "status": "success",
    }


def test_repeated_and_semantically_equivalent_questions_get_unique_chart_keys(monkeypatch):
    import agent
    seen_questions = []

    def answer(question, **kwargs):
        seen_questions.append(question)
        return _same_chart_result()

    monkeypatch.setattr(agent, "ask_cfo", answer)
    fake_st = _FakeStreamlit(prompt="Compare revenue by region.")
    _load_app(monkeypatch, fake_st)
    first_message = [m for m in fake_st.session_state.messages if m["role"] == "assistant"][0]
    first_key = first_message["message_id"] + "-chart-1"

    # A new query with equivalent analytical intent produces the same chart spec.
    # On a real Streamlit rerun, the previous chart is redrawn before the new one.
    fake_st.begin_run(prompt="Show regional revenue comparison.")
    _load_app(monkeypatch, fake_st)

    assistant_messages = [m for m in fake_st.session_state.messages if m["role"] == "assistant"]
    assert seen_questions == ["Compare revenue by region.", "Show regional revenue comparison."]
    assert len(assistant_messages) == 2
    assert all(message["visualizations"] for message in assistant_messages)
    assert len(fake_st.active_chart_keys) == 2
    assert len(set(fake_st.active_chart_keys)) == 2
    assert fake_st.active_chart_keys[0] == first_key
    assert assistant_messages[0]["message_id"] != assistant_messages[1]["message_id"]


def test_transient_chart_failure_keeps_spec_and_retries_on_next_rerun(monkeypatch):
    import agent
    monkeypatch.setattr(agent, "ask_cfo", lambda *args, **kwargs: _same_chart_result())
    fake_st = _FakeStreamlit(prompt="Compare revenue by region.")
    fake_st.fail_next_plotly = 1
    _load_app(monkeypatch, fake_st)

    assistant_message = [m for m in fake_st.session_state.messages if m["role"] == "assistant"][0]
    expected_key = assistant_message["message_id"] + "-chart-1"
    assert assistant_message["visualizations"], "A failed optional render must not erase saved chart data"
    assert expected_key in fake_st.session_state.chart_render_warnings
    assert sum("chart 1 could not be displayed" in item for item in fake_st.warnings) == 1

    fake_st.begin_run()
    _load_app(monkeypatch, fake_st)

    assert fake_st.active_chart_keys == [expected_key]
    assert expected_key not in fake_st.session_state.chart_render_warnings
    assert assistant_message["visualizations"]


def test_all_supported_analytics_chart_shapes_render_with_real_plotly(monkeypatch):
    fake_st = _FakeStreamlit()
    app_namespace = _load_app(monkeypatch, fake_st)

    from analytics import (
        cost_anomalies,
        price_scenario,
        profitability_analysis,
        revenue_analysis,
        store_comparison,
    )
    from query_engine import execute_dynamic_query

    chart_specs = [
        profitability_analysis("S001", view="trend")["visualization"],
        revenue_analysis(view="trend", group_by="total")["visualization"],
        revenue_analysis(view="trend", group_by="region")["visualization"],
        revenue_analysis(view="snapshot", group_by="store")["visualization"],
        cost_anomalies(view="spend_breakdown")["visualization"],
        cost_anomalies(view="spend_breakdown", cost_type="labor")["visualization"],
        price_scenario("Apparel", 5.0, -3.2)["visualization"],
        store_comparison(store_ids=["S001", "S005"])["visualization"],
        execute_dynamic_query(
            metrics=["revenue", "gross_profit"],
            dimensions=["month", "region"],
            month_from="2026-01", month_to="2026-11",
        )["visualization"],
        execute_dynamic_query(
            metrics=["inventory_value", "on_hand_units"],
            dimensions=["store", "category"],
            month_from="2026-10", month_to="2026-10",
        )["visualization"],
    ]

    for index, spec in enumerate(chart_specs, start=1):
        assert spec and spec["data"]
        app_namespace["render_chart"](spec, chart_key=f"analytics-shape-{index}")

    assert len(fake_st.figures) == len(chart_specs)
    assert len(set(fake_st.active_chart_keys)) == len(chart_specs)
