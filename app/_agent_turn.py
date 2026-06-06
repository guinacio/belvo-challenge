"""Drive a single agent turn end-to-end for the chat UI.

A turn must run inside an event loop, open the Belvo data layer, build a fresh
:class:`Deps` (with a per-turn :class:`TraceBuffer`), and -- when charts are on --
open the agent so the chart MCP toolset connects.

:func:`run_turn` runs one turn to completion on the shared background loop and
returns a :class:`TurnResult` bundling the final :class:`AnswerResult`, the
updated pydantic-ai message history, the per-turn trace records, and token usage.

Note on streaming: this agent has a structured ``output_type``
(``AnswerResult``), so the model never emits a raw text response and pydantic-ai's
``stream_text()`` raises ``UserError``. Following the stability-over-streaming
guidance, the UI runs turns non-streaming here and reveals the final text with a
typing effect at the Streamlit layer -- correctness and stability over partial,
fragile token streaming of a structured result.
"""

from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, cast

from app._runtime import run_async

if TYPE_CHECKING:
    from pydantic_ai import Agent
    from pydantic_ai.messages import ModelMessage

    from finance_agent.config import Settings
    from finance_agent.models import AnswerResult
    from finance_agent.observability import ToolCallRecord


@dataclass
class TurnResult:
    """Everything one completed turn produces, for the chat + trace panels."""

    output: AnswerResult
    history: list[ModelMessage]
    trace: list[ToolCallRecord] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)


def _make_deps(data: Any, settings: Settings, skill_store: Any | None) -> Any:
    """Build a fresh :class:`Deps` with a clean per-turn trace buffer."""
    from finance_agent.deps import Deps
    from finance_agent.observability import TraceBuffer

    return Deps(
        data=data,
        settings=settings,
        trace=TraceBuffer(),
        skill_store=skill_store,
        today=None,
    )


async def _run_turn_async(
    agent: Agent[Any, Any],
    settings: Settings,
    user_message: str,
    history: list[ModelMessage] | None,
    skill_store: Any | None,
    enable_charts: bool,
) -> TurnResult:
    """Open the data layer + (optionally) the agent, then run one turn."""
    from finance_agent.data_access import DataAccess
    from finance_agent.observability import log_usage

    async with DataAccess(settings) as data:
        deps = _make_deps(data, settings, skill_store)
        agent_cm = agent if enable_charts else nullcontext()
        async with agent_cm:
            result = await agent.run(user_message, deps=deps, message_history=history)
        usage = log_usage(result)
        return TurnResult(
            output=result.output,
            history=list(result.all_messages()),
            trace=deps.trace.list(),
            usage=usage,
        )


def run_turn(
    agent: Agent[Any, Any],
    settings: Settings,
    user_message: str,
    history: list[ModelMessage] | None,
    skill_store: Any | None,
    enable_charts: bool,
) -> TurnResult:
    """Run one non-streaming turn and return the structured :class:`TurnResult`."""
    return cast(
        "TurnResult",
        run_async(
            _run_turn_async(agent, settings, user_message, history, skill_store, enable_charts)
        ),
    )
