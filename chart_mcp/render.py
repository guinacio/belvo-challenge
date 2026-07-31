"""Render a :class:`finance_agent.models.ChartSpec` for the Streamlit UI.

Two renderers are provided:

* :func:`render_chart_spec` — the preferred entry point. When ``prefab_ui`` is
  installed it builds a :class:`prefab_ui.app.PrefabApp` and returns
  self-contained HTML (embed via ``st.iframe``). Otherwise it falls
  back to an :class:`altair.Chart`.
* :func:`to_altair` — always available; turns a spec into an ``altair.Chart``.
  Cheap because a spec is just plain data.

The spec is renderer-agnostic, so callers can branch on the return type:
``str`` means Prefab HTML, anything else is an Altair chart.
"""

from __future__ import annotations

import importlib.util
from functools import lru_cache
from typing import Any, cast

import altair as alt

from finance_agent.models import (
    AlertSpec,
    CardSpec,
    ChartSpec,
    DashboardSpec,
    ProgressSpec,
    TableSpec,
    TextSpec,
)

PREFAB_AVAILABLE: bool = importlib.util.find_spec("prefab_ui") is not None
"""True when ``prefab_ui`` can be imported (preferred renderer)."""

BELVO_CHART_COLORS: list[str] = [
    "#0663F9",  # blue (chart-1 / primary)
    "#D4FB50",  # lime accent (chart-2)
    "#FF6B4A",  # coral (chart-3)
    "#1E9E6A",  # green (chart-4)
    "#8B5CF6",  # violet (chart-5)
    "#F5B027",  # amber (chart-6)
]
"""Belvo categorical chart palette, in slice/series order."""

BELVO_SEMANTIC: dict[str, str] = {
    "primary": "#0663F9",
    "accent": "#D4FB50",
    "positive": "#1E9E6A",
    "negative": "#DC4640",
    "warning": "#E8920C",
    "info": "#0663F9",
}
"""Belvo brand + semantic colors mapped onto Prefab/shadcn theme variables."""

BELVO_SURFACE: str = "#FBFAF4"
"""Warm off-white canvas behind every visualization (matches the app background).

Prefab/shadcn paint the app canvas with ``background-color: var(--background)``; the
renderer's default is white. Overriding ``--background`` in the theme tints every
embedded viz so it blends with the page instead of showing as a white box. Cards keep
their own ``--card`` (white), so they still stand out against this surface."""


# CSS-variable overrides handed to Prefab's native Theme. Prefab is shadcn-based:
# chart slices read --chart-1..N and components read --primary/--accent/--success/
# --warning/--destructive/--info, so this rebrands pies, badges, progress and alerts.
_THEME_CSS: str = (
    "".join(f"--chart-{i}: {color};" for i, color in enumerate(BELVO_CHART_COLORS, start=1))
    + f"--primary: {BELVO_SEMANTIC['primary']};"
    + f"--ring: {BELVO_SEMANTIC['primary']};"
    + f"--accent: {BELVO_SEMANTIC['accent']};"
    + f"--success: {BELVO_SEMANTIC['positive']};"
    + f"--destructive: {BELVO_SEMANTIC['negative']};"
    + f"--warning: {BELVO_SEMANTIC['warning']};"
    + f"--info: {BELVO_SEMANTIC['info']};"
    + f"--background: {BELVO_SURFACE};"
    + "--border: #E4E1D8;"
    + "--radius: 12px;"
)


@lru_cache(maxsize=1)
def _belvo_theme() -> Any:
    """Return the Belvo Prefab ``Theme`` (built once).

    Uses Prefab's native theming (:class:`prefab_ui.themes.Theme`): ``light_css`` sets
    the brand + chart CSS variables and ``font`` / ``font_mono`` import the Belvo
    typefaces, so every ``PrefabApp`` rendered with this theme is Belvo-branded.
    """
    from prefab_ui.themes import Theme

    return Theme(font="Geist", font_mono="Geist Mono", light_css=_THEME_CSS)


def _melt(spec: ChartSpec, series: list[str]) -> tuple[list[dict[str, Any]], str, str]:
    """Long-format ``spec.data`` for multi-series Altair charts.

    Returns the melted rows plus the value and series column names.
    """
    x_key = spec.x_key or "x"
    rows: list[dict[str, Any]] = []
    for row in spec.data:
        for key in series:
            rows.append({x_key: row.get(x_key), "value": row.get(key), "series": key})
    return rows, "value", "series"


