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
from typing import Any

import altair as alt

from finance_agent.models import ChartSpec

PREFAB_AVAILABLE: bool = importlib.util.find_spec("prefab_ui") is not None
"""True when ``prefab_ui`` can be imported (preferred renderer)."""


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
    if spec.kind == "pie":
        value_key = spec.value_key or "value"
        name_key = spec.name_key or "name"
        pie: alt.Chart = (
            alt.Chart({"values": spec.data})
            .mark_arc()
            .encode(
                theta=alt.Theta(field=value_key, type="quantitative"),
                color=alt.Color(field=name_key, type="nominal"),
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
        color=alt.Color(field=series_field, type="nominal"),
        tooltip=[
            alt.Tooltip(field=x_key, type="nominal"),
            alt.Tooltip(field=series_field, type="nominal"),
            alt.Tooltip(field=value_field, type="quantitative"),
        ],
    ).properties(title=spec.title)
    return chart


def _to_prefab_html(spec: ChartSpec) -> str:
    """Build a Prefab app from ``spec`` and return self-contained HTML.

    Prefab chart fields are passed by their camelCase aliases (``dataKey``,
    ``xAxis``, ...), which the components accept and mypy recognises.
    """
    from prefab_ui.app import PrefabApp
    from prefab_ui.components.charts import BarChart, ChartSeries, LineChart, PieChart

    with PrefabApp(title=spec.title, css_class="p-4") as app:
        if spec.kind == "pie":
            PieChart(
                data=spec.data,
                dataKey=spec.value_key or "value",
                nameKey=spec.name_key or "name",
                showLegend=True,
                showTooltip=True,
            )
        else:
            chart_series = [ChartSeries(dataKey=key, label=key) for key in spec.series or []]
            if spec.kind == "bar":
                BarChart(
                    data=spec.data,
                    series=chart_series,
                    xAxis=spec.x_key,
                    showLegend=True,
                    showTooltip=True,
                    showGrid=True,
                )
            else:
                LineChart(
                    data=spec.data,
                    series=chart_series,
                    xAxis=spec.x_key,
                    showLegend=True,
                    showTooltip=True,
                    showGrid=True,
                )
    return app.html()


def render_chart_spec(spec: ChartSpec) -> str | alt.Chart:
    """Render ``spec`` for the UI.

    Returns self-contained Prefab HTML (``str``) when ``prefab_ui`` is available,
    otherwise an :class:`altair.Chart`. Callers can branch on ``isinstance(out, str)``.
    """
    if PREFAB_AVAILABLE:
        return _to_prefab_html(spec)
    return to_altair(spec)
