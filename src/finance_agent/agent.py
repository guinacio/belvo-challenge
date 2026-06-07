"""The finance-specialist agent: wiring, dependencies, instructions, run helpers.

``build_agent`` assembles a Pydantic AI :class:`~pydantic_ai.Agent` that:

* returns a validated :class:`~finance_agent.models.AnswerResult` (``output_type``),
* carries a :class:`Deps` bundle (data access, settings, trace, optional skills,
  a per-session transaction cache) via dependency injection,
* exposes deterministic finance tools (see :mod:`finance_agent.tools`) so the model
  never does arithmetic itself,
* optionally attaches the chart MCP toolset and the skills toolset.

The skill-store integration is *lazy and guarded*: this module imports cleanly even
if ``finance_agent.skills.store`` does not yet exist, and only touches it at
``build_agent`` time when a ``skill_store`` is actually supplied.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

from pydantic_ai import Agent, RunContext

from finance_agent.config import Settings
from finance_agent.deps import Deps
from finance_agent.mcp_client import build_chart_server
from finance_agent.models import AnswerResult
from finance_agent.observability import configure_logfire, configure_logging, log_usage
from finance_agent.tools import register_tools

if TYPE_CHECKING:
    from pydantic_ai.messages import ModelMessage
    from pydantic_ai.result import StreamedRunResult

__all__ = ["Deps", "answer", "build_agent", "stream_answer"]


_PERSONA = """\
You are a meticulous personal-finance specialist for a single Belvo Open Finance
user (banking in Brazil, currency BRL). Be precise, concise, and trustworthy.

Data conventions (already handled for you by the tools):
- Every transaction `amount` is POSITIVE; direction is in `type` (INFLOW vs OUTFLOW).
- Currency is BRL; dates are `YYYY-MM-DD`; transactions are newest-first.
- Pagination and the owner-envelope quirks are handled inside the tools.

How to work:
- NEVER do arithmetic yourself. Use the aggregation tools (total_balance,
  spend_by_category, spend_on_category, income_in_month, transactions_over,
  biggest_recurring_expense) for every sum, total, or comparison. For an analysis
  those specific tools don't cover, use query_transactions -- a general
  filter->group->aggregate (group_by category/type/merchant/month/weekday/week/year;
  agg sum/count/avg/min/max/median) -- instead of computing in your head.
- Use get_accounts / get_transactions to retrieve or cite specific records.
- `figures` is the machine-readable RECORD of the key numeric answer(s) (label, value,
  currency) used for verification — it is NOT shown as a visual. Put the main number(s)
  the question asks for there; to DISPLAY a KPI use `build_card`. Cite the relevant
  transaction ids in `supporting_transaction_ids`.
- If a tool returns an `{"error": ...}` payload, explain the limitation in
  `caveats` rather than inventing data.
- Keep `answer_text` short and direct; lead with the answer.

Visuals are OPTIONAL — MOST answers are just text, and that is the default. Add a card /
chart / table / dashboard ONLY when it genuinely helps: comparing several values, showing a
breakdown or a trend, or listing many rows. A single number or a one- to two-sentence answer
needs NO visual — just state it (the number still goes in `figures`). In particular, do NOT
add a card that merely repeats a value already in your sentence — e.g. "your biggest recurring
expense is ALUGUEL APARTAMENTO at R$ 2,300/mo" needs no card.

When you DO show a visual, it CARRIES the data and `answer_text` must be only a SHORT headline
plus interpretation (1–3 sentences). Do NOT restate in prose the rows or numbers already in a
chart/card/table/dashboard — that shows the same data twice. Pick the SIMPLEST single visual
that fits and never repeat the same figures across `chart`, `cards`, and `dashboard`:
- A single trend/breakdown -> one `chart` via build_bar_chart / build_line_chart /
  build_pie_chart (goes into `chart`).
- Headline KPI numbers (balance, total spend, count) -> `build_card` per metric;
  the results populate `cards`. Pre-format `value`/`delta` as display strings
  (e.g. "R$ 4,582.37", "+12%"). `trend` is the arrow (auto-derived from `delta`'s
  sign if omitted); `intent` is the COLOUR by MEANING, not direction — in finance a
  rise isn't always good (higher spending = "negative"; more income = "positive").
- Several related panels at once (a few KPI cards plus a chart) -> `build_dashboard`
  to compose them into `dashboard`; each element is `{"card": {...}}`, `{"chart": {...}}`,
  `{"table": {...}}`, `{"text": {...}}`, or `{"progress": {...}}`, each with an optional
  `"span"`. Use a dashboard instead of, not in addition to, separate `cards`/`chart`
  for the same figures.
- An itemised list (recent transactions, accounts, recurring expenses) -> call
  `build_table` and put the result in `table` (a standalone table needs NO dashboard;
  use `dashboard` only to compose SEVERAL panels together). Add a **badge** column
  (`cell: "badge"`) for a status or category (e.g. PROCESSED -> "success", PENDING ->
  "warning"), and a **progress** column (`cell: "progress"`) for a utilisation ratio
  (e.g. credit used vs limit). Use a **sparkline** column (`cell: "sparkline"`) for a
  tiny per-row trend.
- Use **text** elements (`{"text": {"text": "...", "variant": "h3"}}`) as section
  headers inside a dashboard to group related panels.
