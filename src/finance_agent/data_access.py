"""Safe data-access layer over the Belvo Open Finance MCP.

This layer absorbs the two MCP drifts documented in ``docs/mcp-tools-report.md``:

* **T-1** ``list_transactions`` ``next``/``previous`` cursors are *always* ``null``.
  We paginate by incrementing ``page`` until a short page is returned -- never by
  following the cursor (which would silently drop ~348 rows).
* **O-1** ``get_owners`` returns a bare array (FastMCP-wrapped as ``{"result": [...]}``),
  not a ``{count, next, previous, results}`` envelope. We normalize both shapes.
"""

from __future__ import annotations

from contextlib import AsyncExitStack
from types import TracebackType
from typing import Any

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from finance_agent.config import Settings
from finance_agent.mcp_client import build_belvo_client
from finance_agent.models import Account, Owner, Transaction

#: Belvo caps ``page_size`` at 500 (drift A-5/T-5); use it to minimize round trips.
PAGE_SIZE = 500


def _structured(result: Any) -> Any:
    """Extract the structured payload from a FastMCP ``CallToolResult``.

    Prefers ``structured_content`` (raw JSON), falling back to ``data`` and then
    to the first text content block parsed as JSON.
    """
    structured = getattr(result, "structured_content", None)
    if structured is not None:
        return structured
    data = getattr(result, "data", None)
    if data is not None:
        return data
    return result


def _unwrap_list(payload: Any) -> list[dict[str, Any]]:
    """Normalize any Belvo list shape into a plain list of dicts.

    Handles: a bare list; a FastMCP ``{"result": [...]}`` wrapper (O-1); and a
    Belvo ``{count, next, previous, results}`` envelope.
    """
    if isinstance(payload, list):
        return list(payload)
    if isinstance(payload, dict):
        for key in ("results", "result"):
            value = payload.get(key)
            if isinstance(value, list):
                return list(value)
    return []


def _clean_filters(filters: dict[str, Any]) -> dict[str, Any]:
    """Drop ``None`` filter values so the MCP receives only set parameters."""
    return {k: v for k, v in filters.items() if v is not None}


class DataAccess:
    """Async context manager wrapping a ``fastmcp.Client`` to the Belvo MCP.

    Usage::

        async with DataAccess(settings) as data:
            txns = await data.get_all_transactions()
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: Client[StreamableHttpTransport] = build_belvo_client(settings)
        self._stack = AsyncExitStack()
        self._all_transactions: list[Transaction] | None = None

    async def __aenter__(self) -> DataAccess:
        await self._stack.enter_async_context(self._client)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self._stack.aclose()

    async def _call(self, name: str, arguments: dict[str, Any]) -> Any:
        result = await self._client.call_tool(name, arguments)
        return _structured(result)

    async def get_owner(self) -> Owner:
        """Return the (single) account owner, normalizing the O-1 bare-array shape."""
        payload = await self._call("get_owners", {})
        owners = _unwrap_list(payload)
        if not owners:
            raise ValueError("get_owners returned no owners")
        return Owner.model_validate(owners[0])

    async def list_accounts(self, **filters: Any) -> list[Account]:
        """List accounts, optionally filtered (category, currency, balance__gte ...)."""
        payload = await self._call("list_accounts", _clean_filters(filters))
        return [Account.model_validate(item) for item in _unwrap_list(payload)]

    async def iter_transactions(self, **filters: Any) -> list[Transaction]:
        """List transactions across all pages, absorbing the T-1 cursor drift.

        Pages by incrementing ``page`` until a page shorter than ``PAGE_SIZE`` is
        returned. Never relies on ``next``/``previous`` (always ``null`` here).
        """
        clean = _clean_filters(filters)
        clean.setdefault("page_size", PAGE_SIZE)
        page_size = int(clean["page_size"])

        collected: list[Transaction] = []
        page = 1
        while True:
            payload = await self._call("list_transactions", {**clean, "page": page})
            rows = _unwrap_list(payload)
            collected.extend(Transaction.model_validate(row) for row in rows)
            if len(rows) < page_size:
                break
            page += 1
        return collected

    async def get_all_transactions(self) -> list[Transaction]:
        """Return all transactions, cached for the lifetime of this instance."""
        if self._all_transactions is None:
            self._all_transactions = await self.iter_transactions()
        return self._all_transactions
