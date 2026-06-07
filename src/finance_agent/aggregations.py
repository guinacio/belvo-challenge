"""Deterministic financial aggregations.

Pure functions over ``list[Transaction]`` / ``list[Account]`` -- no I/O. The agent
orchestrates and explains; the arithmetic runs here so results are verifiable and
the eval can assert exact numbers.

Conventions (per ``docs/mcp-tools-report.md``): ``amount`` is always positive with
direction in ``type`` (``INFLOW``/``OUTFLOW``); dates are ``YYYY-MM-DD`` strings;
currency is BRL.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import mean, median
from typing import Any, Literal

from finance_agent.models import Account, Transaction, TransactionType


def _parse_date(value: str | None) -> date | None:
    """Parse a ``YYYY-MM-DD`` date string, returning ``None`` if absent/invalid."""
    if not value:
        return None
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _txn_date(txn: Transaction) -> date | None:
    """Best-effort transaction date (``value_date``, falling back to accounting)."""
    return _parse_date(txn.value_date) or _parse_date(txn.accounting_date)


def total_balance(accounts: list[Account]) -> dict[str, float]:
    """Sum current balances split by ``balance_type``.

    Returns ``{"ASSET": ..., "LIABILITY": ..., "net": ASSET - LIABILITY}``.
    """
    assets = 0.0
    liabilities = 0.0
    for account in accounts:
        current = account.balance.current if account.balance else None
        if current is None:
            continue
        if account.balance_type == "LIABILITY":
            liabilities += current
        else:
            assets += current
    return {
        "ASSET": round(assets, 2),
        "LIABILITY": round(liabilities, 2),
        "net": round(assets - liabilities, 2),
    }


def spend_by_category(
    txns: list[Transaction],
    since: date | None = None,
    until: date | None = None,
) -> dict[str, float]:
    """Total OUTFLOW per category within the optional ``[since, until]`` window.

    Returns a mapping ``category -> total spent``, sorted descending by amount.
    """
    totals: dict[str, float] = defaultdict(float)
    for txn in txns:
        if txn.type != "OUTFLOW":
            continue
        when = _txn_date(txn)
        if since is not None and (when is None or when < since):
            continue
        if until is not None and (when is None or when > until):
            continue
        totals[txn.category or "Uncategorized"] += txn.amount
    return {k: round(v, 2) for k, v in sorted(totals.items(), key=lambda kv: kv[1], reverse=True)}


def spend_on_category(
    txns: list[Transaction],
    category: str,
    last_n_days: int,
    today: date,
) -> float:
    """Total OUTFLOW for ``category`` over the last ``last_n_days`` ending ``today``.

    The window is inclusive: ``[today - (last_n_days - 1), today]``.
    """
    since = today - timedelta(days=last_n_days - 1)
    target = category.casefold()
    total = 0.0
    for txn in txns:
        if txn.type != "OUTFLOW" or (txn.category or "").casefold() != target:
            continue
        when = _txn_date(txn)
        if when is None or when < since or when > today:
            continue
        total += txn.amount
    return round(total, 2)


def income_in_month(
    txns: list[Transaction],
    year: int,
    month: int,
    category: str = "Income",
) -> tuple[list[Transaction], float]:
    """Return INFLOW transactions in ``category`` for ``year``/``month`` and their total."""
    target = category.casefold()
    matched: list[Transaction] = []
    total = 0.0
    for txn in txns:
        if txn.type != "INFLOW" or (txn.category or "").casefold() != target:
            continue
        when = _txn_date(txn)
        if when is None or when.year != year or when.month != month:
            continue
        matched.append(txn)
        total += txn.amount
    return matched, round(total, 2)


def transactions_over(
    txns: list[Transaction],
    amount: float,
    last_n_days: int,
    today: date,
) -> list[Transaction]:
    """Return transactions with ``amount`` strictly greater than the threshold.

    Restricted to the inclusive window ``[today - (last_n_days - 1), today]`` and
    sorted by amount descending.
    """
    since = today - timedelta(days=last_n_days - 1)
    matched: list[Transaction] = []
    for txn in txns:
        if txn.amount <= amount:
            continue
        when = _txn_date(txn)
        if when is None or when < since or when > today:
            continue
        matched.append(txn)
    matched.sort(key=lambda t: t.amount, reverse=True)
    return matched


_DIGITS = re.compile(r"\d+")


def _merchant_key(txn: Transaction) -> str:
    """Stable grouping key for recurring detection (merchant name or normalized desc)."""
    if txn.merchant and txn.merchant.name:
        return txn.merchant.name.strip().casefold()
    desc = (txn.description or "").strip().casefold()
    return _DIGITS.sub("", desc).strip()


def recurring_expenses(txns: list[Transaction]) -> list[dict[str, Any]]:
    """Rank recurring OUTFLOW merchant/description groups with monthly cadence.

    A group is "recurring" when it has charges in at least 3 distinct months.
    Each entry: ``{key, description, count, months, avg_amount, total_amount, last_date}``,
    ranked by ``avg_amount`` descending.
    """
    groups: dict[str, list[Transaction]] = defaultdict(list)
    for txn in txns:
        if txn.type != "OUTFLOW":
            continue
        key = _merchant_key(txn)
        if not key:
            continue
        groups[key].append(txn)

    results: list[dict[str, Any]] = []
    for key, members in groups.items():
        months = {(d.year, d.month) for d in (_txn_date(t) for t in members) if d is not None}
        if len(months) < 3:
            continue
        amounts = [t.amount for t in members]
        dates = sorted(d for d in (_txn_date(t) for t in members) if d is not None)
        sample = next((t for t in members if t.merchant and t.merchant.name), members[0])
        description = (
            sample.merchant.name
            if sample.merchant and sample.merchant.name
            else (sample.description or key)
        )
        results.append(
            {
                "key": key,
                "description": description,
                "count": len(members),
                "months": len(months),
                "avg_amount": round(mean(amounts), 2),
                "total_amount": round(sum(amounts), 2),
                "last_date": dates[-1].isoformat() if dates else None,
            }
        )

    results.sort(key=lambda r: r["avg_amount"], reverse=True)
    return results


GroupBy = Literal[
    "none", "category", "subcategory", "type", "merchant", "month", "weekday", "day", "week", "year"
]
"""Dimension to bucket transactions by in :func:`query_transactions`."""

Agg = Literal["sum", "count", "avg", "min", "max", "median"]
"""Reduction applied to each bucket's ``amount`` values in :func:`query_transactions`."""


