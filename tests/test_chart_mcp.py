"""Tests for the Charts MCP server and renderers."""

from __future__ import annotations

from typing import Any

import altair as alt
from chart_mcp.render import to_altair
from chart_mcp.server import (
    build_bar_chart,
    build_line_chart,
    build_pie_chart,
)

from finance_agent.models import ChartSpec

# Sample finance-shaped rows.
_SPEND_BY_CATEGORY = [
    {"category": "Food & Groceries", "amount": 420.0},
    {"category": "Transport", "amount": 180.0},
    {"category": "Entertainment", "amount": 95.5},
]
_SPEND_BY_WEEK = [
    {"week": "W1", "spend": 120.5, "budget": 150.0},
    {"week": "W2", "spend": 98.0, "budget": 150.0},
    {"week": "W3", "spend": 210.3, "budget": 150.0},
]


def _fn(tool: Any) -> Any:
    """Return the underlying callable of a FastMCP-decorated tool."""
    return getattr(tool, "fn", tool)


def test_build_bar_chart_validates_as_spec() -> None:
    out = _fn(build_bar_chart)(
        title="Spend vs budget by week",
        rows=_SPEND_BY_WEEK,
        x_key="week",
        series=["spend", "budget"],
    )
    spec = ChartSpec.model_validate(out)
    assert spec.kind == "bar"
    assert spec.x_key == "week"
    assert spec.series == ["spend", "budget"]
    assert spec.data == _SPEND_BY_WEEK


def test_build_line_chart_validates_as_spec() -> None:
    out = _fn(build_line_chart)(
        title="Spend by week",
        rows=_SPEND_BY_WEEK,
        x_key="week",
        series=["spend"],
    )
    spec = ChartSpec.model_validate(out)
    assert spec.kind == "line"
    assert spec.series == ["spend"]


def test_build_pie_chart_validates_as_spec() -> None:
    out = _fn(build_pie_chart)(
        title="Spend by category",
        rows=_SPEND_BY_CATEGORY,
        value_key="amount",
        name_key="category",
    )
    spec = ChartSpec.model_validate(out)
    assert spec.kind == "pie"
    assert spec.value_key == "amount"
    assert spec.name_key == "category"


def test_to_altair_smoke_all_kinds() -> None:
    specs = [
        ChartSpec(
            kind="bar",
            title="Bar",
            data=_SPEND_BY_WEEK,
            x_key="week",
            series=["spend", "budget"],
        ),
        ChartSpec(
            kind="line",
            title="Line",
            data=_SPEND_BY_WEEK,
            x_key="week",
            series=["spend"],
        ),
        ChartSpec(
            kind="pie",
            title="Pie",
            data=_SPEND_BY_CATEGORY,
            value_key="amount",
            name_key="category",
        ),
    ]
    for spec in specs:
        chart = to_altair(spec)
        assert isinstance(chart, alt.Chart)
        # Confirms the chart is serializable (Streamlit renders via this path).
        assert chart.to_dict()
