"""Drive a single agent turn end-to-end for the chat UI.

A turn must run inside an event loop, open the Belvo data layer, build a fresh
:class:`Deps` (with a per-turn :class:`TraceBuffer`), and -- when charts are on --
open the agent so the chart MCP toolset connects.

:func:`run_turn` runs one turn to completion on the shared background loop and
returns a :class:`TurnResult` bundling the final :class:`AnswerResult`, the
updated pydantic-ai message history, the per-turn trace records, and token usage.

:func:`stream_turn` drives the same turn with ``agent.iter`` and yields the
*process* live -- reasoning text, tool calls/results, and skill calls/results --
so the chat can surface what the agent is doing as it happens, then renders the
structured answer once the ``done`` event arrives.

Note on streaming the answer: this agent has a structured ``output_type``
(``AnswerResult``), so the model never emits a raw final text response and the
answer arrives as a structured tool call. We therefore stream the agent's
*activity* (the events above) rather than the final ``answer_text`` token by
token -- correctness and stability over fragile token streaming of a structured
result.

Async/sync bridge: the agent runs on the persistent background loop owned by
:mod:`app._runtime`. The producer coroutine (:func:`_stream_turn_async`) pushes
plain ``dict`` events onto a thread-safe :class:`queue.Queue` as they arrive;
:func:`stream_turn` (a synchronous generator consumed by Streamlit) schedules
that coroutine on the loop, drains the queue, and finally calls
``future.result()`` so any producer exception is surfaced rather than swallowed.
"""

from __future__ import annotations

import queue
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, cast

from app._runtime import get_loop, run_async

if TYPE_CHECKING:
    from collections.abc import Iterator

    from pydantic_ai import Agent
    from pydantic_ai.messages import ModelMessage

    from finance_agent.config import Settings
    from finance_agent.models import AnswerResult
    from finance_agent.observability import ToolCallRecord

# Tool names that the agent uses to load/read/save Agent-Skills. The chat shows
# these distinctly from ordinary retrieval/aggregation tools (a "skill" badge).
SKILL_TOOL_NAMES = frozenset({"load_skill", "read_skill_file", "save_skill"})

# Sentinel pushed onto the event queue by the producer when the stream is fully
# drained (after a ``done`` or ``error`` event), so the sync consumer can stop.
_SENTINEL = None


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


# --------------------------------------------------------------------------- #
# Streaming turn: live reasoning / tool / skill events
# --------------------------------------------------------------------------- #


def _summarize_args(args: Any) -> str:
    """Render tool-call arguments as a compact, single-line summary.

    Tool-call args arrive from pydantic-ai either as a ``dict`` (already parsed)
    or, mid-stream, as a raw JSON ``str``. Dicts reuse
    :func:`finance_agent.observability.summarize_args`; strings are passed
    through (trimmed). Anything else is best-effort ``str``-cast.
    """
    from finance_agent.observability import summarize_args

    if isinstance(args, dict):
        text = summarize_args(args)
    elif isinstance(args, str):
        text = args.strip()
    elif args is None:
        text = ""
    else:
        text = str(args)
    # Cap the rendered length: tool args like build_table carry whole row sets and
    # would otherwise flood the status panel.
    limit = 80
    return text if len(text) <= limit else text[: limit - 1] + "…"


