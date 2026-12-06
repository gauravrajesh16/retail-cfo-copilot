"""Small UI safety helpers; kept Streamlit-independent for unit testing."""
from __future__ import annotations
from collections.abc import Callable, Iterable
import logging
from typing import Any


def render_optional_charts(
    charts: Iterable[dict[str, Any]],
    renderer: Callable[[dict[str, Any], str], None],
    warning: Callable[[str], None],
    logger: logging.Logger,
    request_id: str = "unknown",
    *,
    key_prefix: str = "chart",
    warned_chart_keys: set[str] | None = None,
) -> int:
    """Render each chart with a stable, unique Streamlit element key.

    Identical chart specs can occur in multiple chat messages when a question is
    repeated. Message-scoped keys prevent Streamlit duplicate-element errors and
    remain stable across reruns so each saved chart is redrawn with the same key.

    Failed chart specs are retained by the caller and retried on the next rerun.
    Warnings/logs are emitted once per failing key until a render succeeds.
    """
    failures = 0
    warned_chart_keys = warned_chart_keys if warned_chart_keys is not None else set()
    for index, chart in enumerate(charts or [], start=1):
        chart_key = f"{key_prefix}-chart-{index}"
        try:
            if not isinstance(chart, dict):
                raise TypeError("Chart specification must be an object.")
            renderer(chart, chart_key)
            warned_chart_keys.discard(chart_key)
        except Exception:
            failures += 1
            if chart_key not in warned_chart_keys:
                logger.exception(
                    "Optional chart rendering failed request_id=%s chart_key=%s chart_index=%s",
                    request_id, chart_key, index,
                )
                warning(
                    f"The financial answer is available, but chart {index} could not be displayed. "
                    "Its saved chart data will be retried automatically on the next app rerun; "
                    "see the server log for the first diagnostic."
                )
                warned_chart_keys.add(chart_key)
    return failures
