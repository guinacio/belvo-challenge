"""Unit tests for the pure aggregation functions over a fixed fixture."""

from __future__ import annotations

from datetime import date

import pytest

from finance_agent.aggregations import (
    income_in_month,
    query_transactions,
    recurring_expenses,
    spend_by_category,
    spend_on_category,
    total_balance,
    transactions_over,
)
from finance_agent.models import Account, Merchant, Money, Transaction


def _txn(
    amount: float,
    type_: str,
    category: str,
    value_date: str,
    *,
    merchant: str | None = None,
    description: str | None = None,
    tid: str | None = None,
) -> Transaction:
    return Transaction(
        id=tid,
        amount=amount,
        type=type_,  # type: ignore[arg-type]
        category=category,
        value_date=value_date,
        description=description,
        merchant=Merchant(name=merchant) if merchant else None,
    )


@pytest.fixture
def accounts() -> list[Account]:
    return [
        Account(balance_type="ASSET", balance=Money(current=4582.37)),
        Account(balance_type="ASSET", balance=Money(current=12340.18)),
        Account(balance_type="LIABILITY", balance=Money(current=1842.55)),
    ]


@pytest.fixture
def txns() -> list[Transaction]:
    return [
        _txn(8431.21, "INFLOW", "Income", "2026-05-05", description="SALARIO", tid="i1"),
        _txn(8431.21, "INFLOW", "Income", "2026-04-05", description="SALARIO", tid="i2"),
        _txn(120.00, "OUTFLOW", "Food & Groceries", "2026-05-20", merchant="Pao", tid="f1"),
        _txn(80.00, "OUTFLOW", "Food & Groceries", "2026-05-10", merchant="Pao", tid="f2"),
        _txn(40.00, "OUTFLOW", "Food & Groceries", "2026-04-12", merchant="Pao", tid="f4"),
        _txn(50.00, "OUTFLOW", "Food & Groceries", "2026-03-01", merchant="Pao", tid="f3"),
        _txn(30.27, "OUTFLOW", "Transport", "2026-05-22", merchant="99", tid="t1"),
        _txn(129.90, "OUTFLOW", "Bills & Utilities", "2026-05-22", merchant="Vivo", tid="b1"),
        _txn(129.90, "OUTFLOW", "Bills & Utilities", "2026-04-22", merchant="Vivo", tid="b2"),
        _txn(129.90, "OUTFLOW", "Bills & Utilities", "2026-03-22", merchant="Vivo", tid="b3"),
        _txn(700.00, "OUTFLOW", "Shopping", "2026-05-15", merchant="Loja", tid="s1"),
    ]


def test_total_balance(accounts: list[Account]) -> None:
    result = total_balance(accounts)
    assert result == {"ASSET": 16922.55, "LIABILITY": 1842.55, "net": 15080.0}


def test_spend_by_category_full(txns: list[Transaction]) -> None:
    result = spend_by_category(txns)
    assert result == {
        "Shopping": 700.0,
        "Bills & Utilities": 389.7,
        "Food & Groceries": 290.0,
        "Transport": 30.27,
    }
    # ordered descending by amount
    assert list(result) == ["Shopping", "Bills & Utilities", "Food & Groceries", "Transport"]


def test_spend_by_category_windowed(txns: list[Transaction]) -> None:
    result = spend_by_category(txns, since=date(2026, 5, 1), until=date(2026, 5, 31))
    assert result == {
        "Shopping": 700.0,
        "Bills & Utilities": 129.9,
        "Food & Groceries": 200.0,
        "Transport": 30.27,
    }


def test_spend_on_category(txns: list[Transaction]) -> None:
    # Last 30 days ending 2026-05-22 => since 2026-04-23: f1 (120) + f2 (80) = 200
    assert spend_on_category(txns, "Food & Groceries", 30, date(2026, 5, 22)) == 200.0
    # Case-insensitive category match
    assert spend_on_category(txns, "food & groceries", 30, date(2026, 5, 22)) == 200.0
    # Older charge excluded
    assert spend_on_category(txns, "Food & Groceries", 7, date(2026, 5, 22)) == 120.0


