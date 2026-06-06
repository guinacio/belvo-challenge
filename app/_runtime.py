"""Runtime plumbing for the Streamlit frontend.

This module isolates the awkward bits of driving an async Pydantic AI agent from
Streamlit's synchronous, rerun-on-every-interaction execution model:

* :func:`ensure_api_key` -- bridge the ``.env`` Anthropic key into ``os.environ``
  (the provider reads the canonical variable, not our ``Settings``).
* :func:`get_loop` / :func:`run_async` -- a single persistent event loop so that
  the agent's MCP client connections are not torn down between turns.
* :func:`build_settings` -- apply the sidebar overrides (model/temperature) onto
  the cached base settings.
* :func:`get_skill_store` -- a cached :class:`SkillStore` over the bundled + user
  skill directories.
* :func:`ChartServer` / :func:`ensure_chart_server` -- probe the externally
  managed chart MCP server (e.g. the Docker service), returning whether charts
  are available.
* :func:`tcp_reachable` -- a tiny TCP probe used for MCP status indicators.

Everything here is import-safe without a running event loop or API key so the
Streamlit page can present a clean error instead of a traceback.
"""

from __future__ import annotations

import asyncio
import os
import socket
import sys
from dataclasses import dataclass
from pathlib import Path
from threading import Thread
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

if TYPE_CHECKING:
    from collections.abc import Coroutine
    from concurrent.futures import Future

    from finance_agent.config import Settings
    from finance_agent.skills.store import SkillStore

# The repo root holds ``chart_mcp`` (not installed as a package), so it must be on
# ``sys.path`` for ``import chart_mcp`` to resolve when running via ``streamlit run``.
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def ensure_api_key(settings: Settings) -> bool:
    """Mirror the Anthropic key from ``Settings`` (``.env``) into ``os.environ``.

    Pydantic AI's Anthropic provider reads ``ANTHROPIC_API_KEY`` from the process
    environment directly. Returns ``True`` when a key is available afterwards.
    """
    if settings.anthropic_api_key and not os.environ.get("ANTHROPIC_API_KEY"):
        os.environ["ANTHROPIC_API_KEY"] = settings.anthropic_api_key
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


# --------------------------------------------------------------------------- #
# Persistent event loop
# --------------------------------------------------------------------------- #


class _LoopHolder:
    """Owns a single background event loop shared across Streamlit reruns.

    Reusing one loop (rather than ``asyncio.run`` per turn) keeps async
    resources stable and avoids "attached to a different loop" errors that arise
    when MCP client objects outlive the loop that created them.
    """

    def __init__(self) -> None:
        self._loop = asyncio.new_event_loop()
        self._thread = Thread(target=self._loop.run_forever, name="agent-loop", daemon=True)
        self._thread.start()

    def run(self, coro: Coroutine[Any, Any, Any]) -> Any:
        """Run ``coro`` to completion on the background loop and return its result."""
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return future.result()

    def submit(self, coro: Coroutine[Any, Any, Any]) -> Future[Any]:
        """Schedule ``coro`` on the background loop and return its ``Future``.

        Unlike :meth:`run`, this does *not* block: the caller can drain results
        produced by the coroutine (e.g. via a thread-safe queue) and call
        ``future.result()`` afterwards to surface any exception. This is the hook
        the streaming chat path uses to drive ``agent.iter`` while the Streamlit
        thread consumes events live.
        """
        return asyncio.run_coroutine_threadsafe(coro, self._loop)


_LOOP_HOLDER: _LoopHolder | None = None


def get_loop() -> _LoopHolder:
    """Return the process-wide background loop, creating it on first use."""
    global _LOOP_HOLDER
    if _LOOP_HOLDER is None:
        _LOOP_HOLDER = _LoopHolder()
    return _LOOP_HOLDER


def run_async(coro: Coroutine[Any, Any, Any]) -> Any:
    """Drive an async coroutine from Streamlit's synchronous context."""
    return get_loop().run(coro)


# --------------------------------------------------------------------------- #
# Settings & skill store
# --------------------------------------------------------------------------- #


def build_settings(model: str, temperature: float) -> Settings:
    """Return base settings with the sidebar model/temperature overrides applied."""
    from finance_agent.config import get_settings

    return get_settings().model_copy(update={"model": model, "temperature": temperature})


def get_skill_store(settings: Settings) -> SkillStore:
    """Construct a :class:`SkillStore` over the bundled then user skill dirs.

    Bundled directory is first (fallback) and the user directory is last (so it
    shadows bundled skills and receives new ``save()`` writes).
    """
    from finance_agent.skills.store import SkillStore

    return SkillStore([settings.skills_dir, settings.user_skills_dir])


# --------------------------------------------------------------------------- #
# Network probes & chart MCP lifecycle
# --------------------------------------------------------------------------- #


def tcp_reachable(host: str, port: int, timeout: float = 1.0) -> bool:
    """Return ``True`` when a TCP connection to ``host:port`` succeeds quickly."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def url_reachable(url: str, timeout: float = 1.0) -> bool:
    """Return ``True`` when the host/port behind ``url`` accepts a TCP connection."""
    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    return tcp_reachable(host, port, timeout=timeout)


@dataclass
class ChartServer:
    """Reachability verdict for the externally managed chart MCP server."""

    available: bool
    detail: str


def ensure_chart_server(settings: Settings) -> ChartServer:
    """Probe the externally managed chart MCP server (the Docker service).

    The app does not spawn the chart server itself -- run it via
    ``docker compose up`` (or ``python -m chart_mcp.server``). Returns whether it
    is reachable so the caller can enable or disable charts for the session.
    """
    if tcp_reachable(settings.chart_mcp_host, settings.chart_mcp_port):
        return ChartServer(available=True, detail="reachable")
    return ChartServer(available=False, detail="not reachable")