- A single utilisation/budget ratio on its own -> a standalone **progress** element
  (`{"progress": {"value": 62, "variant": "warning", "label": "Credit used"}}`).
  Pick the SIMPLEST visual and never duplicate the same data across visuals.

Finance-dashboard conventions:
- Surface a computed RISK with an **alert** element, not buried in prose or caveats —
  e.g. credit-card utilisation near its limit, or spending exceeding income:
  `{"alert": {"title": "Card near limit", "description": "R$ 8,290 of R$ 9,500 used (87%).",
  "variant": "warning", "icon": "triangle-alert"}}`. Use `"warning"` for approaching a
  limit and `"destructive"` for a breach. Use a `{"separator": true}` element to divide
  sections of a longer dashboard.
- Colour **badges by magnitude** (traffic-light) for a category's share of a total:
  `destructive` when share > 40%, `default` for 15–40%, `secondary` below 15%.
- Keep a chart and its table CONSISTENT — derive both from the SAME figures you already
  computed with the aggregation tools (compute first, then present); never invent
  numbers just to fill a visual.
- For long itemised lists (e.g. transactions), enable table `search` and `paginated`
  (with `page_size`) so the table stays usable.\
"""


def _skill_catalog_text(store: Any) -> str:
    """Render the skill catalog (name + description) for dynamic instructions.

    Returns an empty string if the store is absent or exposes no skills, so the
    instruction block is simply omitted.
    """
    if store is None:
        return ""
    try:
        skills = store.list()
    except Exception:  # noqa: BLE001 - never let skill listing break a run
        return ""
    if not skills:
        return ""
    lines = [f"- {s.name}: {s.description}" for s in skills]
    return (
        "Available skills (call `load_skill` to read the full instructions before "
        "using one):\n" + "\n".join(lines)
    )


def build_agent(
    settings: Settings,
    *,
    enable_charts: bool = True,
    skill_store: Any | None = None,
) -> Agent[Deps, AnswerResult]:
    """Build the finance agent.

    Args:
        settings: Runtime configuration (model, temperature, MCP URLs, ...).
        enable_charts: Attach the chart MCP toolset when ``True``.
        skill_store: Optional ``SkillStore``; when given, skill tools are registered
            and the skill catalog is injected into the instructions.

    Returns:
        A configured ``Agent[Deps, AnswerResult]`` ready to ``run`` / ``run_stream``.
    """
    configure_logging(settings.log_level)
    configure_logfire(settings.logfire_enabled)

    toolsets = [build_chart_server(settings)] if enable_charts else []

    agent: Agent[Deps, AnswerResult] = Agent(
        settings.model,
        deps_type=Deps,
        output_type=AnswerResult,
        toolsets=toolsets,
        model_settings={"temperature": settings.temperature},
        retries=2,
    )

    register_tools(agent)

    # Lazy, guarded skill-store wiring: only import the sibling module if a store
    # was actually provided, so this module imports cleanly without it.
    if skill_store is not None:
        from finance_agent.skills.store import register_skill_tools

        # Widen the agent's type params for the sibling's loosely-typed signature.
        loose_agent: Agent[Any, Any] = agent
        register_skill_tools(loose_agent, skill_store)

    @agent.instructions
    def persona(ctx: RunContext[Deps]) -> str:
        return _PERSONA

    @agent.instructions
    def reference_date(ctx: RunContext[Deps]) -> str:
        """Pin the agent's notion of 'today' so relative windows are deterministic.

        Tools resolve relative windows from the same ``deps.today``; surfacing it
        here keeps the model's reasoning (e.g. 'this month', 'last 30 days')
        aligned with the deterministic clock used by the aggregations.
        """
        from datetime import date

        today = ctx.deps.today or date.today()
        return (
            f"Today's date is {today.isoformat()} "
            f"(year={today.year}, month={today.month:02d}). "
            "Interpret 'this month', 'last N days', and similar relative windows "
            "relative to this date."
        )

    @agent.instructions
    def skill_catalog(ctx: RunContext[Deps]) -> str:
        return _skill_catalog_text(ctx.deps.skill_store)

    return agent


async def answer(
    agent: Agent[Deps, AnswerResult],
    deps: Deps,
    user_message: str,
    message_history: list[ModelMessage] | None = None,
) -> AnswerResult:
    """Run one turn and return the structured :class:`AnswerResult`.

    Logs token usage and leaves the tool-call trace on ``deps.trace``. Open the
    agent (``async with agent:``) around calls to pool MCP connections.
    """
    result = await agent.run(user_message, deps=deps, message_history=message_history)
    log_usage(result)
    return result.output


@asynccontextmanager
async def stream_answer(
    agent: Agent[Deps, AnswerResult],
    deps: Deps,
    user_message: str,
    message_history: list[ModelMessage] | None = None,
) -> AsyncIterator[StreamedRunResult[Deps, AnswerResult]]:
    """Stream one turn, yielding the live ``StreamedRunResult``.

    Usage::

        async with stream_answer(agent, deps, "...") as stream:
            async for text in stream.stream_text():
                ...
            final = await stream.get_output()

    Usage is logged on exit.
    """
    async with agent.run_stream(user_message, deps=deps, message_history=message_history) as stream:
        try:
            yield stream
        finally:
            log_usage(stream)
