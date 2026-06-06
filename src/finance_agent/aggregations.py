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
from statistics import mean
from typing import Any

from finance_agent.models import Account, Transaction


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
