"""Streamlit rendering helpers for agent output, charts, and traces.

Kept separate from the page so the chat/trace tabs stay readable. Functions here
only touch Streamlit and the already-typed domain models; no async or agent
plumbing leaks in.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import streamlit as st

if TYPE_CHECKING:
    from finance_agent.models import AnswerResult, ChartSpec, Figure
    from finance_agent.observability import ToolCallRecord


def format_brl(value: float, currency: str = "BRL") -> str:
    """Format a number as a currency string (BRL gets the ``R$`` symbol).

    Uses a thousands separator and two decimals; non-BRL currencies are prefixed
    with their ISO code.
    """
    formatted = f"{value:,.2f}"
    if currency.upper() == "BRL":
        return f"R$ {formatted}"
    return f"{currency} {formatted}"


def render_figures(figures: list[Figure]) -> None:
    """Render answer figures as a row of ``st.metric`` cards (BRL-formatted)."""
    if not figures:
        return
    columns = st.columns(min(len(figures), 3))
    for index, figure in enumerate(figures):
        with columns[index % len(columns)]:
            st.metric(label=figure.label, value=format_brl(figure.value, figure.currency))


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
        st.iframe(rendered, height=420)
    else:
        st.altair_chart(rendered, use_container_width=True)


def render_answer(result: AnswerResult, *, show_text: bool = True) -> None:
    """Render a full :class:`AnswerResult`: text, figures, chart, caveats, ids."""
    if show_text and result.answer_text:
        st.markdown(result.answer_text)

    render_figures(result.figures)

    if result.chart is not None:
        render_chart(result.chart)

    for caveat in result.caveats:
        st.warning(caveat, icon=":material/info:")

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
            "rows": record.row_count,
            "ok": record.ok,
            "error": record.error or "",
        }
        for record in records
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)