def to_altair(spec: ChartSpec) -> alt.Chart:
    """Render ``spec`` as an Altair chart (the prefab-free fallback).

    Supports ``bar``, ``line`` and ``pie`` kinds. Multi-series bar/line specs are
    reshaped to long form and colour-encoded by series.
    """
    scale = alt.Scale(range=BELVO_CHART_COLORS)
    if spec.kind == "pie":
        value_key = spec.value_key or "value"
        name_key = spec.name_key or "name"
        pie: alt.Chart = (
            alt.Chart({"values": spec.data})
            .mark_arc()
            .encode(
                theta=alt.Theta(field=value_key, type="quantitative"),
                color=alt.Color(field=name_key, type="nominal", scale=scale),
                tooltip=[
                    alt.Tooltip(field=name_key, type="nominal"),
                    alt.Tooltip(field=value_key, type="quantitative"),
                ],
            )
            .properties(title=spec.title)
        )
        return pie

    x_key = spec.x_key or "x"
    rows, value_field, series_field = _melt(spec, spec.series or [])
    base = alt.Chart({"values": rows})
    mark = base.mark_bar() if spec.kind == "bar" else base.mark_line(point=True)
    chart: alt.Chart = mark.encode(
        x=alt.X(field=x_key, type="nominal"),
        y=alt.Y(field=value_field, type="quantitative"),
        color=alt.Color(field=series_field, type="nominal", scale=scale),
        tooltip=[
            alt.Tooltip(field=x_key, type="nominal"),
            alt.Tooltip(field=series_field, type="nominal"),
            alt.Tooltip(field=value_field, type="quantitative"),
        ],
    ).properties(title=spec.title)
    return chart


def _build_chart_component(spec: ChartSpec) -> None:
    """Construct a single Prefab chart component for ``spec`` in the active context.

    Must be called inside a Prefab composition context (``PrefabApp``, ``Card``, ...).
    Prefab chart fields are passed by their camelCase aliases (``dataKey``,
    ``xAxis``, ...), which the components accept and mypy recognises. Reused both
    standalone and inside a dashboard grid.
    """
    from prefab_ui.components.charts import BarChart, ChartSeries, LineChart, PieChart

    # Explicit canvas height keeps the rendered size deterministic (independent of
    # the theme / font) so the embedding iframe can be sized to fit without clipping.
    chart_height = 300
    if spec.kind == "pie":
        PieChart(
            data=spec.data,
            dataKey=spec.value_key or "value",
            nameKey=spec.name_key or "name",
            innerRadius=int(spec.inner_radius) if spec.inner_radius is not None else 0,
            height=chart_height,
            showLegend=True,
            showTooltip=True,
        )
        return
    chart_series = [
        ChartSeries(
            dataKey=key,
            label=key,
            color=BELVO_CHART_COLORS[index % len(BELVO_CHART_COLORS)],
        )
        for index, key in enumerate(spec.series or [])
    ]
    if spec.kind == "bar":
        BarChart(
            data=spec.data,
            series=chart_series,
            xAxis=spec.x_key,
            height=chart_height,
            showLegend=True,
            showTooltip=True,
            showGrid=True,
        )
    else:
        LineChart(
            data=spec.data,
            series=chart_series,
            xAxis=spec.x_key,
            height=chart_height,
            showLegend=True,
            showTooltip=True,
            showGrid=True,
        )


def _build_metric_component(card: CardSpec) -> None:
    """Construct a single Prefab ``Metric`` for ``card`` in the active context.

    Maps our fields onto Prefab: ``trend`` -> ``trend`` and ``intent`` ->
    ``trendSentiment`` (with ``"info"`` collapsed to ``"neutral"``; the camelCase
    alias keeps the typed Prefab stubs happy). ``None`` values pass through unchanged.
    """
    from prefab_ui.components import Metric

    sentiment = "neutral" if card.intent == "info" else card.intent
    Metric(
        label=card.label,
        value=card.value,
        delta=card.delta,
        trend=card.trend,
        trendSentiment=sentiment,
        description=card.description,
    )


