"""Typed domain models for Belvo Open Finance data and agent I/O.

Field names mirror the live MCP responses documented in ``docs/mcp-tools-report.md``.
Every Belvo model uses ``extra="allow"`` so non-standard / drifting fields
(``bank_product_id``, ``subcategory``, ``reference`` ...) flow through without breaking,
and ``populate_by_name=True`` so models can be built from either field name or alias.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

_BELVO_CONFIG = ConfigDict(extra="allow", populate_by_name=True)

TransactionType = Literal["INFLOW", "OUTFLOW"]
BalanceType = Literal["ASSET", "LIABILITY"]


class Money(BaseModel):
    """Account balance breakdown (all values in the account currency)."""

    model_config = _BELVO_CONFIG

    current: float | None = None
    available: float | None = None
    blocked: float | None = None
    automatically_invested: float | None = None


class Institution(BaseModel):
    """Financial institution reference."""

    model_config = _BELVO_CONFIG

    name: str | None = None
    type: str | None = None


class DocumentId(BaseModel):
    """Owner identity document (e.g. CPF)."""

    model_config = _BELVO_CONFIG

    type: str | None = None
    number: str | None = None


class Owner(BaseModel):
    """Account owner (one synthetic user in this dataset)."""

    model_config = _BELVO_CONFIG

    id: str | None = None
    link: str | None = None
    display_name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    second_last_name: str | None = None
    email: str | None = None
    phone_number: str | None = None
    address: str | None = None
    document_id: DocumentId | None = None
    institution: Institution | None = None


class Account(BaseModel):
    """A bank account, savings account, or credit card."""

    model_config = _BELVO_CONFIG

    id: str | None = None
    link: str | None = None
    institution: Institution | None = None
    category: str | None = None
    balance_type: BalanceType | None = None
    type: str | None = None
    name: str | None = None
    number: str | None = None
    agency: str | None = None
    currency: str | None = None
    balance: Money | None = None
    credit_data: dict[str, Any] | None = None


class Merchant(BaseModel):
    """Transaction merchant reference."""

    model_config = _BELVO_CONFIG

    name: str | None = None
    logo: str | None = None
    website: str | None = None


class Transaction(BaseModel):
    """A single transaction.

    ``amount`` is always positive; direction is given by ``type``
    (``INFLOW`` / ``OUTFLOW``). The embedded ``account`` is a lean reference.
    """

    model_config = _BELVO_CONFIG

    id: str | None = None
    account: Account | None = None
    value_date: str | None = None
    accounting_date: str | None = None
    amount: float
    balance: float | None = None
    currency: str | None = None
    description: str | None = None
    merchant: Merchant | None = None
    category: str | None = None
    subcategory: str | None = None
    type: TransactionType
    status: str | None = None
    credit_card_data: dict[str, Any] | None = None


# --------------------------------------------------------------------------- #
# Agent I/O models
# --------------------------------------------------------------------------- #


class Figure(BaseModel):
    """A single labelled numeric result surfaced in an answer."""

    label: str
    value: float
    currency: str = "BRL"


class ChartSpec(BaseModel):
    """A compact, renderer-agnostic chart specification."""

    kind: Literal["bar", "line", "pie"]
    title: str
    data: list[dict[str, Any]]
    x_key: str | None = None
    series: list[str] | None = None
    value_key: str | None = None
    name_key: str | None = None


class AnswerResult(BaseModel):
    """Structured agent output the UI and eval can consume deterministically."""

    answer_text: str
    figures: list[Figure] = []
    supporting_transaction_ids: list[str] = []
    chart: ChartSpec | None = None
    caveats: list[str] = []
