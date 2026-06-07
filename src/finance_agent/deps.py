"""The per-run dependency bundle injected into agent tools and instructions.

Kept in its own module (rather than ``agent.py``) so that ``tools.py`` can import
``Deps`` at runtime without a circular import. Pydantic AI resolves each tool's
type hints via ``get_type_hints`` when the tool is registered, so ``Deps`` must be a
real, importable name in the tools module's namespace -- not merely a
``TYPE_CHECKING`` symbol. ``finance_agent.agent`` re-exports ``Deps`` to satisfy the
``finance_agent.agent.Deps`` contract.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

from finance_agent.observability import TraceBuffer

if TYPE_CHECKING:
    from finance_agent.config import Settings
    from finance_agent.data_access import DataAccess
    from finance_agent.models import Transaction


@dataclass
class Deps:
    """Per-run dependency bundle injected into tools and instructions.

    ``transactions`` is a session cache populated lazily by aggregation tools so a
    multi-tool answer fetches the full transaction history at most once. ``today``
    pins the reference date for deterministic, time-relative evals (``None`` => the
    real current date). ``skill_store`` is typed loosely to avoid a hard import on
    the sibling ``finance_agent.skills.store`` module. ``pending_skill`` is a skill
    *proposal* staged by ``save_skill`` ({"name", "description", "body"}); it is NOT
    written to disk -- the UI surfaces it for the user to review and confirm.
    """

    data: DataAccess
    settings: Settings
    trace: TraceBuffer = field(default_factory=TraceBuffer)
    skill_store: Any | None = None
    transactions: list[Transaction] | None = None
    today: date | None = None
    pending_skill: dict[str, str] | None = None