def _group_key(txn: Transaction, group_by: GroupBy) -> str:
    """Return ``txn``'s bucket label under ``group_by`` (readable, never empty)."""
    if group_by == "none":
        return "all"
    if group_by == "category":
        return txn.category or "Uncategorized"
    if group_by == "subcategory":
        return txn.subcategory or "Uncategorized"
    if group_by == "type":
        return txn.type or "UNKNOWN"
    if group_by == "merchant":
        if txn.merchant and txn.merchant.name:
            return txn.merchant.name
        return (txn.description or "").strip() or "Unknown"
    when = _txn_date(txn)
    if when is None:
        return "Unknown date"
    if group_by == "month":
        return f"{when.year:04d}-{when.month:02d}"
    if group_by == "weekday":
        return when.strftime("%A")
    if group_by == "day":
        return when.isoformat()
    if group_by == "week":
        iso = when.isocalendar()
        return f"{iso.year:04d}-W{iso.week:02d}"
    return f"{when.year:04d}"  # group_by == "year"


def _reduce(amounts: list[float], agg: Agg) -> float:
    """Reduce a bucket's ``amounts`` to a single value under ``agg`` (``count`` ignores them)."""
    if agg == "count":
        return float(len(amounts))
    if not amounts:
        return 0.0
    if agg == "sum":
        return sum(amounts)
    if agg == "avg":
        return mean(amounts)
    if agg == "min":
        return min(amounts)
    if agg == "max":
        return max(amounts)
    return median(amounts)


def query_transactions(
    txns: list[Transaction],
    *,
    type: TransactionType | None = None,
    category: str | None = None,
    since: date | None = None,
    until: date | None = None,
    amount_gte: float | None = None,
    amount_lte: float | None = None,
    description_contains: str | None = None,
    group_by: GroupBy = "none",
    agg: Agg = "sum",
    top: int | None = None,
) -> dict[str, Any]:
    """General ``filter -> group -> aggregate`` over transactions.

    Filters (all optional, AND-combined): ``type`` (INFLOW/OUTFLOW), ``category``
    (exact, case-insensitive), the inclusive date window ``[since, until]``,
    ``amount_gte`` / ``amount_lte``, and ``description_contains`` (case-insensitive
    substring). Surviving rows are bucketed by ``group_by`` and each bucket's
    ``amount`` values reduced by ``agg`` (``count`` ignores amounts). Buckets are
    sorted by the aggregated value descending, optionally capped to the ``top`` N.

    Returns ``{"matched", "group_by", "agg", "groups"}`` where ``matched`` is the row
    count after filtering and each group is ``{"group", "value", "count"}``. For
    ``group_by="none"`` there is a single ``"all"`` bucket. This is the general
    fallback; the specific aggregations stay the primary, precise path.
    """
    target_cat = category.casefold() if category else None
    needle = description_contains.casefold() if description_contains else None

    grouped: dict[str, list[float]] = defaultdict(list)
    matched = 0
    for txn in txns:
        if type is not None and txn.type != type:
            continue
        if target_cat is not None and (txn.category or "").casefold() != target_cat:
            continue
        if amount_gte is not None and txn.amount < amount_gte:
            continue
        if amount_lte is not None and txn.amount > amount_lte:
            continue
        if needle is not None and needle not in (txn.description or "").casefold():
            continue
        when = _txn_date(txn)
        if since is not None and (when is None or when < since):
            continue
        if until is not None and (when is None or when > until):
            continue
        matched += 1
        grouped[_group_key(txn, group_by)].append(txn.amount)

    groups: list[dict[str, Any]] = [
        {"group": key, "value": round(_reduce(amounts, agg), 2), "count": len(amounts)}
        for key, amounts in grouped.items()
    ]
    groups.sort(key=lambda g: g["value"], reverse=True)
    if top is not None:
        groups = groups[: max(top, 0)]
    return {"matched": matched, "group_by": group_by, "agg": agg, "groups": groups}
