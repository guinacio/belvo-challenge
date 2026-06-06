"""Live integration tests against the Belvo MCP on :8000.

These prove the two drift handlers (T-1 pagination, O-1 owner unwrap). They skip
gracefully when the MCP is unreachable so the suite stays green offline.
"""

from __future__ import annotations

import socket
from urllib.parse import urlparse

import pytest

from finance_agent.config import Settings
from finance_agent.data_access import DataAccess


def _mcp_reachable(url: str) -> bool:
    parsed = urlparse(url)
    host = parsed.hostname or "localhost"
    port = parsed.port or 80
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


_SETTINGS = Settings()

pytestmark = pytest.mark.skipif(
    not _mcp_reachable(_SETTINGS.belvo_mcp_url),
    reason="Belvo MCP not reachable on :8000",
)


async def test_get_all_transactions_returns_350() -> None:
    """T-1: paginating by page (not cursor) returns the full 350 rows."""
    async with DataAccess(_SETTINGS) as data:
        txns = await data.get_all_transactions()
    assert len(txns) == 350
    assert all(t.amount > 0 for t in txns)
    assert {t.type for t in txns} <= {"INFLOW", "OUTFLOW"}


async def test_get_owner_unwraps_bare_array() -> None:
    """O-1: the bare-array owner payload is normalized to a single Owner."""
    async with DataAccess(_SETTINGS) as data:
        owner = await data.get_owner()
    assert owner.display_name == "Beatriz Martins de Souza"


async def test_list_accounts_returns_three() -> None:
    async with DataAccess(_SETTINGS) as data:
        accounts = await data.list_accounts()
    assert len(accounts) == 3
    categories = {a.category for a in accounts}
    assert categories == {"CHECKING_ACCOUNT", "SAVINGS_ACCOUNT", "CREDIT_CARD"}