def test_income_in_month(txns: list[Transaction]) -> None:
    matched, total = income_in_month(txns, 2026, 5)
    assert total == 8431.21
    assert [t.id for t in matched] == ["i1"]
    # No income in a month with none
    _, march = income_in_month(txns, 2026, 3)
    assert march == 0.0


def test_transactions_over(txns: list[Transaction]) -> None:
    # > 500 in last 90 days ending 2026-05-22 (since 2026-02-22) includes both salaries
    over = transactions_over(txns, 500.0, 90, date(2026, 5, 22))
    assert [t.id for t in over] == ["i1", "i2", "s1"]  # 8431.21, 8431.21, 700.0 (sorted desc)
    # Tighter 30-day window excludes the April salary (i2)
    assert [t.id for t in transactions_over(txns, 500.0, 30, date(2026, 5, 22))] == ["i1", "s1"]


def test_recurring_expenses(txns: list[Transaction]) -> None:
    result = recurring_expenses(txns)
    keys = [r["description"] for r in result]
    # Vivo (3 months) and Pao (3 months) qualify; ranked by avg_amount desc.
    assert keys == ["Vivo", "Pao"]
    vivo = result[0]
    assert vivo["months"] == 3
    assert vivo["count"] == 3
    assert vivo["avg_amount"] == 129.9
    assert vivo["total_amount"] == 389.7
    assert vivo["last_date"] == "2026-05-22"


def test_query_by_category_sum(txns: list[Transaction]) -> None:
    # Mirrors spend_by_category over OUTFLOW, but via the general aggregator.
    result = query_transactions(txns, type="OUTFLOW", group_by="category", agg="sum")
    assert result["matched"] == 9
    assert result["groups"] == [
        {"group": "Shopping", "value": 700.0, "count": 1},
        {"group": "Bills & Utilities", "value": 389.7, "count": 3},
        {"group": "Food & Groceries", "value": 290.0, "count": 4},
        {"group": "Transport", "value": 30.27, "count": 1},
    ]


def test_query_count_by_type(txns: list[Transaction]) -> None:
    result = query_transactions(txns, group_by="type", agg="count")
    assert result["matched"] == 11
    assert result["groups"] == [
        {"group": "OUTFLOW", "value": 9.0, "count": 9},
        {"group": "INFLOW", "value": 2.0, "count": 2},
    ]


def test_query_by_month_sum(txns: list[Transaction]) -> None:
    result = query_transactions(txns, type="OUTFLOW", group_by="month", agg="sum")
    assert result["groups"] == [
        {"group": "2026-05", "value": 1060.17, "count": 5},
        {"group": "2026-03", "value": 179.9, "count": 2},
        {"group": "2026-04", "value": 169.9, "count": 2},
    ]


def test_query_none_sum_inflow(txns: list[Transaction]) -> None:
    result = query_transactions(txns, type="INFLOW", group_by="none", agg="sum")
    assert result["matched"] == 2
    assert result["groups"] == [{"group": "all", "value": 16862.42, "count": 2}]


def test_query_median_filtered(txns: list[Transaction]) -> None:
    # Food amounts [120, 80, 40, 50] -> sorted [40, 50, 80, 120] -> median 65.0.
    # Category match is case-insensitive.
    result = query_transactions(
        txns, type="OUTFLOW", category="food & groceries", group_by="category", agg="median"
    )
    assert result["groups"] == [{"group": "Food & Groceries", "value": 65.0, "count": 4}]


def test_query_amount_filter_and_top(txns: list[Transaction]) -> None:
    # Outflows >= 100: f1 (Food), b1/b2/b3 (Bills), s1 (Shopping) -> 5 rows; top 2 buckets.
    result = query_transactions(
        txns, type="OUTFLOW", amount_gte=100, group_by="category", agg="count", top=2
    )
    assert result["matched"] == 5
    assert result["groups"] == [
        {"group": "Bills & Utilities", "value": 3.0, "count": 3},
        {"group": "Food & Groceries", "value": 1.0, "count": 1},
    ]
