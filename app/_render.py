"""Streamlit rendering helpers for agent output, charts, and traces.

Kept separate from the page so the chat/trace tabs stay readable. Functions here
only touch Streamlit and the already-typed domain models; no async or agent
plumbing leaks in.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import streamlit as st

if TYPE_CHECKING:
    from finance_agent.models import (
        AlertSpec,
        AnswerResult,
        CardSpec,
        ChartSpec,
        DashboardSpec,
        ProgressSpec,
        TableSpec,
        TextSpec,
    )
    from finance_agent.observability import ToolCallRecord


def md_escape(text: str) -> str:
    """Escape ``$`` so Streamlit markdown doesn't parse e.g. ``R$ 500`` as LaTeX.

    Streamlit renders text between ``$`` pairs as math; without this, "R$ 8,431 and
    R$ 8,495" collapses into a mangled formula. Escaping every ``$`` keeps it literal.
    """
    return text.replace("$", r"\$")


def render_chart(spec: ChartSpec) -> None:
    """Render a :class:`ChartSpec` via the renderer (Prefab HTML or Altair).

    ``render_chart_spec`` returns either self-contained HTML (str), embedded with
    ``st.iframe``, or an Altair chart, drawn with ``st.altair_chart``.
    """
    from chart_mcp.render import render_chart_spec

    try:
        rendered = render_chart_spec(spec)
    except Exception as exc:  # noqa: BLE001 - show, don't hide a render failure
        st.warning(f"Could not render chart: {exc}")
        return

    if isinstance(rendered, str):
        # 300px chart canvas + title/legend/padding chrome.
        st.iframe(rendered, height=420)
    else:
        st.altair_chart(rendered, width="stretch")


def render_cards(cards: list[CardSpec]) -> None:
    """Render KPI ``cards`` via Prefab (``st.iframe``) or native ``st.metric`` fallback."""
    from chart_mcp.render import render_cards_spec

    try:
        html = render_cards_spec(cards)
    except Exception as exc:  # noqa: BLE001 - show, don't hide a render failure
        st.warning(f"Could not render cards: {exc}")
        return

    if html is not None:
        st.iframe(html, height=160)
        return

    columns = st.columns(min(len(cards), 3))
    for index, card in enumerate(cards):
        with columns[index % len(columns)]:
            st.metric(label=card.label, value=card.value, delta=card.delta)


def render_dashboard(dashboard: DashboardSpec) -> None:
    """Render a composed ``dashboard`` via Prefab (``st.iframe``) or a native fallback.

    The native fallback lays out card elements as ``st.metric`` and chart elements as
    ``st.altair_chart`` across ``dashboard.columns`` columns.
    """
    from chart_mcp.render import render_dashboard_spec, to_altair

    try:
        html = render_dashboard_spec(dashboard)
    except Exception as exc:  # noqa: BLE001 - show, don't hide a render failure
        st.warning(f"Could not render dashboard: {exc}")
        return

    if html is not None:
        n_cols = max(dashboard.columns, 1)
        grid_rows = math.ceil(len(dashboard.elements) / n_cols)
        # Tables are the tall element; size for the largest one so it doesn't scroll.
        table_rows = max(
            (len(e.table.rows) for e in dashboard.elements if e.table is not None),
            default=0,
        )
        # Chart elements (300px canvas + chrome) are taller than card/text/alert rows.
        chart_rows = math.ceil(sum(1 for e in dashboard.elements if e.chart is not None) / n_cols)
        height = min(grid_rows * 255 + chart_rows * 150 + table_rows * 39, 1600)
        st.iframe(html, height=height)
        return

    if dashboard.title:
        st.subheader(dashboard.title)
    columns = st.columns(max(dashboard.columns, 1))
    for index, element in enumerate(dashboard.elements):
        with columns[index % len(columns)]:
            if element.card is not None:
                st.metric(
                    label=element.card.label,
                    value=element.card.value,
                    delta=element.card.delta,
                )
            elif element.chart is not None:
                st.altair_chart(to_altair(element.chart), width="stretch")
            elif element.table is not None:
                _render_table_native(element.table)
            elif element.text is not None:
                _render_text_native(element.text)
            elif element.progress is not None:
                _render_progress_native(element.progress)
            elif element.alert is not None:
                _render_alert_native(element.alert)
            elif element.separator:
                st.divider()


def _render_table_native(table: TableSpec) -> None:
    """Render a ``TableSpec`` natively, flattening rich cells to readable text."""
    kinds = {col.key: col.cell for col in table.columns}
    flat_rows: list[dict[str, str]] = []
    for row in table.rows:
        flat: dict[str, str] = {}
        for key, value in row.items():
            kind = kinds.get(key, "text")
            if kind == "badge" and isinstance(value, dict):
                flat[key] = str(value.get("label", ""))
            elif kind == "progress" and isinstance(value, dict):
                try:
                    flat[key] = f"{float(value['value']):.0f}%"
                except (KeyError, TypeError, ValueError):
                    flat[key] = str(value)
            elif kind == "sparkline" and isinstance(value, dict):
                points = value.get("data") or []
                flat[key] = " ".join(str(point) for point in points)
            else:
                flat[key] = str(value)
        flat_rows.append(flat)
    headers = {col.key: col.header for col in table.columns}
    if table.title:
        st.caption(table.title)
    st.dataframe(
        [{headers.get(k, k): v for k, v in row.items()} for row in flat_rows],
        width="stretch",
        hide_index=True,
    )


def _render_text_native(text: TextSpec) -> None:
    """Render a ``TextSpec`` natively via ``st.subheader`` / ``st.markdown``."""
    if text.variant in {"h1", "h2", "h3", "subtitle"}:
        st.subheader(text.text)
    elif text.variant == "muted":
        st.caption(text.text)
    else:
        body = f"**{text.text}**" if text.bold else text.text
        st.markdown(body)


def _render_alert_native(alert: AlertSpec) -> None:
    """Render an ``AlertSpec`` natively, mapping variant to the matching ``st`` callout."""
    body = f"**{alert.title}**"
    if alert.description:
        body += f"\n\n{alert.description}"
    if alert.variant == "destructive":
        st.error(body)
    elif alert.variant == "warning":
        st.warning(body)
    elif alert.variant == "success":
        st.success(body)
    else:
        st.info(body)


def _render_progress_native(progress: ProgressSpec) -> None:
    """Render a ``ProgressSpec`` natively via ``st.progress`` with an optional caption."""
    if progress.label:
        st.caption(progress.label)
    value = max(0, min(100, int(round(progress.value))))
    st.progress(value)


def render_table(table: TableSpec) -> None:
    """Render a standalone ``table`` via Prefab (``st.iframe``) or a native fallback."""
    from chart_mcp.render import render_table_spec

    try:
        html = render_table_spec(table)
    except Exception as exc:  # noqa: BLE001 - show, don't hide a render failure
        st.warning(f"Could not render table: {exc}")
        return

    if html is not None:
        # Size the iframe to fit all rows (header + badge strip + rows + padding) so
        # the table doesn't scroll vertically for the common case.
        height = min(max(len(table.rows), 1) * 41 + 204, 1360)
        st.iframe(html, height=height)
        return
    _render_table_native(table)


def render_answer(result: AnswerResult, *, show_text: bool = True) -> None:
    """Render a full :class:`AnswerResult`: text, cards, table, dashboard, chart, caveats, ids.

    ``figures`` is intentionally NOT rendered here -- it is the machine-readable
    numeric record (consumed by the eval); displayed KPIs use ``cards`` (Prefab
    metric cards), which the model formats correctly per value type.
    """
    if show_text and result.answer_text:
        st.markdown(md_escape(result.answer_text))

    if result.cards:
        render_cards(result.cards)

    if result.table is not None:
        render_table(result.table)

    if result.dashboard is not None:
        render_dashboard(result.dashboard)

    if result.chart is not None:
        render_chart(result.chart)

    for caveat in result.caveats:
        st.warning(md_escape(caveat), icon=":material/info:")

    if result.supporting_transaction_ids:
        with st.expander(f"Supporting transactions ({len(result.supporting_transaction_ids)})"):
            st.code("\n".join(result.supporting_transaction_ids), language="text")


def render_trace(records: list[ToolCallRecord], usage: dict[str, int]) -> None:
    """Render a turn's tool-call trace as a table plus a token-usage summary."""
    if usage:
        cols = st.columns(4)
        cols[0].metric("Input tokens", f"{usage.get('input_tokens', 0):,}")
        cols[1].metric("Output tokens", f"{usage.get('output_tokens', 0):,}")
        cols[2].metric("Requests", usage.get("requests", 0))
        cols[3].metric("Tool calls", usage.get("tool_calls", 0))

    if not records:
        st.caption("No tool calls recorded for this turn.")
        return

    rows = [
        {
            "tool": record.tool,
            "args": record.args_summary,
            "latency_ms": round(record.latency_ms, 1),
            "rows": str(record.row_count) if record.row_count is not None else "—",
            "ok": record.ok,
            "error": record.error or "",
        }
        for record in records
    ]
    st.dataframe(rows, width="stretch", hide_index=True)