async def _stream_turn_async(
    agent: Agent[Any, Any],
    settings: Settings,
    user_message: str,
    history: list[ModelMessage] | None,
    skill_store: Any | None,
    enable_charts: bool,
    events: queue.Queue[dict[str, Any] | None],
) -> None:
    """Drive ``agent.iter`` on the background loop, pushing events onto ``events``.

    Event ``dict`` shapes (keyed by ``"kind"``):

    * ``{"kind": "reasoning", "text": str}`` -- a chunk of assistant text or
      thinking emitted between tool calls (accumulate on the consumer side).
    * ``{"kind": "tool_call", "name": str, "args": str, "id": str}`` -- a
      non-skill tool the model requested.
    * ``{"kind": "tool_result", "id": str}`` -- that tool returned.
    * ``{"kind": "skill_call", "name": str, "args": str, "id": str}`` -- one of
      the skill tools (``load_skill`` / ``read_skill_file`` / ``save_skill``).
    * ``{"kind": "skill_result", "id": str}`` -- that skill tool returned.
    * ``{"kind": "answer", "text": str}`` -- the *cumulative* final answer text as
      the structured ``AnswerResult`` streams; the consumer REPLACES on each update.
    * ``{"kind": "done", "result": TurnResult}`` -- the turn finished cleanly.
    * ``{"kind": "error", "message": str}`` -- the turn raised.

    A ``None`` sentinel is always pushed last (in ``finally``) so the consumer's
    drain loop terminates even on failure. Exceptions are reported as an
    ``error`` event *and* re-raised so ``future.result()`` surfaces them too.
    """
    from pydantic_ai import (
        Agent as _Agent,
    )
    from pydantic_ai import (
        FinalResultEvent,
        FunctionToolCallEvent,
        FunctionToolResultEvent,
        PartDeltaEvent,
        PartStartEvent,
        TextPartDelta,
        ThinkingPartDelta,
    )
    from pydantic_ai.messages import TextPart, ThinkingPart

    from finance_agent.data_access import DataAccess
    from finance_agent.observability import log_usage

    # Track which in-flight tool-call ids belong to skill tools, so the matching
    # result event can be labelled as a skill (the result event carries only an
    # id, not the tool name).
    skill_call_ids: set[str] = set()

    def _emit(event: dict[str, Any]) -> None:
        events.put(event)

    try:
        async with DataAccess(settings) as data:
            deps = _make_deps(data, settings, skill_store)
            agent_cm = agent if enable_charts else nullcontext()
            async with (
                agent_cm,
                agent.iter(user_message, deps=deps, message_history=history) as run,
            ):
                async for node in run:
                    if _Agent.is_model_request_node(node):
                        async with node.stream(run.ctx) as request_stream:
                            final_result = False
                            async for event in request_stream:
                                if isinstance(event, FinalResultEvent):
                                    final_result = True
                                    break
                                if isinstance(event, PartStartEvent):
                                    part = event.part
                                    if isinstance(part, (TextPart, ThinkingPart)):
                                        text = getattr(part, "content", "")
                                        if text:
                                            _emit({"kind": "reasoning", "text": text})
                                elif isinstance(event, PartDeltaEvent):
                                    delta = event.delta
                                    if isinstance(delta, (TextPartDelta, ThinkingPartDelta)):
                                        text = delta.content_delta or ""
                                        if text:
                                            _emit({"kind": "reasoning", "text": text})
                            if final_result:
                                # The final answer is structured output (AnswerResult),
                                # so there is no free-text stream -- stream the partial
                                # object and emit its answer_text as it fills in.
                                async for partial in request_stream.stream_output():
                                    text = getattr(partial, "answer_text", "") or ""
                                    if text:
                                        _emit({"kind": "answer", "text": text})
                    elif _Agent.is_call_tools_node(node):
                        async with node.stream(run.ctx) as handle_stream:
                            async for tool_event in handle_stream:
                                if isinstance(tool_event, FunctionToolCallEvent):
                                    part = tool_event.part
                                    name = part.tool_name
                                    call_id = part.tool_call_id
                                    is_skill = name in SKILL_TOOL_NAMES
                                    if is_skill:
                                        skill_call_ids.add(call_id)
                                    _emit(
                                        {
                                            "kind": "skill_call" if is_skill else "tool_call",
                                            "name": name,
                                            "args": _summarize_args(part.args),
                                            "id": call_id,
                                        }
                                    )
                                elif isinstance(tool_event, FunctionToolResultEvent):
                                    call_id = tool_event.tool_call_id
                                    is_skill = call_id in skill_call_ids
                                    skill_call_ids.discard(call_id)
                                    _emit(
                                        {
                                            "kind": "skill_result" if is_skill else "tool_result",
                                            "id": call_id,
                                        }
                                    )

                result = run.result
                if result is None:  # pragma: no cover - defensive
                    raise RuntimeError("Agent run produced no result")
                turn = TurnResult(
                    output=result.output,
                    history=list(result.all_messages()),
                    trace=deps.trace.list(),
                    usage=log_usage(result),
                )
                _emit({"kind": "done", "result": turn})
    except Exception as exc:  # noqa: BLE001 - surface to consumer, then re-raise
        _emit({"kind": "error", "message": str(exc)})
        raise
    finally:
        events.put(_SENTINEL)


def stream_turn(
    agent: Agent[Any, Any],
    settings: Settings,
    user_message: str,
    history: list[ModelMessage] | None,
    skill_store: Any | None,
    enable_charts: bool,
) -> Iterator[dict[str, Any]]:
    """Yield live turn events for the chat, bridging the background async loop.

    Schedules :func:`_stream_turn_async` on the persistent background loop and
    drains its thread-safe queue, yielding each event ``dict`` (see that
    function for shapes) until the sentinel. After the queue is drained, the
    producer's ``Future`` is awaited via ``result()`` so any exception raised on
    the loop thread propagates here (the consumer will already have seen the
    matching ``error`` event).
    """
    events: queue.Queue[dict[str, Any] | None] = queue.Queue()
    future = get_loop().submit(
        _stream_turn_async(
            agent, settings, user_message, history, skill_store, enable_charts, events
        )
    )

    try:
        while True:
            event = events.get()
            if event is _SENTINEL:
                break
            yield event
    finally:
        # Surface any producer exception (and join the coroutine). If the
        # consumer broke early, this also waits for the loop work to settle.
        future.result()