def _build_table_component(table: TableSpec) -> None:
    """Construct a Prefab ``DataTable`` for ``table`` in the active context.

    Cells render by their column ``cell`` kind: ``text`` passes the value as a
    string, ``badge`` -> :class:`Badge`, ``progress`` -> :class:`Progress`,
    ``sparkline`` -> :class:`Sparkline`. Malformed / missing cell values fall back
    to ``str(value)`` so a bad row never breaks the whole table.
    """
    from prefab_ui.components import Badge, DataTable, DataTableColumn, Progress
    from prefab_ui.components.charts import Sparkline

    columns = [
        DataTableColumn(
            key=col.key,
            header=col.header,
            align=col.align or "left",
            width=col.width,
            sortable=col.sortable if col.sortable is not None else table.sortable,
        )
        for col in table.columns
    ]
    kinds = {col.key: col.cell for col in table.columns}

    render_rows: list[dict[str, Any]] = []
    for row in table.rows:
        render_row: dict[str, Any] = {}
        for key, value in row.items():
            kind = kinds.get(key, "text")
            try:
                if kind == "badge" and isinstance(value, dict):
                    render_row[key] = Badge(
                        label=str(value["label"]),
                        variant=value.get("variant", "default"),
                        defer=True,
                    )
                elif kind == "progress" and isinstance(value, dict):
                    render_row[key] = Progress(
                        value=float(value["value"]),
                        variant=value.get("variant") or "default",
                        defer=True,
                    )
                elif kind == "sparkline" and isinstance(value, dict):
                    variant = value.get("variant") or "default"
                    # Default sparklines get the Belvo cat-1 line color; semantic
                    # variants (success/warning/...) keep their meaning-driven hue.
                    indicator = (
                        f"stroke-[{BELVO_CHART_COLORS[0]}]" if variant == "default" else None
                    )
                    render_row[key] = Sparkline(
                        data=[float(point) for point in value["data"]],
                        variant=variant,
                        fill=bool(value.get("fill", False)),
                        indicatorClass=indicator,
                        css_class="w-24",
                        defer=True,
                    )
                else:
                    render_row[key] = str(value)
            except (KeyError, TypeError, ValueError):
                render_row[key] = str(value)
        render_rows.append(render_row)

    # Cast: row values are Prefab components or strings, which DataTable accepts;
    # the annotated row type is invariant so a plain dict list needs a nudge.
    DataTable(
        columns=columns,
        rows=cast(Any, render_rows),
        search=table.search,
        paginated=table.paginated,
        pageSize=table.page_size,
    )


def _build_text_component(text: TextSpec) -> None:
    """Construct a Prefab typography element for ``text`` in the active context.

    Maps ``variant`` onto a heading/body component: h1/h2/h3 -> ``H1``/``H2``/``H3``
    (honouring ``bold``), subtitle -> ``Heading(level=4)``, muted -> ``Muted``,
    body -> ``Text``.
    """
    from prefab_ui.components import H1, H2, H3, Heading, Muted, Text

    if text.variant == "h1":
        H1(text.text, bold=text.bold)
    elif text.variant == "h2":
        H2(text.text, bold=text.bold)
    elif text.variant == "h3":
        H3(text.text, bold=text.bold)
    elif text.variant == "subtitle":
        Heading(text.text, level=4)
    elif text.variant == "muted":
        Muted(text.text)
    else:
        Text(text.text)


def _build_progress_component(progress: ProgressSpec) -> None:
    """Construct a Prefab progress bar (with optional caption) in the active context."""
    from prefab_ui.components import Column, Muted, Progress

    with Column(gap=1):
        if progress.label:
            Muted(progress.label)
        Progress(value=progress.value, variant=progress.variant or "default")


def _build_alert_component(alert: AlertSpec) -> None:
    """Construct a Prefab ``Alert`` callout for ``alert`` in the active context.

    Renders ``AlertTitle`` plus an optional ``AlertDescription`` inside an ``Alert``
    of the given ``variant``, with an optional lucide ``icon``.
    """
    from prefab_ui.components import Alert, AlertDescription, AlertTitle

    with Alert(variant=alert.variant, icon=alert.icon):
        AlertTitle(alert.title)
        if alert.description:
            AlertDescription(alert.description)


def _to_prefab_html(spec: ChartSpec) -> str:
    """Build a standalone Prefab app from a chart ``spec`` and return self-contained HTML."""
    from prefab_ui.app import PrefabApp

    with PrefabApp(title=spec.title, css_class="p-4", theme=_belvo_theme()) as app:
        _build_chart_component(spec)
    return app.html()


def render_chart_spec(spec: ChartSpec) -> str | alt.Chart:
    """Render ``spec`` for the UI.

    Returns self-contained Prefab HTML (``str``) when ``prefab_ui`` is available,
    otherwise an :class:`altair.Chart`. Callers can branch on ``isinstance(out, str)``.
    """
    if PREFAB_AVAILABLE:
        return _to_prefab_html(spec)
    return to_altair(spec)


