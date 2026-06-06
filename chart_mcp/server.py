"""FastMCP "Charts" server: build compact ``ChartSpec`` dicts from data rows.

Each tool accepts plain rows (``list[dict]``) plus a small encoding and returns a
dict that validates as :class:`finance_agent.models.ChartSpec`. We deliberately
return the *spec* (compact data), never a rendered HTML blob: the spec travels
cheaply through the agent into ``AnswerResult.chart`` and the UI renders it with
:mod:`chart_mcp.render`.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from finance_agent.config import get_settings
from finance_agent.models import ChartSpec

mcp: FastMCP[Any] = FastMCP("Charts")


@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request) -> JSONResponse:
    """Liveness probe, mirroring the Belvo MCP's ``/health`` endpoint."""
    return JSONResponse({"status": "ok"})


@mcp.tool
def build_bar_chart(
    title: str,
    rows: list[dict[str, Any]],
    x_key: str,
    series: list[str],
) -> dict[str, Any]:
    """Build a bar-chart spec.

    Args:
        title: Chart title.
        rows: Data rows, e.g. ``[{"month": "Jan", "spend": 120.5}, ...]``.
        x_key: Row key for the category (x) axis.
        series: Row keys plotted as bars (one or more numeric columns).

    Returns:
        A ``ChartSpec`` dict with ``kind="bar"``.
    """
    spec = ChartSpec(kind="bar", title=title, data=rows, x_key=x_key, series=series)
    return spec.model_dump()


@mcp.tool
def build_line_chart(
    title: str,
    rows: list[dict[str, Any]],
    x_key: str,
    series: list[str],
) -> dict[str, Any]:
    """Build a line-chart spec.

    Args:
        title: Chart title.
        rows: Data rows, e.g. ``[{"day": "2026-01-01", "balance": 1200.0}, ...]``.
        x_key: Row key for the (usually temporal) x axis.
        series: Row keys plotted as lines (one or more numeric columns).

    Returns:
        A ``ChartSpec`` dict with ``kind="line"``.
    """
    spec = ChartSpec(kind="line", title=title, data=rows, x_key=x_key, series=series)
    return spec.model_dump()


@mcp.tool
def build_pie_chart(
    title: str,
    rows: list[dict[str, Any]],
    value_key: str,
    name_key: str,
) -> dict[str, Any]:
    """Build a pie-chart spec.

    Args:
        title: Chart title.
        rows: Data rows, e.g. ``[{"category": "Food", "amount": 420.0}, ...]``.
        value_key: Row key holding the numeric slice value.
        name_key: Row key holding the slice label.

    Returns:
        A ``ChartSpec`` dict with ``kind="pie"``.
    """
    spec = ChartSpec(kind="pie", title=title, data=rows, value_key=value_key, name_key=name_key)
    return spec.model_dump()


def main() -> None:
    """Run the Charts MCP server over Streamable HTTP."""
    settings = get_settings()
    mcp.run(
        transport="http",
        host=settings.chart_mcp_host,
        port=settings.chart_mcp_port,
    )


if __name__ == "__main__":
    main()
