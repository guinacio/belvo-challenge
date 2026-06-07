"""Agent tools: retrieval (Belvo MCP) + deterministic aggregations.

Two families, both registered on the agent by :func:`register_tools`:

* **Retrieval** (``get_accounts``, ``get_transactions``) call the Belvo MCP via
  ``ctx.deps.data`` and return *compact* trimmed dicts -- row caps and dropped
  nested fields keep the model's context small. The data layer already absorbs the
  T-1 (cursor) and O-1 (envelope) drifts.
* **Aggregations** (``total_balance``, ``spend_by_category`` ...) run the pure
  functions in :mod:`finance_agent.aggregations` over the session-cached
  transactions. **The model must not do arithmetic itself** -- these tools own it.

Every tool records a :class:`ToolCallRecord` into ``ctx.deps.trace`` and converts
MCP failures into a structured ``{"error": ...}`` result instead of raising, so a
transient tool failure degrades gracefully rather than aborting the run.
"""

from __future__ import annotations

import time
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from pydantic_ai import RunContext

from finance_agent import aggregations
from finance_agent.deps import Deps
from finance_agent.models import Account, Transaction, TransactionType
from finance_agent.observability import ToolCallRecord, summarize_args

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from pydantic_ai import Agent

#: Max transaction rows returned to the model by a single retrieval call.
MAX_TX_ROWS = 50
#: Max recurring-expense groups returned by ``biggest_recurring_expense``.
MAX_RECURRING = 10


# Keys under which our tools nest their row list inside a dict result (the bare
# "results" envelope plus the domain-specific keys the retrieval/aggregation tools
# actually use), checked in order.
_ROW_KEYS = ("results", "transactions", "top", "transaction_ids", "groups", "items", "rows")


def _row_count(value: Any) -> int | None:
    """Best-effort row count for the trace.

    Counts a bare list result, or the row list nested under a known key (e.g.
    ``transactions`` / ``top`` / ``transaction_ids``). Returns ``None`` for scalar or
    figure-style results (``total_balance``, ``spend_on_category``, ``spend_by_category``)
    that have no natural row count -- the trace renders those as "-".
    """
    if isinstance(value, list):
        return len(value)
    if isinstance(value, dict):
        for key in _ROW_KEYS:
            inner = value.get(key)
            if isinstance(inner, list):
                return len(inner)
    return None


async def _record[T](
    ctx: RunContext[Deps],
    tool: str,
    args: dict[str, Any],
    fn: Callable[[], Awaitable[T]],
) -> T | dict[str, str]:
    """Run ``fn``, timing it and appending a :class:`ToolCallRecord` to the trace.

    On any exception the error is recorded and returned as ``{"error": msg}`` so
    the model can react instead of the whole run aborting.
    """
    start = time.perf_counter()
    try:
        result = await fn()
    except Exception as exc:  # noqa: BLE001 - surface any MCP/tool failure to the model
        latency = (time.perf_counter() - start) * 1000.0
        message = f"{type(exc).__name__}: {exc}"
        ctx.deps.trace.append(ToolCallRecord(tool, summarize_args(args), latency, None, message))
        return {"error": message}
    latency = (time.perf_counter() - start) * 1000.0
    ctx.deps.trace.append(ToolCallRecord(tool, summarize_args(args), latency, _row_count(result)))
    return result


def _compact_account(acct: Account) -> dict[str, Any]:
    """Trim an account to the fields the model needs (drops credit_data, etc.)."""
    balance = acct.balance
    return {
        "id": acct.id,
        "name": acct.name,
        "category": acct.category,
        "balance_type": acct.balance_type,
        "currency": acct.currency,
        "current_balance": balance.current if balance else None,
        "available_balance": balance.available if balance else None,
    }


def _compact_txn(txn: Transaction) -> dict[str, Any]:
    """Trim a transaction to flat scalar fields (drops embedded account, etc.)."""
    return {
        "id": txn.id,
        "value_date": txn.value_date,
        "amount": txn.amount,
        "type": txn.type,
        "category": txn.category,
        "subcategory": txn.subcategory,
        "description": txn.description,
        "merchant": txn.merchant.name if txn.merchant else None,
        "currency": txn.currency,
    }


async def _cached_txns(ctx: RunContext[Deps]) -> list[Transaction]:
    """Return all transactions, cached on the session deps to avoid refetching."""
    if ctx.deps.transactions is None:
        ctx.deps.transactions = await ctx.deps.data.get_all_transactions()
    return ctx.deps.transactions