def render_cards_spec(cards: list[CardSpec]) -> str | None:
    """Render KPI ``cards`` as a responsive Prefab grid of metric cards.

    Returns self-contained HTML (``str``) when ``prefab_ui`` is available, else
    ``None`` so the UI can fall back to native ``st.metric`` cards.
    """
    if not PREFAB_AVAILABLE:
        return None
    from prefab_ui.app import PrefabApp
    from prefab_ui.components import Card, CardContent, Grid

    with (
        PrefabApp(css_class="p-4", theme=_belvo_theme()) as app,
        Grid(min_column_width="14rem", gap=4),
    ):
        for card in cards:
            with Card(), CardContent(css_class="p-6"):
                _build_metric_component(card)
    return app.html()


def render_table_spec(table: TableSpec) -> str | None:
    """Render a standalone ``table`` as a Prefab card wrapping a ``DataTable``.

    Returns self-contained HTML (``str``) when ``prefab_ui`` is available, else
    ``None`` so the UI can fall back to a native ``st.dataframe``.
    """
    if not PREFAB_AVAILABLE:
        return None
    from prefab_ui.app import PrefabApp
    from prefab_ui.components import Card, CardContent, CardHeader, CardTitle

    with PrefabApp(css_class="py-2 px-1", theme=_belvo_theme()) as app, Card():
        if table.title:
            with CardHeader():
                CardTitle(table.title)
        with CardContent():
            _build_table_component(table)
    return app.html()


def render_dashboard_spec(dashboard: DashboardSpec) -> str | None:
    """Render a composed ``dashboard`` (cards, charts, tables, text, progress, alerts) as a grid.

    Most elements become a ``Card``: a card holds a ``Metric``, a chart holds the
    chart component, a table is wrapped ``Card>CardHeader+CardContent>DataTable``,
    and a progress element holds a progress bar. A ``text`` element renders the
    typography *directly* (no surrounding card) so it reads as a section header,
    defaulting to full width for h1/h2/h3 when ``span`` is unset. An ``alert`` element
    renders a full-width ``Alert`` callout directly (no card); a truthy ``separator``
    renders a full-width horizontal rule. An element's ``span`` maps to the grid
    ``col_span``. Returns self-contained HTML (``str``) when ``prefab_ui`` is
    available, else ``None`` for native fallback.
    """
    if not PREFAB_AVAILABLE:
        return None
    from prefab_ui.app import PrefabApp
    from prefab_ui.components import (
        Card,
        CardContent,
        CardHeader,
        CardTitle,
        Grid,
        GridItem,
        Heading,
        Separator,
    )

    with PrefabApp(css_class="py-2 px-1", theme=_belvo_theme()) as app:
        if dashboard.title:
            Heading(dashboard.title, level=3, css_class="mb-4")
        with Grid(columns=dashboard.columns, gap=4, row_height="auto"):
            for element in dashboard.elements:
                # Text is a section label rendered directly (no card); a full-width
                # default for h1/h2/h3 makes it span the row like a divider.
                if element.text is not None:
                    full = element.text.variant in {"h1", "h2", "h3"}
                    span = element.span or (dashboard.columns if full else 1)
                    with GridItem(colSpan=span):
                        _build_text_component(element.text)
                    continue
                # An alert is a full-width callout rendered directly (no card).
                if element.alert is not None:
                    with GridItem(colSpan=element.span or dashboard.columns):
                        _build_alert_component(element.alert)
                    continue
                # A separator is a full-width horizontal rule between sections.
                if element.separator:
                    with GridItem(colSpan=element.span or dashboard.columns):
                        Separator(orientation="horizontal")
                    continue
                # Everything else lives inside a Card. camelCase alias keeps the
                # typed Prefab stub happy; span=None -> single cell.
                with GridItem(colSpan=element.span or 1), Card():
                    if element.card is not None:
                        with CardContent(css_class="p-6"):
                            _build_metric_component(element.card)
                    elif element.chart is not None:
                        if element.chart.title:
                            with CardHeader():
                                CardTitle(element.chart.title)
                        with CardContent():
                            _build_chart_component(element.chart)
                    elif element.table is not None:
                        if element.table.title:
                            with CardHeader():
                                CardTitle(element.table.title)
                        with CardContent():
                            _build_table_component(element.table)
                    elif element.progress is not None:
                        with CardContent(css_class="p-6"):
                            _build_progress_component(element.progress)
    return app.html()
