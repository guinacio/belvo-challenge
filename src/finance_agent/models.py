"""Typed domain models for Belvo Open Finance data and agent I/O.

Field names mirror the live MCP responses documented in ``docs/mcp-tools-report.md``.
Every Belvo model uses ``extra="allow"`` so non-standard / drifting fields
(``bank_product_id``, ``subcategory``, ``reference`` ...) flow through without breaking,
and ``populate_by_name=True`` so models can be built from either field name or alias.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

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
    inner_radius: float | None = None  # donut hole radius (px) for pie charts


CardTrend = Literal["up", "down", "neutral"]
CardIntent = Literal["positive", "negative", "neutral", "info"]


class CardSpec(BaseModel):
    """A single KPI card (one metric with optional change/trend annotations).

    ``value`` and ``delta`` are *pre-formatted* display strings (e.g. ``"R$ 4,582.37"``,
    ``"+12%"``) — the model formats them; the renderer just shows them.
    """

    label: str
    value: str
    delta: str | None = None
    trend: CardTrend | None = None
    intent: CardIntent | None = None
    description: str | None = None


AlertVariant = Literal["default", "info", "warning", "destructive", "success"]
BadgeVariant = Literal["default", "secondary", "success", "warning", "destructive", "outline"]
ProgressVariant = Literal["default", "success", "warning", "destructive"]
SparkVariant = Literal["default", "success", "warning", "destructive", "info"]
CellKind = Literal["text", "badge", "progress", "sparkline"]
TextVariant = Literal["h1", "h2", "h3", "subtitle", "muted", "body"]


class AlertSpec(BaseModel):
    """A callout banner that surfaces a computed risk or status prominently."""

    title: str
    description: str | None = None
    variant: AlertVariant = "default"
    icon: str | None = None  # optional lucide icon name, e.g. "triangle-alert"


class BadgeSpec(BaseModel):
    """A small status/category pill (used as a table cell or inline label)."""

    label: str
    variant: BadgeVariant = "default"


class ProgressSpec(BaseModel):
    """A 0..100 progress bar; ``label`` is an optional caption (standalone element)."""

    value: float
    variant: ProgressVariant | None = None
    label: str | None = None


class SparklineSpec(BaseModel):
    """A compact inline trend line built from a sequence of numbers."""

    data: list[float]
    variant: SparkVariant | None = None
    fill: bool = False


class TextSpec(BaseModel):
    """A typography element used as a dashboard section header or caption."""

    text: str
    variant: TextVariant = "body"
    bold: bool = False


class TableColumn(BaseModel):
    """One column of a :class:`TableSpec`; ``cell`` picks how values render."""

    key: str
    header: str
    align: Literal["left", "right", "center"] | None = None
    width: str | None = None
    cell: CellKind = "text"
    sortable: bool | None = None  # per-column override; None -> table-level sortable


class TableSpec(BaseModel):
    """A data table whose cells may be plain text, badges, progress bars, or sparklines.

    Each row is ``{col_key: value}``. The value shape depends on the column's ``cell``:
    text -> str/number; badge -> ``{"label", "variant"}``; progress -> ``{"value",
    "variant"}``; sparkline -> ``{"data": [...], "variant", "fill"}``.
    """

    title: str | None = None
    columns: list[TableColumn]
    rows: list[dict[str, Any]]
    sortable: bool = False
    search: bool = False  # show a global search box above the table
    paginated: bool = False  # split rows into pages
    page_size: int = 10  # rows per page when paginated


class DashboardElement(BaseModel):
    """One panel in a dashboard.

    Exactly one content field (``card``/``chart``/``table``/``text``/``progress``/
    ``alert``) is set, OR ``separator`` is truthy for a full-width horizontal rule.
    """

    card: CardSpec | None = None
    chart: ChartSpec | None = None
    table: TableSpec | None = None
    text: TextSpec | None = None
    progress: ProgressSpec | None = None
    alert: AlertSpec | None = None
    separator: bool | None = None
    span: int | None = None


class DashboardSpec(BaseModel):
    """A composed dashboard: a titled grid of card/chart elements."""

    title: str | None = None
    columns: int = 3
    elements: list[DashboardElement] = Field(default_factory=list)


class AnswerResult(BaseModel):
    """Structured agent output the UI and eval can consume deterministically."""

    answer_text: str
    figures: list[Figure] = Field(default_factory=list)
    supporting_transaction_ids: list[str] = Field(default_factory=list)
    chart: ChartSpec | None = None
    cards: list[CardSpec] = Field(default_factory=list)
    table: TableSpec | None = None
    dashboard: DashboardSpec | None = None
    caveats: list[str] = Field(default_factory=list)
