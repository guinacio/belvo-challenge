"""Tests for the Charts MCP server and renderers."""

from __future__ import annotations

from typing import Any

import altair as alt
import chart_mcp.render as render
import pytest
from chart_mcp.render import (
    PREFAB_AVAILABLE,
    render_cards_spec,
    render_dashboard_spec,
    render_table_spec,
    to_altair,
)
from chart_mcp.server import (
    build_bar_chart,
    build_card,
    build_dashboard,
    build_line_chart,
    build_pie_chart,
    build_table,
)

from finance_agent.models import (
    AlertSpec,
    BadgeSpec,
    CardSpec,
    ChartSpec,
    DashboardElement,
    DashboardSpec,
    ProgressSpec,
    SparklineSpec,
    TableColumn,
    TableSpec,
    TextSpec,
)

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
    # Donut by default: inner_radius flows from the tool into the spec.
    assert spec.inner_radius == 50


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


# --------------------------------------------------------------------------- #
# Cards & dashboards
# --------------------------------------------------------------------------- #


def test_build_card_derives_trend_from_delta() -> None:
    up = CardSpec.model_validate(_fn(build_card)(label="Income", value="R$ 5,000", delta="+12%"))
    down = CardSpec.model_validate(_fn(build_card)(label="Fees", value="R$ 30", delta="-R$ 3.00"))
    digit = CardSpec.model_validate(_fn(build_card)(label="Count", value="350", delta="350"))
    flat = CardSpec.model_validate(_fn(build_card)(label="Flat", value="0", delta="~ same"))
    none = CardSpec.model_validate(_fn(build_card)(label="Bare", value="R$ 10"))
    assert up.trend == "up"
    assert down.trend == "down"
    assert digit.trend == "up"
    assert flat.trend == "neutral"
    assert none.trend is None
    # Explicit trend/intent are passed through untouched.
    explicit = CardSpec.model_validate(
        _fn(build_card)(label="Spend", value="R$ 9", delta="+5%", trend="down", intent="negative")
    )
    assert explicit.trend == "down"
    assert explicit.intent == "negative"


def test_build_dashboard_validates_mixed_elements() -> None:
    elements = [
        {"card": {"label": "Net balance", "value": "R$ 15,080.00", "delta": "+R$ 1,200.00"}},
        {
            "chart": {
                "kind": "bar",
                "title": "Spend by week",
                "data": _SPEND_BY_WEEK,
                "x_key": "week",
                "series": ["spend"],
            },
            "span": 2,
        },
    ]
    out = _fn(build_dashboard)(elements=elements, title="Overview", columns=3)
    dash = DashboardSpec.model_validate(out)
    assert dash.title == "Overview"
    assert dash.columns == 3
    assert len(dash.elements) == 2
    assert dash.elements[0].card is not None
    assert dash.elements[0].card.label == "Net balance"
    assert dash.elements[1].chart is not None
    assert dash.elements[1].chart.kind == "bar"
    assert dash.elements[1].span == 2


def test_cardspec_and_dashboardspec_round_trip() -> None:
    card = CardSpec(
        label="Spend",
        value="R$ 3,000",
        delta="+10%",
        trend="up",
        intent="negative",
        description="vs last month",
    )
    assert CardSpec.model_validate(card.model_dump()) == card
    dash = DashboardSpec(
        title="Overview",
        columns=2,
        elements=[
            DashboardElement(card=card, span=1),
            DashboardElement(
                chart=ChartSpec(
                    kind="line",
                    title="Balance",
                    data=_SPEND_BY_WEEK,
                    x_key="week",
                    series=["spend"],
                ),
            ),
        ],
    )
    assert DashboardSpec.model_validate(dash.model_dump()) == dash


_CARDS = [
    CardSpec(label="Net balance", value="R$ 15,080.00", delta="+R$ 1,200.00", trend="up"),
    CardSpec(label="Spend", value="R$ 3,000", delta="+10%", trend="up", intent="negative"),
]
_DASHBOARD = DashboardSpec(
    title="Overview",
    columns=3,
    elements=[
        DashboardElement(card=_CARDS[0]),
        DashboardElement(
            chart=ChartSpec(
                kind="bar",
                title="Spend by week",
                data=_SPEND_BY_WEEK,
                x_key="week",
                series=["spend"],
            ),
            span=2,
        ),
    ],
)


@pytest.mark.skipif(not PREFAB_AVAILABLE, reason="prefab_ui not installed")
def test_render_cards_and_dashboard_return_html() -> None:
    cards_html = render_cards_spec(_CARDS)
    dash_html = render_dashboard_spec(_DASHBOARD)
    assert isinstance(cards_html, str) and cards_html
    assert isinstance(dash_html, str) and dash_html


