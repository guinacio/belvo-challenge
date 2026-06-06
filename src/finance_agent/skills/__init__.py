"""Agent Skills subsystem (https://agentskills.io).

Implements the Agent Skills open standard for this agent: a *skill* is a folder
containing a ``SKILL.md`` (YAML frontmatter + Markdown body) plus optional
``scripts/``, ``references/`` and ``assets/`` directories.

Progressive disclosure has three stages:

1. **discovery** -- the agent sees only each skill's ``name`` + ``description``;
2. **activation** -- the agent calls ``load_skill`` to read the full ``SKILL.md``;
3. **execution** -- the agent calls ``read_skill_file`` to pull referenced files.
"""

from finance_agent.skills.store import (
    SkillMeta,
    SkillStore,
    register_skill_tools,
)

__all__ = ["SkillMeta", "SkillStore", "register_skill_tools"]
