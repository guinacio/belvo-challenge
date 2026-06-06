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
from finance_agent.models import CardSpec, ChartSpec, DashboardSpec, TableSpec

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
    inner_radius: float = 50,
) -> dict[str, Any]:
    """Build a pie-chart spec (a donut by default).

    Args:
        title: Chart title.
        rows: Data rows, e.g. ``[{"category": "Food", "amount": 420.0}, ...]``.
        value_key: Row key holding the numeric slice value.
        name_key: Row key holding the slice label.
        inner_radius: Donut hole radius in px (default ``50``). Set ``0`` for a solid pie.

    Returns:
        A ``ChartSpec`` dict with ``kind="pie"``.
    """
    spec = ChartSpec(
        kind="pie",
        title=title,
        data=rows,
        value_key=value_key,
        name_key=name_key,
        inner_radius=inner_radius,
    )
    return spec.model_dump()


@mcp.tool
def build_card(
    label: str,
    value: str,
    delta: str | None = None,
    trend: str | None = None,
    intent: str | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    """Build a single KPI card spec (one headline metric).

    Args:
        label: Short metric name, e.g. ``"Net balance"``.
        value: Pre-formatted display value, e.g. ``"R$ 4,582.37"`` or ``"350"``.
        delta: Optional change text, e.g. ``"+12%"`` or ``"-R$ 3.00"``.
        trend: Arrow direction ``"up"`` / ``"down"`` / ``"neutral"``. If omitted but
            ``delta`` is given, it is derived from the delta's sign: a leading ``"-"``
            -> ``"down"``, a leading ``"+"`` or digit -> ``"up"``, otherwise ``"neutral"``.
        intent: Colour sentiment ``"positive"`` / ``"negative"`` / ``"neutral"`` / ``"info"``.
            Set this by *meaning*, not direction — for finance a rise is not always good
            (e.g. higher spending is ``"negative"``).
        description: Optional small caption, e.g. ``"vs last month"``.

    Returns:
        A ``CardSpec`` dict.
    """
    if trend is None and delta is not None:
        stripped = delta.strip()
        if stripped.startswith("-"):
            trend = "down"
        elif stripped[:1].isdigit() or stripped.startswith("+"):
            trend = "up"
        else:
            trend = "neutral"
    return CardSpec(
        label=label,
        value=value,
        delta=delta,
        trend=trend,  # type: ignore[arg-type]
        intent=intent,  # type: ignore[arg-type]
        description=description,
    ).model_dump()


@mcp.tool
def build_table(
    columns: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    title: str | None = None,
    sortable: bool = False,
    search: bool = False,
    paginated: bool = False,
    page_size: int = 10,
) -> dict[str, Any]:
    """Build a data-table spec whose cells can be text, badges, progress bars, or sparklines.

    Each column is a dict ``{"key", "header", "align"?, "width"?, "cell"?, "sortable"?}``
    where ``cell`` is one of ``"text"`` (default), ``"badge"``, ``"progress"`` or
    ``"sparkline"``. ``align`` is ``"left" | "right" | "center"``; ``width`` is a CSS
    width (e.g. ``"180px"``). Per-column ``"sortable"`` (bool) overrides the table-level
    ``sortable`` flag for that column; when omitted it falls back to ``sortable``.

    Each row is a dict keyed by column ``key``. The value shape depends on the
    column's ``cell``:

    * ``text`` -> a string or number, e.g. ``"VIVO FIBRA"`` or ``42``.
    * ``badge`` -> ``{"label": "PROCESSED", "variant": "success"}`` (variant ∈
      default | secondary | success | warning | destructive | outline).
    * ``progress`` -> ``{"value": 62, "variant": "warning"}`` (value 0..100;
      variant ∈ default | success | warning | destructive).
    * ``sparkline`` -> ``{"data": [12, 18, 9, 22], "variant": "info", "fill": true}``.

    Example — recent transactions with a status badge::

        build_table(
            columns=[
                {"key": "desc", "header": "Description"},
                {"key": "amount", "header": "Amount", "align": "right"},
                {"key": "status", "header": "Status", "cell": "badge"},
            ],
            rows=[
                {"desc": "VIVO FIBRA", "amount": "R$ 119.90",
                 "status": {"label": "PROCESSED", "variant": "success"}},
                {"desc": "iFood", "amount": "R$ 54.30",
                 "status": {"label": "PENDING", "variant": "warning"}},
            ],
            title="Recent transactions",
        )

    Example — accounts with a credit-utilization progress bar::

        build_table(
            columns=[
                {"key": "account", "header": "Account"},
                {"key": "used", "header": "Credit used", "cell": "progress", "width": "180px"},
            ],
            rows=[{"account": "Nubank", "used": {"value": 62, "variant": "warning"}}],
        )

    Args:
        columns: Ordered column definitions (see above).
        rows: Data rows keyed by column ``key`` (see above for cell shapes).
        title: Optional table heading.
        sortable: When ``True``, make every column sortable (unless a column overrides it).
        search: When ``True``, show a global search box that filters across all columns.
        paginated: When ``True``, split rows into pages of ``page_size``.
        page_size: Rows per page when ``paginated`` (default 10).

    Returns:
        A ``TableSpec`` dict (place it in a dashboard element as ``{"table": ...}``).
    """
    return TableSpec.model_validate(
        {
            "title": title,
            "columns": columns,
            "rows": rows,
            "sortable": sortable,
            "search": search,
            "paginated": paginated,
            "page_size": page_size,
        }
    ).model_dump()


@mcp.tool
def build_dashboard(
    elements: list[dict[str, Any]],
    title: str | None = None,
    columns: int = 3,
) -> dict[str, Any]:
    """Compose panels (cards, charts, tables, text, progress, alerts) into one dashboard spec.

    Each element is a dict with EXACTLY ONE of ``"card"``, ``"chart"``, ``"table"``,
    ``"text"``, ``"progress"`` or ``"alert"`` (or a truthy ``"separator"``), plus an
    optional ``"span"`` (grid columns to occupy, 1..columns):

    * Card element::

        {"card": {"label": "Net balance", "value": "R$ 15,080.00",
                  "delta": "+R$ 1,200.00", "trend": "up", "intent": "positive",
                  "description": "vs last month"}}

    * Chart element (the ``"chart"`` value matches a ``ChartSpec`` — same shape the
      ``build_*_chart`` tools return)::

        {"chart": {"kind": "bar", "title": "Spend by category",
                   "data": [{"category": "Food", "amount": 420}],
                   "value_key": "amount", "name_key": "category"},
         "span": 2}

    * Table element (the ``"table"`` value matches a ``TableSpec`` — same shape
      ``build_table`` returns)::

        {"table": {"title": "Recent transactions",
                   "columns": [{"key": "desc", "header": "Description"},
                               {"key": "status", "header": "Status", "cell": "badge"}],
                   "rows": [{"desc": "VIVO FIBRA",
                             "status": {"label": "PROCESSED", "variant": "success"}}]},
         "span": 2}

    * Text element (a section header / caption; ``variant`` ∈ h1 | h2 | h3 |
      subtitle | muted | body)::

        {"text": {"text": "Overview", "variant": "h3"}}

    * Progress element (a standalone utilization/budget bar; ``value`` 0..100)::

        {"progress": {"value": 62, "variant": "warning", "label": "Credit used"}}

    * Alert element (a full-width callout to flag a computed risk; ``variant`` ∈
      default | info | warning | destructive | success; ``icon`` is a lucide name)::

        {"alert": {"title": "Budget alert",
                   "description": "$82,900 of $95,000 used (87%).",
                   "variant": "warning", "icon": "triangle-alert"}}

    * Separator element (a full-width horizontal rule between sections)::

        {"separator": true}

    Args:
        elements: Ordered element dicts (card/chart/table/text/progress/alert/separator).
        title: Optional dashboard heading.
        columns: Number of grid columns (default 3).

    Returns:
        A ``DashboardSpec`` dict.
    """
    return DashboardSpec.model_validate(
        {"title": title, "columns": columns, "elements": elements}
    ).model_dump()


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