def test_render_returns_none_without_prefab(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(render, "PREFAB_AVAILABLE", False)
    assert render_cards_spec(_CARDS) is None
    assert render_dashboard_spec(_DASHBOARD) is None


# --------------------------------------------------------------------------- #
# Tables, typography & progress
# --------------------------------------------------------------------------- #

_TABLE_COLUMNS = [
    {"key": "desc", "header": "Description"},
    {"key": "status", "header": "Status", "cell": "badge"},
    {"key": "used", "header": "Credit used", "cell": "progress", "width": "180px"},
    {"key": "trend", "header": "Trend", "cell": "sparkline"},
]
_TABLE_ROWS = [
    {
        "desc": "VIVO FIBRA",
        "status": {"label": "PROCESSED", "variant": "success"},
        "used": {"value": 62, "variant": "warning"},
        "trend": {"data": [10.0, 12.0, 9.0, 15.0], "variant": "info", "fill": True},
    },
    {
        "desc": "iFood",
        "status": {"label": "PENDING", "variant": "warning"},
        "used": {"value": 30, "variant": "success"},
        "trend": {"data": [4.0, 8.0, 6.0, 7.0]},
    },
]


def test_build_table_validates_as_spec() -> None:
    out = _fn(build_table)(
        columns=[
            {"key": "desc", "header": "Description"},
            {"key": "status", "header": "Status", "cell": "badge"},
            {"key": "used", "header": "Credit used", "cell": "progress"},
        ],
        rows=[
            {
                "desc": "VIVO FIBRA",
                "status": {"label": "PROCESSED", "variant": "success"},
                "used": {"value": 62, "variant": "warning"},
            }
        ],
        title="Recent",
        sortable=True,
    )
    spec = TableSpec.model_validate(out)
    assert spec.title == "Recent"
    assert spec.sortable is True
    assert [c.cell for c in spec.columns] == ["text", "badge", "progress"]
    assert spec.rows[0]["status"]["variant"] == "success"


def test_build_dashboard_accepts_table_text_progress() -> None:
    table = _fn(build_table)(columns=_TABLE_COLUMNS, rows=_TABLE_ROWS, title="Recent")
    elements = [
        {"text": {"text": "Overview", "variant": "h3"}},
        {"table": table, "span": 2},
        {"progress": {"value": 62, "variant": "warning", "label": "Credit used"}},
    ]
    out = _fn(build_dashboard)(elements=elements, title="Money", columns=2)
    dash = DashboardSpec.model_validate(out)
    assert dash.elements[0].text is not None
    assert dash.elements[0].text.variant == "h3"
    assert dash.elements[1].table is not None
    assert dash.elements[1].table.columns[1].cell == "badge"
    assert dash.elements[1].span == 2
    assert dash.elements[2].progress is not None
    assert dash.elements[2].progress.label == "Credit used"


def test_new_models_round_trip() -> None:
    badge = BadgeSpec(label="PROCESSED", variant="success")
    progress = ProgressSpec(value=62.0, variant="warning", label="Credit used")
    spark = SparklineSpec(data=[1.0, 2.0, 3.0], variant="info", fill=True)
    text = TextSpec(text="Overview", variant="h3", bold=True)
    table = TableSpec(
        title="Recent",
        columns=[TableColumn(key="status", header="Status", cell="badge")],
        rows=[{"status": {"label": "PROCESSED", "variant": "success"}}],
        sortable=True,
    )
    for model in (badge, progress, spark, text, table):
        assert type(model).model_validate(model.model_dump()) == model
    element = DashboardElement(table=table, text=text, progress=progress, span=2)
    assert DashboardElement.model_validate(element.model_dump()) == element


_RICH_DASHBOARD = DashboardSpec(
    title="Money overview",
    columns=2,
    elements=[
        DashboardElement(text=TextSpec(text="Recent activity", variant="h3")),
        DashboardElement(
            table=TableSpec(
                title="Recent transactions",
                columns=[TableColumn.model_validate(c) for c in _TABLE_COLUMNS],
                rows=_TABLE_ROWS,
                sortable=True,
            ),
            span=2,
        ),
        DashboardElement(progress=ProgressSpec(value=62.0, variant="warning", label="Credit used")),
    ],
)


@pytest.mark.skipif(not PREFAB_AVAILABLE, reason="prefab_ui not installed")
def test_render_dashboard_with_table_text_progress_returns_html() -> None:
    html = render_dashboard_spec(_RICH_DASHBOARD)
    assert isinstance(html, str) and html


@pytest.mark.skipif(not PREFAB_AVAILABLE, reason="prefab_ui not installed")
def test_render_table_spec_returns_html() -> None:
    table = TableSpec(
        title="Recent",
        columns=[TableColumn.model_validate(c) for c in _TABLE_COLUMNS],
        rows=_TABLE_ROWS,
    )
    html = render_table_spec(table)
    assert isinstance(html, str) and html


def test_render_table_returns_none_without_prefab(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(render, "PREFAB_AVAILABLE", False)
    table = TableSpec(
        columns=[TableColumn(key="desc", header="Description")],
        rows=[{"desc": "VIVO FIBRA"}],
    )
    assert render_table_spec(table) is None
    assert render_dashboard_spec(_RICH_DASHBOARD) is None


# --------------------------------------------------------------------------- #
# Alerts, separators, table interactivity & donuts
# --------------------------------------------------------------------------- #


def test_alertspec_round_trip() -> None:
    alert = AlertSpec(
        title="Budget alert",
        description="87% used",
        variant="warning",
        icon="triangle-alert",
    )
    assert AlertSpec.model_validate(alert.model_dump()) == alert
    # Defaults: variant "default", no description/icon.
    bare = AlertSpec(title="Heads up")
    assert bare.variant == "default"
    assert bare.description is None and bare.icon is None


def test_build_table_search_paginated_and_per_column_sortable() -> None:
    out = _fn(build_table)(
        columns=[
            {"key": "desc", "header": "Description", "sortable": True},
            {"key": "amount", "header": "Amount", "align": "right"},
        ],
        rows=[{"desc": "VIVO FIBRA", "amount": "R$ 119.90"}],
        title="Transactions",
        search=True,
        paginated=True,
        page_size=5,
    )
    spec = TableSpec.model_validate(out)
    assert spec.search is True
    assert spec.paginated is True
    assert spec.page_size == 5
    # Per-column override: first column sortable, second inherits table default (None).
    assert spec.columns[0].sortable is True
    assert spec.columns[1].sortable is None


def test_build_pie_chart_inner_radius_default_and_override() -> None:
    default = ChartSpec.model_validate(
        _fn(build_pie_chart)(
            title="Spend", rows=_SPEND_BY_CATEGORY, value_key="amount", name_key="category"
        )
    )
    assert default.inner_radius == 50
    solid = ChartSpec.model_validate(
        _fn(build_pie_chart)(
            title="Spend",
            rows=_SPEND_BY_CATEGORY,
            value_key="amount",
            name_key="category",
            inner_radius=0,
        )
    )
    assert solid.inner_radius == 0


def test_build_dashboard_accepts_alert_and_separator() -> None:
    elements = [
        {
            "alert": {
                "title": "Card near limit",
                "description": "87% used",
                "variant": "warning",
                "icon": "triangle-alert",
            }
        },
        {"separator": True},
        {"progress": {"value": 87, "variant": "warning", "label": "Credit used"}},
    ]
    out = _fn(build_dashboard)(elements=elements, title="Money", columns=1)
    dash = DashboardSpec.model_validate(out)
    assert dash.elements[0].alert is not None
    assert dash.elements[0].alert.variant == "warning"
    assert dash.elements[0].alert.icon == "triangle-alert"
    assert dash.elements[1].separator is True
    assert dash.elements[2].progress is not None


_ALERT_DASHBOARD = DashboardSpec(
    title="Risk overview",
    columns=2,
    elements=[
        DashboardElement(
            alert=AlertSpec(
                title="Card near limit",
                description="R$ 8,290 of R$ 9,500 used (87%).",
                variant="warning",
                icon="triangle-alert",
            )
        ),
        DashboardElement(separator=True),
        DashboardElement(
            table=TableSpec(
                title="Transactions",
                columns=[
                    TableColumn(key="desc", header="Description", sortable=True),
                    TableColumn(key="amount", header="Amount", align="right"),
                ],
                rows=[{"desc": "VIVO FIBRA", "amount": "R$ 119.90"}],
                search=True,
                paginated=True,
                page_size=5,
            ),
            span=2,
        ),
        DashboardElement(
            chart=ChartSpec(
                kind="pie",
                title="Spend by category",
                data=_SPEND_BY_CATEGORY,
                value_key="amount",
                name_key="category",
                inner_radius=50,
            ),
        ),
    ],
)


@pytest.mark.skipif(not PREFAB_AVAILABLE, reason="prefab_ui not installed")
def test_render_dashboard_with_alert_separator_donut_returns_html() -> None:
    html = render_dashboard_spec(_ALERT_DASHBOARD)
    assert isinstance(html, str) and html


def test_render_alert_dashboard_returns_none_without_prefab(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(render, "PREFAB_AVAILABLE", False)
    assert render_dashboard_spec(_ALERT_DASHBOARD) is None