def register_tools(agent: Agent[Deps, Any]) -> None:
    """Register all retrieval and aggregation tools on ``agent``.

    Called from ``build_agent``; kept as a function so the tool set can be applied
    to any agent instance and to avoid import-time side effects.
    """

    # ----------------------------- retrieval ----------------------------- #

    @agent.tool
    async def get_accounts(
        ctx: RunContext[Deps],
        category: str | None = None,
        currency: str | None = None,
    ) -> list[dict[str, Any]] | dict[str, str]:
        """List the user's accounts (checking, savings, credit card).

        Optional filters: ``category`` (e.g. ``CHECKING_ACCOUNT``,
        ``SAVINGS_ACCOUNT``, ``CREDIT_CARD``) and ISO ``currency`` (e.g. ``BRL``).
        Returns compact account summaries including current/available balance.
        """
        args = {"category": category, "currency": currency}

        async def _run() -> list[dict[str, Any]]:
            accounts = await ctx.deps.data.list_accounts(category=category, currency=currency)
            return [_compact_account(a) for a in accounts]

        return await _record(ctx, "get_accounts", args, _run)

    @agent.tool
    async def get_transactions(
        ctx: RunContext[Deps],
        category: str | None = None,
        type: str | None = None,  # noqa: A002 - Belvo filter name (INFLOW/OUTFLOW)
        value_date__gte: str | None = None,
        value_date__lte: str | None = None,
        amount__gte: float | None = None,
        amount__lte: float | None = None,
        description__icontains: str | None = None,
        limit: int = MAX_TX_ROWS,
    ) -> dict[str, Any] | dict[str, str]:
        """Retrieve transactions with Belvo-style filters (all optional, AND-combined).

        Filters: ``category`` (e.g. ``Food & Groceries``, ``Transport``, ``Income``),
        ``type`` (``INFLOW``/``OUTFLOW``), ``value_date__gte``/``value_date__lte``
        (``YYYY-MM-DD``), ``amount__gte``/``amount__lte`` (amounts are always
        positive), and ``description__icontains`` (case-insensitive substring).

        Results are sorted by date (newest first) and capped at ``limit`` rows.
        Returns ``{matched, returned, transactions}`` where ``matched`` is the true
        total before the cap. For sums/totals use the aggregation tools instead.
        """
        capped = max(1, min(limit, MAX_TX_ROWS))
        args = {
            "category": category,
            "type": type,
            "value_date__gte": value_date__gte,
            "value_date__lte": value_date__lte,
            "amount__gte": amount__gte,
            "amount__lte": amount__lte,
            "description__icontains": description__icontains,
            "limit": capped,
        }

        async def _run() -> dict[str, Any]:
            txns = await ctx.deps.data.iter_transactions(
                category=category,
                type=type,
                value_date__gte=value_date__gte,
                value_date__lte=value_date__lte,
                amount__gte=amount__gte,
                amount__lte=amount__lte,
                description__icontains=description__icontains,
            )
            rows = [_compact_txn(t) for t in txns[:capped]]
            return {"matched": len(txns), "returned": len(rows), "transactions": rows}

        return await _record(ctx, "get_transactions", args, _run)

    # ---------------------------- aggregations --------------------------- #

    @agent.tool
    async def total_balance(ctx: RunContext[Deps]) -> dict[str, float] | dict[str, str]:
        """Compute total net worth: assets minus liabilities across all accounts.

        Returns ``{ASSET, LIABILITY, net}`` in BRL. Use this for any "total
        balance" / "net worth" question instead of adding balances yourself.
        """

        async def _run() -> dict[str, float]:
            accounts = await ctx.deps.data.list_accounts()
            return aggregations.total_balance(accounts)

        return await _record(ctx, "total_balance", {}, _run)

    @agent.tool
    async def spend_by_category(
        ctx: RunContext[Deps],
        since: str | None = None,
        until: str | None = None,
    ) -> dict[str, float] | dict[str, str]:
        """Total spending (OUTFLOW) per category, sorted highest first.

        Optional ``since``/``until`` (``YYYY-MM-DD``) bound the window inclusively.
        Returns ``{category: total}`` in BRL.
        """
        args = {"since": since, "until": until}

        async def _run() -> dict[str, float]:
            txns = await _cached_txns(ctx)
            return aggregations.spend_by_category(txns, _parse_date(since), _parse_date(until))

        return await _record(ctx, "spend_by_category", args, _run)

    @agent.tool
    async def spend_on_category(
        ctx: RunContext[Deps],
        category: str,
        last_n_days: int,
    ) -> dict[str, Any] | dict[str, str]:
        """Total spent (OUTFLOW) in one ``category`` over the last ``last_n_days``.

        The window is inclusive and ends today. Category match is case-insensitive.
        Returns ``{category, last_n_days, total}`` in BRL.
        """
        args = {"category": category, "last_n_days": last_n_days}

        async def _run() -> dict[str, Any]:
            txns = await _cached_txns(ctx)
            total = aggregations.spend_on_category(txns, category, last_n_days, _today(ctx))
            return {"category": category, "last_n_days": last_n_days, "total": total}

        return await _record(ctx, "spend_on_category", args, _run)

    @agent.tool
    async def income_in_month(
        ctx: RunContext[Deps],
        year: int,
        month: int,
        category: str = "Income",
    ) -> dict[str, Any] | dict[str, str]:
        """Total income (INFLOW) for a given ``year``/``month``.

        Defaults to the ``Income`` category (e.g. salary). Returns
        ``{year, month, category, total, transaction_ids}`` in BRL.
        """
        args = {"year": year, "month": month, "category": category}

        async def _run() -> dict[str, Any]:
            txns = await _cached_txns(ctx)
            matched, total = aggregations.income_in_month(txns, year, month, category)
            return {
                "year": year,
                "month": month,
                "category": category,
                "total": total,
                "transaction_ids": [t.id for t in matched if t.id],
            }

        return await _record(ctx, "income_in_month", args, _run)

    @agent.tool
    async def transactions_over(
        ctx: RunContext[Deps],
        amount: float,
        last_n_days: int,
    ) -> dict[str, Any] | dict[str, str]:
        """Find transactions strictly above ``amount`` in the last ``last_n_days``.

        Inclusive window ending today; results sorted by amount descending and
        capped. Returns ``{threshold, last_n_days, matched, transactions}``.
        """
        args = {"amount": amount, "last_n_days": last_n_days}

        async def _run() -> dict[str, Any]:
            txns = await _cached_txns(ctx)
            matched = aggregations.transactions_over(txns, amount, last_n_days, _today(ctx))
            rows = [_compact_txn(t) for t in matched[:MAX_TX_ROWS]]
            return {
                "threshold": amount,
                "last_n_days": last_n_days,
                "matched": len(matched),
                "transactions": rows,
            }

        return await _record(ctx, "transactions_over", args, _run)

    @agent.tool
    async def biggest_recurring_expense(
        ctx: RunContext[Deps],
    ) -> dict[str, Any] | dict[str, str]:
        """Rank recurring expenses (subscriptions, bills) by average amount.

        Groups OUTFLOW by merchant/description and keeps those recurring across at
        least 3 distinct months. Returns ``{recurring_count, top}`` where
        ``recurring_count`` is the TOTAL number of recurring groups and ``top`` is
        the highest-average groups, each with
        ``{description, count, months, avg_amount, total_amount, last_date}``.
        """

        async def _run() -> dict[str, Any]:
            txns = await _cached_txns(ctx)
            ranked = aggregations.recurring_expenses(txns)
            return {"recurring_count": len(ranked), "top": ranked[:MAX_RECURRING]}

        return await _record(ctx, "biggest_recurring_expense", {}, _run)

    @agent.tool
    async def query_transactions(
        ctx: RunContext[Deps],
        group_by: aggregations.GroupBy = "none",
        agg: aggregations.Agg = "sum",
        type: TransactionType | None = None,
        category: str | None = None,
        since: str | None = None,
        until: str | None = None,
        last_n_days: int | None = None,
        amount_gte: float | None = None,
        amount_lte: float | None = None,
        description_contains: str | None = None,
        top: int | None = None,
    ) -> dict[str, Any] | dict[str, str]:
        """General-purpose transaction analytics: filter -> group -> aggregate.

        The flexible fallback for analyses the specific tools don't cover. Filter by
        ``type`` (INFLOW/OUTFLOW), ``category`` (case-insensitive), a date window
        (``since`` / ``until`` as YYYY-MM-DD, or ``last_n_days`` ending today),
        ``amount_gte`` / ``amount_lte``, and ``description_contains``. Then ``group_by``
        one of none/category/subcategory/type/merchant/month/weekday/day/week/year and
        ``agg`` one of sum/count/avg/min/max/median over ``amount`` (``count`` counts
        rows). Buckets return sorted by value descending, optionally capped to ``top``.

        Returns ``{matched, group_by, agg, groups: [{group, value, count}]}``. Prefer
        the specific tools (total_balance, spend_by_category, income_in_month, ...) for
        what they already answer; reach for this for the long tail -- e.g. average
        spend per weekday, transaction count per merchant, or a month-by-month trend.
        """
        args = {
            "group_by": group_by,
            "agg": agg,
            "type": type,
            "category": category,
            "since": since,
            "until": until,
            "last_n_days": last_n_days,
            "amount_gte": amount_gte,
            "amount_lte": amount_lte,
            "description_contains": description_contains,
            "top": top,
        }

        async def _run() -> dict[str, Any]:
            txns = await _cached_txns(ctx)
            since_d = _parse_date(since)
            until_d = _parse_date(until)
            if last_n_days is not None:
                end = _today(ctx)
                since_d = end - timedelta(days=last_n_days - 1)
                until_d = until_d or end
            return aggregations.query_transactions(
                txns,
                type=type,
                category=category,
                since=since_d,
                until=until_d,
                amount_gte=amount_gte,
                amount_lte=amount_lte,
                description_contains=description_contains,
                group_by=group_by,
                agg=agg,
                top=top,
            )

        return await _record(ctx, "query_transactions", args, _run)


def _today(ctx: RunContext[Deps]) -> date:
    """Resolve 'today' from deps if pinned (deterministic eval), else the real date."""
    return ctx.deps.today or date.today()


def _parse_date(value: str | None) -> date | None:
    """Parse a ``YYYY-MM-DD`` string into a ``date`` (``None`` if absent/invalid)."""
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None
