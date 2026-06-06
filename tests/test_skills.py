"""Tests for the skills subsystem: bundled-skill validity, rules, and roundtrip."""

from __future__ import annotations

from pathlib import Path

import pytest

from finance_agent.config import Settings
from finance_agent.skills.store import (
    SkillError,
    SkillStore,
    validate_description,
    validate_name,
)

BUNDLED_DIR = Settings.model_fields["skills_dir"].default
EXPECTED_BUNDLED = {"open-finance-schema", "recurring-expenses", "skill-builder"}


def test_bundled_skills_discovered_and_valid() -> None:
    store = SkillStore([BUNDLED_DIR])
    metas = store.list()
    names = {m.name for m in metas}
    assert names >= EXPECTED_BUNDLED
    for meta in metas:
        # Every discovered skill must validate via load() and have a sane description.
        body = store.load(meta.name)
        assert body.strip()
        assert 1 <= len(meta.description) <= 1024
        validate_name(meta.name)


def test_bundled_skills_have_referenced_files() -> None:
    store = SkillStore([BUNDLED_DIR])
    assert "owners" in store.read_file("open-finance-schema", "references/owners.md").lower()
    assert "T-1" in store.read_file("open-finance-schema", "references/transactions.md")
    assert "O-1" in store.read_file("open-finance-schema", "references/owners.md")
    assert store.read_file("recurring-expenses", "references/notes.md").strip()


@pytest.mark.parametrize(
    "name",
    [
        "",
        "A",  # uppercase
        "has space",
        "-leading",
        "trailing-",
        "double--hyphen",
        "under_score",
        "x" * 65,  # too long
        "café",  # non-ascii
    ],
)
def test_invalid_names_rejected(name: str) -> None:
    with pytest.raises(SkillError):
        validate_name(name)


@pytest.mark.parametrize("name", ["a", "x" * 64, "monthly-cashflow-report", "skill1", "a-b-c"])
def test_valid_names_accepted(name: str) -> None:
    assert validate_name(name) == name


@pytest.mark.parametrize("description", ["", "x" * 1025])
def test_invalid_descriptions_rejected(description: str) -> None:
    with pytest.raises(SkillError):
        validate_description(description)


def test_save_load_read_file_roundtrip(tmp_path: Path) -> None:
    store = SkillStore([tmp_path])
    path = store.save(
        "demo-skill",
        "Use when testing the save roundtrip.",
        "# Demo\n\n## Procedure\n1. Do the thing.\n",
        references={"notes.md": "Reference body."},
        scripts={"run.py": "print('hi')\n"},
    )
    assert path == tmp_path / "demo-skill"

    # Discovery sees it.
    metas = store.list()
    assert [m.name for m in metas] == ["demo-skill"]
    assert metas[0].description == "Use when testing the save roundtrip."

    # Activation returns frontmatter + body.
    body = store.load("demo-skill")
    assert "name: demo-skill" in body
    assert "Do the thing." in body

    # Execution reads bundled files.
    assert store.read_file("demo-skill", "references/notes.md") == "Reference body."
    assert store.read_file("demo-skill", "scripts/run.py") == "print('hi')\n"

    # Deletion removes it.
    store.delete("demo-skill")
    assert store.list() == []


def test_save_rejects_duplicate(tmp_path: Path) -> None:
    store = SkillStore([tmp_path])
    store.save("dup", "first.", "# body")
    with pytest.raises(SkillError):
        store.save("dup", "second.", "# body")


def test_read_file_rejects_path_escape(tmp_path: Path) -> None:
    store = SkillStore([tmp_path])
    store.save("safe", "desc.", "# body")
    (tmp_path / "secret.txt").write_text("nope", encoding="utf-8")
    for bad in ("../secret.txt", "../../etc/passwd", "/etc/passwd", "."):
        with pytest.raises(SkillError):
            store.read_file("safe", bad)


def test_user_dir_overrides_bundled(tmp_path: Path) -> None:
    # User dir is last (writable) and shadows the bundled skill of the same name.
    store = SkillStore([BUNDLED_DIR, tmp_path])
    store.save(
        "recurring-expenses",
        "User override description.",
        "# Override\n",
    )
    metas = {m.name: m for m in store.list()}
    assert metas["recurring-expenses"].description == "User override description."
    assert "Override" in store.load("recurring-expenses")


def test_missing_skill_raises(tmp_path: Path) -> None:
    store = SkillStore([tmp_path])
    with pytest.raises(SkillError):
        store.load("does-not-exist")
