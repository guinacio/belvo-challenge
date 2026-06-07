"""Skill discovery, loading, authoring, and agent-tool registration.

A :class:`SkillStore` scans one or more directories for skill folders, validates
them against the Agent Skills spec, and exposes the progressive-disclosure
operations the agent needs:

* :meth:`SkillStore.list` -- discovery (name + description only);
* :meth:`SkillStore.load` -- activation (full ``SKILL.md``);
* :meth:`SkillStore.read_file` -- execution (a referenced file, one level deep);
* :meth:`SkillStore.save` / :meth:`SkillStore.delete` -- authoring new skills.

:func:`register_skill_tools` wires the read/author operations onto a Pydantic AI
agent as ``load_skill`` / ``read_skill_file`` / ``save_skill`` tools.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import frontmatter
from pydantic_ai import RunContext

if TYPE_CHECKING:
    from pydantic_ai import Agent

#: Spec filename for a skill's entry-point document.
SKILL_FILE = "SKILL.md"

#: ``name`` must be lowercase a-z / 0-9 / single hyphens, no leading/trailing
#: or consecutive hyphens, 1-64 chars total.
_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_NAME_MAX = 64
_DESC_MIN = 1
_DESC_MAX = 1024


class SkillError(ValueError):
    """Raised when a skill is malformed or cannot be located."""


@dataclass(frozen=True, slots=True)
class SkillMeta:
    """Discovery-stage metadata for a single skill."""

    name: str
    description: str
    path: Path


def validate_name(name: str) -> str:
    """Validate a skill ``name`` against the spec, returning it unchanged.

    Rules: 1-64 chars, lowercase ``a-z``/``0-9`` and single hyphens, with no
    leading, trailing, or consecutive hyphens.
    """
    if not name or len(name) > _NAME_MAX:
        raise SkillError(f"skill name must be 1-{_NAME_MAX} characters, got {len(name)}")
    if not _NAME_RE.match(name):
        raise SkillError(
            f"invalid skill name {name!r}: use lowercase letters, digits and single "
            "hyphens (no leading/trailing/consecutive hyphens)"
        )
    return name


def validate_description(description: str) -> str:
    """Validate a skill ``description`` (1-1024 chars), returning it unchanged."""
    length = len(description)
    if length < _DESC_MIN or length > _DESC_MAX:
        raise SkillError(
            f"skill description must be {_DESC_MIN}-{_DESC_MAX} characters, got {length}"
        )
    return description


def _parse_skill(skill_dir: Path) -> SkillMeta:
    """Load and validate the ``SKILL.md`` in ``skill_dir`` into :class:`SkillMeta`."""
    skill_file = skill_dir / SKILL_FILE
    if not skill_file.is_file():
        raise SkillError(f"missing {SKILL_FILE} in {skill_dir}")

    post = frontmatter.load(str(skill_file))
    meta = post.metadata

    raw_name = meta.get("name")
    raw_desc = meta.get("description")
    if not isinstance(raw_name, str):
        raise SkillError(f"{skill_file}: frontmatter 'name' is required and must be a string")
    if not isinstance(raw_desc, str):
        raise SkillError(
            f"{skill_file}: frontmatter 'description' is required and must be a string"
        )

    name = validate_name(raw_name)
    description = validate_description(raw_desc)
    if name != skill_dir.name:
        raise SkillError(
            f"{skill_file}: frontmatter name {name!r} must equal folder name {skill_dir.name!r}"
        )
    return SkillMeta(name=name, description=description, path=skill_dir)


class SkillStore:
    """Discovers and manages skills across one or more directories.

    When a name appears in more than one directory, the **later** directory wins, so
    a user-authored skill in :attr:`write_dir` (the last directory) shadows a bundled
    one of the same name. New skills authored via :meth:`save` are written to that
    last (user/writable) directory.
    """

    def __init__(self, dirs: list[Path]) -> None:
        if not dirs:
            raise SkillError("SkillStore requires at least one directory")
        self._dirs = [Path(d) for d in dirs]

    @property
    def write_dir(self) -> Path:
        """Directory new skills are written to (the last configured directory)."""
        return self._dirs[-1]

    def list(self) -> list[SkillMeta]:
        """Return discovery metadata for every valid skill, sorted by name.

        Malformed skill folders are skipped rather than failing discovery. When a
        name appears in more than one directory, the **later** directory wins
        (user-authored skills in :attr:`write_dir` shadow bundled ones).
        """
        seen: dict[str, SkillMeta] = {}
        for base in self._dirs:
            if not base.is_dir():
                continue
            for child in sorted(base.iterdir()):
                if not child.is_dir() or (child / SKILL_FILE).exists() is False:
                    continue
                try:
                    meta = _parse_skill(child)
                except SkillError:
                    continue
                seen[meta.name] = meta
        return sorted(seen.values(), key=lambda m: m.name)

    def _resolve_dir(self, name: str) -> Path:
        """Return the directory of skill ``name`` (later directories win)."""
        validate_name(name)
        for base in reversed(self._dirs):
            candidate = base / name
            if (candidate / SKILL_FILE).is_file():
                return candidate
        raise SkillError(f"skill {name!r} not found")

    def load(self, name: str) -> str:
        """Return the full raw ``SKILL.md`` (activation stage) for ``name``."""
        skill_dir = self._resolve_dir(name)
        # Validate before handing the body to the model.
        _parse_skill(skill_dir)
        return (skill_dir / SKILL_FILE).read_text(encoding="utf-8")

    def read_file(self, name: str, rel_path: str) -> str:
        """Return a file bundled with skill ``name`` (execution stage).

        ``rel_path`` is resolved relative to the skill folder and must stay
        inside it (no absolute paths, no ``..`` escapes).
        """
        skill_dir = self._resolve_dir(name).resolve()
        target = (skill_dir / rel_path).resolve()
        if target == skill_dir or skill_dir not in target.parents:
            raise SkillError(f"path {rel_path!r} escapes skill {name!r}")
        if not target.is_file():
            raise SkillError(f"file {rel_path!r} not found in skill {name!r}")
        return target.read_text(encoding="utf-8")

    def save(
        self,
        name: str,
        description: str,
        body: str,
        references: dict[str, str] | None = None,
        scripts: dict[str, str] | None = None,
    ) -> Path:
        """Author a new skill under :attr:`write_dir` and return its folder.

        Writes ``SKILL.md`` (frontmatter + ``body``) plus any ``references`` /
        ``scripts`` (mapping bare filename -> text content). Raises if the skill
        already exists.
        """
        name = validate_name(name)
        validate_description(description)
        skill_dir = self.write_dir / name
        if (skill_dir / SKILL_FILE).exists():
            raise SkillError(f"skill {name!r} already exists at {skill_dir}")

        skill_dir.mkdir(parents=True, exist_ok=True)
        post = frontmatter.Post(body, name=name, description=description)
        (skill_dir / SKILL_FILE).write_text(frontmatter.dumps(post), encoding="utf-8")

        for subdir, files in (("references", references), ("scripts", scripts)):
            for filename, content in (files or {}).items():
                safe = Path(filename).name
                if not safe or safe != filename:
                    raise SkillError(f"invalid bundled filename {filename!r}")
                target_dir = skill_dir / subdir
                target_dir.mkdir(exist_ok=True)
                (target_dir / safe).write_text(content, encoding="utf-8")

        return skill_dir

    def delete(self, name: str) -> None:
        """Delete a user-authored skill (only from :attr:`write_dir`)."""
        name = validate_name(name)
        skill_dir = self.write_dir / name
        if not (skill_dir / SKILL_FILE).is_file():
            raise SkillError(f"skill {name!r} not found under {self.write_dir}")
        import shutil

        shutil.rmtree(skill_dir)


def register_skill_tools(agent: Agent, store: SkillStore) -> None:
    """Register skill read/author tools on ``agent``.

    Adds three tools backed by ``store``:

    * ``load_skill(name)`` -- read a skill's full ``SKILL.md`` (activation);
    * ``read_skill_file(name, rel_path)`` -- read a referenced file (execution);
    * ``save_skill(name, description, body)`` -- *propose* a new skill (staged, NOT
      written -- the user confirms in the UI).

    The read tools close over ``store``; ``save_skill`` validates the proposal and
    stages it on ``ctx.deps.pending_skill`` for the UI to confirm and persist.
    """

    @agent.tool
    def load_skill(ctx: RunContext[object], name: str) -> str:
        """Load a skill's full instructions by name (its complete SKILL.md).

        Call this after the skill catalog shows a skill relevant to the user's
        question, before acting on it.
        """
        return store.load(name)

    @agent.tool
    def read_skill_file(ctx: RunContext[object], name: str, rel_path: str) -> str:
        """Read a file bundled inside a skill (e.g. ``references/transactions.md``).

        Use this for the deeper material a SKILL.md points to. ``rel_path`` is
        relative to the skill folder and must stay inside it.
        """
        return store.read_file(name, rel_path)

    @agent.tool
    def save_skill(
        ctx: RunContext[Any],
        name: str,
        description: str,
        body: str,
    ) -> str:
        """Propose a new reusable skill -- STAGED for the user to confirm, not saved.

        Use this to crystallize a completed, reusable analysis. ``name`` must be
        lowercase-hyphenated (1-64 chars); ``description`` (1-1024 chars) should say
        when to use the skill; ``body`` is the Markdown procedure (numbered steps
        referencing the agent's tools).

        This does NOT write to disk: it validates the proposal and stages it. The
        user reviews it in the UI and only then is it persisted. After calling this,
        tell the user you've drafted the skill and that they can review and save it.
        """
        validate_name(name)
        validate_description(description)
        ctx.deps.pending_skill = {"name": name, "description": description, "body": body}
        return (
            f"Drafted skill {name!r} and staged it for review -- it is NOT saved yet. "
            "The user must confirm in the UI; let them know it's ready to review and save."
        )
