"""Persist and load chat thumbs feedback as a JSONL append log.

One JSON object per line, written append-only so concurrent turns never clobber
earlier rows. Writing is deliberately defensive: a feedback row must never break
a chat turn, so any :class:`OSError` is logged and swallowed. Reading is equally
lenient: blank or malformed lines are skipped rather than raising.

This module is pure stdlib (``json`` / ``datetime`` / ``logging``) and imports no
Streamlit, so it is trivially unit-testable.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

_LOGGER = logging.getLogger("finance_agent")


def record_feedback(
    path: Path,
    *,
    rating: str,
    question: str,
    answer: str,
    model: str,
) -> None:
    """Append one feedback row to the JSONL log at ``path``.

    The row is ``{"timestamp", "rating", "question", "answer", "model"}`` with a
    UTC ISO-8601 timestamp. Creates the parent directory if missing. On any
    :class:`OSError` the failure is logged as a warning and swallowed so the
    calling UI never crashes.
    """
    row: dict[str, Any] = {
        "timestamp": datetime.now(UTC).isoformat(),
        "rating": rating,
        "question": question,
        "answer": answer,
        "model": model,
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError as exc:
        _LOGGER.warning("Could not record feedback to %s: %s", path, exc)


def load_feedback(path: Path) -> list[dict[str, Any]]:
    """Read the JSONL feedback log at ``path`` (oldest-first).

    Returns ``[]`` if the file does not exist. Blank lines and lines that fail to
    JSON-parse are skipped, so a partially written log still loads cleanly.
    """
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        _LOGGER.warning("Could not read feedback from %s: %s", path, exc)
        return []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            rows.append(parsed)
    return rows
