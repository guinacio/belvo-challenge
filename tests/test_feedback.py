"""Tests for the JSONL feedback log: record/load roundtrip and resilience."""

from __future__ import annotations

from pathlib import Path

from app._feedback import load_feedback, record_feedback


def test_record_and_load_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "feedback.jsonl"
    record_feedback(path, rating="up", question="q1", answer="a1", model="m1")
    record_feedback(path, rating="down", question="q2", answer="a2", model="m2")

    rows = load_feedback(path)
    assert len(rows) == 2

    first, second = rows
    # Oldest-first ordering preserved.
    assert first["rating"] == "up"
    assert second["rating"] == "down"

    # Full shape on each row.
    expected_keys = {"timestamp", "rating", "question", "answer", "model"}
    assert set(first) == expected_keys
    assert set(second) == expected_keys

    assert first["question"] == "q1"
    assert first["answer"] == "a1"
    assert first["model"] == "m1"
    # ISO-8601 UTC timestamp.
    assert first["timestamp"].endswith("+00:00")


def test_load_missing_path_returns_empty(tmp_path: Path) -> None:
    assert load_feedback(tmp_path / "does-not-exist.jsonl") == []


def test_malformed_line_is_skipped(tmp_path: Path) -> None:
    path = tmp_path / "feedback.jsonl"
    record_feedback(path, rating="up", question="q", answer="a", model="m")
    # Append a blank line and a non-JSON line; both must be skipped.
    with path.open("a", encoding="utf-8") as handle:
        handle.write("\n")
        handle.write("not json at all\n")

    rows = load_feedback(path)
    assert len(rows) == 1
    assert rows[0]["rating"] == "up"


def test_record_creates_parent_dir(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "dir" / "feedback.jsonl"
    record_feedback(path, rating="down", question="q", answer="a", model="m")
    assert path.exists()
    assert load_feedback(path)[0]["rating"] == "down"
