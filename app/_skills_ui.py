"""Skills-manager tab: list, view, upload (SKILL.md or .zip), and delete.

All persistence goes through the shared :class:`SkillStore` so skills the agent
authors via ``save_skill`` and skills uploaded here live in the same directories
and show up interchangeably.
"""

from __future__ import annotations

import io
import zipfile
from typing import TYPE_CHECKING

import frontmatter
import streamlit as st

if TYPE_CHECKING:
    from finance_agent.config import Settings
    from finance_agent.skills.store import SkillMeta, SkillStore


def _is_user_skill(meta: SkillMeta, settings: Settings) -> bool:
    """True when ``meta`` lives under the writable user skills directory."""
    try:
        user_dir = settings.user_skills_dir.resolve()
        return user_dir in meta.path.resolve().parents or meta.path.resolve() == user_dir
    except OSError:
        return False


def _parse_skill_md(text: str) -> tuple[str, str, str]:
    """Parse a SKILL.md string into ``(name, description, body)``.

    Raises ``ValueError`` when the required frontmatter keys are missing.
    """
    post = frontmatter.loads(text)
    name = post.metadata.get("name")
    description = post.metadata.get("description")
    if not isinstance(name, str) or not isinstance(description, str):
        raise ValueError("SKILL.md frontmatter must define string 'name' and 'description'")
    return name, description, post.content


def _save_from_zip(store: SkillStore, data: bytes) -> str:
    """Extract a skill folder from a zip and persist it via the store.

    The zip must contain exactly one ``SKILL.md``; reference/script files in
    ``references/`` and ``scripts/`` subfolders are preserved.
    """
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        skill_md_paths = [n for n in names if n.rsplit("/", 1)[-1] == "SKILL.md"]
        if not skill_md_paths:
            raise ValueError("zip does not contain a SKILL.md")
        if len(skill_md_paths) > 1:
            raise ValueError("zip contains multiple SKILL.md files; expected one skill folder")

        skill_md_path = skill_md_paths[0]
        root_prefix = skill_md_path[: -len("SKILL.md")]
        name, description, body = _parse_skill_md(archive.read(skill_md_path).decode("utf-8"))

        references: dict[str, str] = {}
        scripts: dict[str, str] = {}
        for member in names:
            if member.endswith("/") or member == skill_md_path:
                continue
            if not member.startswith(root_prefix):
                continue
            rel = member[len(root_prefix) :]
            parts = rel.split("/")
            if len(parts) == 2 and parts[0] in ("references", "scripts"):
                bucket = references if parts[0] == "references" else scripts
                bucket[parts[1]] = archive.read(member).decode("utf-8")

        path = store.save(name, description, body, references=references, scripts=scripts)
    return f"Saved skill {name!r} to {path}"


def render_skills_tab(store: SkillStore, settings: Settings) -> None:
    """Render the full skills-manager UI against ``store``."""
    from finance_agent.skills.store import SkillError

    st.subheader("Skills")
    st.caption(
        "Skills are progressive-disclosure playbooks the agent can load. "
        "Bundled skills ship with the app; user skills (including those the agent "
        "authors via `save_skill`) live in the writable directory and can be deleted."
    )

    skills = store.list()
    if not skills:
        st.info("No skills found.")
    else:
        for meta in skills:
            is_user = _is_user_skill(meta, settings)
            badge = ":green-badge[user]" if is_user else ":blue-badge[bundled]"
            with st.expander(f"{meta.name} — {meta.description}"):
                st.markdown(badge)
                try:
                    st.markdown("**SKILL.md**")
                    st.code(store.load(meta.name), language="markdown")
                    _render_reference_files(store, meta)
                except SkillError as exc:
                    st.error(str(exc))

                if is_user:
                    if st.button(
                        "Delete skill",
                        key=f"delete-{meta.name}",
                        type="secondary",
                        icon=":material/delete:",
                    ):
                        try:
                            store.delete(meta.name)
                            st.success(f"Deleted {meta.name!r}")
                            st.rerun()
                        except SkillError as exc:
                            st.error(str(exc))
                else:
                    st.caption("Bundled skills cannot be deleted.")

    st.divider()
    _render_upload(store)


def _render_reference_files(store: SkillStore, meta: SkillMeta) -> None:
    """List and let the user inspect a skill's reference/script files."""
    from finance_agent.skills.store import SkillError

    extra_files: list[str] = []
    for subdir in ("references", "scripts"):
        directory = meta.path / subdir
        if directory.is_dir():
            extra_files.extend(
                f"{subdir}/{child.name}" for child in sorted(directory.iterdir()) if child.is_file()
            )

    if not extra_files:
        return

    selected = st.selectbox(
        "Reference files",
        ["(select)", *extra_files],
        key=f"refsel-{meta.name}",
    )
    if selected and selected != "(select)":
        try:
            st.code(store.read_file(meta.name, selected), language="markdown")
        except SkillError as exc:
            st.error(str(exc))


def _render_upload(store: SkillStore) -> None:
    """Render the upload form for a single SKILL.md or a zipped skill folder."""
    from finance_agent.skills.store import SkillError

    st.subheader("Add a skill")
    uploaded = st.file_uploader(
        "Upload a SKILL.md or a .zip of a skill folder",
        type=["md", "zip"],
        key="skill-upload",
    )
    if uploaded is None:
        return

    if not st.button("Save uploaded skill", type="primary", icon=":material/upload:"):
        return

    try:
        if uploaded.name.lower().endswith(".zip"):
            message = _save_from_zip(store, uploaded.getvalue())
        else:
            name, description, body = _parse_skill_md(uploaded.getvalue().decode("utf-8"))
            path = store.save(name, description, body)
            message = f"Saved skill {name!r} to {path}"
        st.success(message)
        st.rerun()
    except (SkillError, ValueError, zipfile.BadZipFile) as exc:
        st.error(f"Could not save skill: {exc}")
