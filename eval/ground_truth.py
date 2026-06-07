"""Ground-truth answers computed directly from the live Belvo dataset.

Every TRUE answer is derived from the live MCP data via :class:`DataAccess` and the
pure functions in :mod:`finance_agent.aggregations` -- nothing is hardcoded. The
harness loads a :class:`Dataset` snapshot once and passes it to each ground-truth
function named in ``cases.yaml``.

Deterministic "today"
----------------------
Time-relative windows ("last 30 days", "this month") are anchored to a fixed
``today`` = the latest transaction ``value_date`` in the dataset, exposed as
``Dataset.anchor_today``. The dataset is a static synthetic snapshot, so anchoring
to its most recent transaction (rather than the wall clock) keeps every window
deterministic and ensures the agent -- given the same anchor via ``Deps.today`` --
agrees with the ground truth.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from finance_agent import aggregations
from finance_agent.aggregations import _txn_date  # internal helper, reused intentionally
from finance_agent.config import Settings
from finance_agent.data_access import DataAccess
from finance_agent.models import Account, Transaction


@dataclass(frozen=True)
class Dataset:
    """An immutable snapshot of the live dataset plus the deterministic anchor."""

    accounts: list[Account]
    transactions: list[Transaction]
    anchor_today: date


@dataclass(frozen=True)
class GroundTruth:
    """A ground-truth result: a primary numeric ``value`` plus a human note."""

    value: float
    unit: str
    note: str


async def load_dataset(settings: Settings) -> Dataset:
    """Fetch accounts + all transactions from the live MCP and derive the anchor.

    The anchor ``today`` is the maximum transaction ``value_date`` in the dataset.
    """
    async with DataAccess(settings) as data:
        accounts = await data.list_accounts()
        transactions = await data.get_all_transactions()

    dates = [d for d in (_txn_date(t) for t in transactions) if d is not None]
    if not dates:
        raise ValueError("dataset has no dated transactions; cannot anchor 'today'")
    return Dataset(accounts=accounts, transactions=transactions, anchor_today=max(dates))


# --------------------------------------------------------------------------- #
# Ground-truth functions. Each takes (dataset, **params) and returns GroundTruth.
# The `value` is the primary figure the agent is expected to report.
# --------------------------------------------------------------------------- #


def current_net_balance(ds: Dataset) -> GroundTruth:
    """Net worth across all accounts: total assets minus total liabilities."""
    totals = aggregations.total_balance(ds.accounts)
    return GroundTruth(
        value=totals["net"],
        unit="BRL",
        note=f"ASSET {totals['ASSET']} - LIABILITY {totals['LIABILITY']} = net {totals['net']}",
    )


def spend_on_category_window(ds: Dataset, *, category: str, last_n_days: int) -> GroundTruth:
    """Total OUTFLOW for ``category`` over the last ``last_n_days`` ending the anchor."""
    total = aggregations.spend_on_category(ds.transactions, category, last_n_days, ds.anchor_today)
    return GroundTruth(
        value=total,
        unit="BRL",
        note=f"{category} spend in last {last_n_days}d ending {ds.anchor_today}",
    )


def income_this_month(ds: Dataset, *, category: str = "Income") -> GroundTruth:
    """Total INFLOW in ``category`` for the anchor month (the 'current' month)."""
    matched, total = aggregations.income_in_month(
        ds.transactions, ds.anchor_today.year, ds.anchor_today.month, category
    )
    note = f"{category} INFLOW for {ds.anchor_today:%Y-%m}: {len(matched)} txn(s) totalling {total}"
    return GroundTruth(value=total, unit="BRL", note=note)


def largest_transaction_over(ds: Dataset, *, amount: float, last_n_days: int) -> GroundTruth:
    """Amount of the single largest transaction above ``amount`` in the window.

    ``transactions_over`` filters on absolute amount (any direction) and sorts
    descending, so the first row is the largest.
    """
    matched = aggregations.transactions_over(ds.transactions, amount, last_n_days, ds.anchor_today)
    if not matched:
        return GroundTruth(
            value=0.0, unit="BRL", note=f"no transaction > {amount} in last {last_n_days}d"
        )
    top = matched[0]
    return GroundTruth(
        value=top.amount,
        unit="BRL",
        note=f"largest of {len(matched)} txns > {amount}: {top.description!r} = {top.amount}",
    )


def biggest_recurring_avg(ds: Dataset) -> GroundTruth:
    """Average amount of the top recurring expense (ranked by average amount)."""
    ranked = aggregations.recurring_expenses(ds.transactions)
    if not ranked:
        return GroundTruth(value=0.0, unit="BRL", note="no recurring expenses detected")
    top = ranked[0]
    note = (
        f"top recurring {top['description']!r}: avg {top['avg_amount']} over {top['months']} months"
    )
    return GroundTruth(value=float(top["avg_amount"]), unit="BRL", note=note)


def recurring_count(ds: Dataset) -> GroundTruth:
    """Number of recurring OUTFLOW groups (>= 3 distinct months)."""
    ranked = aggregations.recurring_expenses(ds.transactions)
    names = ", ".join(str(r["description"]) for r in ranked)
    return GroundTruth(
        value=float(len(ranked)),
        unit="count",
        note=f"{len(ranked)} recurring groups: {names}",
    )


def top_month_spend(ds: Dataset) -> GroundTruth:
    """Highest single calendar-month total OUTFLOW (spend grouped by month).

    Exercises the general ``query_transactions`` aggregator (``group_by="month"``,
    ``agg="sum"``) that the specific tools don't cover; the primary figure is the
    top month's total spend.
    """
    result = aggregations.query_transactions(
        ds.transactions, type="OUTFLOW", group_by="month", agg="sum"
    )
    groups = result["groups"]
    if not groups:
        return GroundTruth(value=0.0, unit="BRL", note="no outflow transactions")
    top = groups[0]  # sorted by value descending
    return GroundTruth(
        value=float(top["value"]),
        unit="BRL",
        note=f"highest-spend month {top['group']} = {top['value']} over {top['count']} txns",
    )


#: Signature shared by every ground-truth function: ``(dataset, **params) -> GroundTruth``.
GroundTruthFn = Callable[..., GroundTruth]

#: Registry mapping the ``fn`` name in ``cases.yaml`` to its callable.
GROUND_TRUTH_FNS: dict[str, GroundTruthFn] = {
    "current_net_balance": current_net_balance,
    "spend_on_category_window": spend_on_category_window,
    "income_this_month": income_this_month,
    "largest_transaction_over": largest_transaction_over,
    "biggest_recurring_avg": biggest_recurring_avg,
    "recurring_count": recurring_count,
    "top_month_spend": top_month_spend,
}
