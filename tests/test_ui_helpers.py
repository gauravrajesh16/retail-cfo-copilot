import logging

from ui_helpers import render_optional_charts


def test_optional_chart_failure_does_not_abort_later_charts_or_answer():
    rendered = []
    warnings = []

    def renderer(chart, chart_key):
        if chart.get("bad"):
            raise ValueError("plotly rejected this chart")
        rendered.append((chart["name"], chart_key))

    failures = render_optional_charts(
        [{"bad": True}, {"name": "valid chart"}],
        renderer,
        warnings.append,
        logging.getLogger("test-ui"),
        request_id="test-request",
    )

    assert failures == 1
    assert rendered == [("valid chart", "chart-chart-2")]
    assert len(warnings) == 1
    assert "financial answer is available" in warnings[0]


def test_non_object_chart_isolated_as_optional_render_failure():
    warnings = []
    failures = render_optional_charts(
        ["not-a-chart-object"], lambda chart, chart_key: None, warnings.append,
        logging.getLogger("test-ui"), "test-request",
    )
    assert failures == 1
    assert warnings
