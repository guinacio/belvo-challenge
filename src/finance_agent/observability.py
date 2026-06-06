"""Observability: structured logging, a per-run tool-call trace, and usage logging.

This module is intentionally dependency-light. Logfire is wired only when
``settings.logfire_enabled`` is true and the package is importable, so the agent
runs cleanly without it. The :class:`TraceBuffer` collects one
:class:`ToolCallRecord` per tool invocation, powering the UI's trace panel and
making tool latency / row counts inspectable after a run.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("finance_agent")

_LOGGING_CONFIGURED = False


def configure_logging(level: str = "INFO") -> None:
    """Configure stdlib logging once with a concise structured format.

    Idempotent: repeated calls only adjust the level, never stacking handlers.
    """
    global _LOGGING_CONFIGURED
    resolved = getattr(logging, level.upper(), logging.INFO)
    if not _LOGGING_CONFIGURED:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s %(levelname)-5s %(name)s | %(message)s",
                datefmt="%H:%M:%S",
            )
        )
        logger.addHandler(handler)
        logger.propagate = False
        _LOGGING_CONFIGURED = True
    logger.setLevel(resolved)


def configure_logfire(enabled: bool) -> bool:
    """Wire Logfire + Pydantic AI instrumentation if enabled and importable.

    Returns ``True`` when Logfire was configured, ``False`` otherwise (the agent
    works either way).
    """
    if not enabled:
        return False
    try:
        import logfire
    except ImportError:
        logger.warning("logfire_enabled=True but logfire is not installed; skipping")
        return False
    logfire.configure(send_to_logfire="if-token-present")
    logfire.instrument_pydantic_ai()
    logger.info("Logfire instrumentation enabled")
    return True


@dataclass(slots=True)
class ToolCallRecord:
    """One recorded tool invocation for the trace panel / debugging.

    ``args_summary`` is a short human-readable rendering of the call arguments;
    ``row_count`` is the number of rows/items returned (``None`` if not list-like);
    ``error`` holds the exception message when the call failed.
    """

    tool: str
    args_summary: str = ""
    latency_ms: float = 0.0
    row_count: int | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        """Whether the call completed without an error."""
        return self.error is None


@dataclass(slots=True)
class TraceBuffer:
    """Ordered, mutable collection of :class:`ToolCallRecord` for one session."""

    records: list[ToolCallRecord] = field(default_factory=list)

    def append(self, record: ToolCallRecord) -> None:
        """Append a record and emit a one-line structured log."""
        self.records.append(record)
        if record.error is not None:
            logger.warning(
                "tool=%s args=%s latency_ms=%.1f error=%s",
                record.tool,
                record.args_summary,
                record.latency_ms,
                record.error,
            )
        else:
            logger.info(
                "tool=%s args=%s latency_ms=%.1f rows=%s",
                record.tool,
                record.args_summary,
                record.latency_ms,
                record.row_count,
            )

    def list(self) -> list[ToolCallRecord]:
        """Return the recorded calls in invocation order."""
        return list(self.records)

    def clear(self) -> None:
        """Drop all recorded calls (e.g. at the start of a new turn)."""
        self.records.clear()


def summarize_args(args: dict[str, Any]) -> str:
    """Render call kwargs as a compact ``k=v`` string, dropping ``None`` values."""
    parts = [f"{k}={v!r}" for k, v in args.items() if v is not None]
    return ", ".join(parts)


def log_usage(result: Any) -> dict[str, int]:
    """Log and return token usage from an agent ``result`` (or ``AgentRun``).

    Reads ``result.usage`` (callable or attribute) defensively so it works across
    Pydantic AI versions, returning ``{input_tokens, output_tokens, requests,
    tool_calls}`` (zeros if unavailable).
    """
    usage = getattr(result, "usage", None)
    # ``usage`` is a property on current Pydantic AI; only call it on older
    # versions where it is still a method (avoids a deprecation warning).
    if usage is not None and not hasattr(usage, "input_tokens") and callable(usage):
        usage = usage()
    summary = {
        "input_tokens": int(getattr(usage, "input_tokens", 0) or 0),
        "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
        "requests": int(getattr(usage, "requests", 0) or 0),
        "tool_calls": int(getattr(usage, "tool_calls", 0) or 0),
    }
    logger.info(
        "usage input_tokens=%(input_tokens)d output_tokens=%(output_tokens)d "
        "requests=%(requests)d tool_calls=%(tool_calls)d",
        summary,
    )
    return summary
