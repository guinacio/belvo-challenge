"""Streamlit frontend for the Belvo finance agent.

A single page with a slim sidebar and a tabbed main area:

* **Sidebar** -- a "New conversation" button, MCP reachability badges (Belvo +
  Chart), and a "Settings" button that opens a focused settings dialog. All
  configuration lives in the dialog, not the always-visible sidebar.
* **Settings dialog** (``@st.dialog``) -- model, temperature, charts/skills
  toggles, and the full skills manager. Edits are staged on dialog-scoped widget
  keys and copied to canonical ``st.session_state`` config keys on **Apply**.
* **Chat tab** -- converse with the agent; the agent's tool/skill activity shows
  live in a status panel, then the answer and any cards, dashboard, chart,
  caveats, and supporting transaction ids render once the typed AnswerResult is
  complete. Conversation is threaded across turns via the pydantic-ai history.
* **Trace tab** -- per-turn tool-call records (tool, args, latency, rows,
  ok/error) and token usage.

The pinned ``st.chat_input`` lives at the top level (outside the tabs) so it
stays anchored to the page bottom; submissions (and empty-state suggestion pills)
stage a prompt on ``st.session_state._pending`` and rerun, and the Chat tab
consumes it. Configuration flows entirely through ``st.session_state``: the main
flow reads the canonical config keys to compute the effective charts toggle and
build (cache) the agent.

The agent, skill store, and chart MCP server are cached as resources (the chart
server keyed only to its address; the agent keyed on model/temperature/
charts/skills) so reruns are cheap.

Run::

    uv run streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import sys
import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

# Put the repo root on sys.path BEFORE importing chart_mcp (it is not installed).
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import streamlit as st  # noqa: E402
from app._agent_turn import TurnResult, stream_turn  # noqa: E402
from app._feedback import load_feedback, record_feedback  # noqa: E402
from app._render import md_escape, render_answer, render_trace  # noqa: E402
from app._runtime import (  # noqa: E402
    build_settings,
    ensure_api_key,
    ensure_chart_server,
    get_skill_store,
    url_reachable,
)
from app._skills_ui import render_skills_tab  # noqa: E402
from app._theme import inject_theme  # noqa: E402

from finance_agent.config import get_settings  # noqa: E402

if TYPE_CHECKING:
    from pydantic_ai import Agent

    from finance_agent.config import Settings

MODEL_OPTIONS = [
    "anthropic:claude-sonnet-4-6",
    "anthropic:claude-opus-4-8",
    "anthropic:claude-haiku-4-5",
]

# Empty-state suggestion pills: representative questions drawn from eval/cases.yaml,
# each mapped to a Material icon shown inline on the pill.
SUGGESTIONS: dict[str, str] = {
    ":material/account_balance: What's my total balance?": (
        "What is my current total balance across all my accounts right now?"
    ),
    ":material/restaurant: Food spend, last 30 days": (
        "How much did I spend on food in the last 30 days?"
    ),
    ":material/payments: Did my salary arrive this month?": (
        "Did my salary come in this month, and if so how much was it?"
    ),
    ":material/repeat: Biggest recurring expense?": (
        "What is my biggest recurring expense by average amount?"
    ),
    ":material/receipt_long: Largest transaction over R$ 500 (90 days)": (
        "What is the single largest transaction over R$500 in the last 90 days?"
    ),
}

st.set_page_config(page_title="Belvo Finance Agent", page_icon=":material/savings:", layout="wide")


# --------------------------------------------------------------------------- #
# Cached resources
# --------------------------------------------------------------------------- #


@st.cache_resource(show_spinner="Checking chart MCP server...")
def _cached_chart_server(host: str, port: int) -> dict[str, Any]:
    """Probe the (Docker-managed) chart MCP server once; cache the verdict.

    Keyed on host/port so it is probed at most once per address for the session.
    """
    settings = get_settings()
    handle = ensure_chart_server(settings)
    return {"available": handle.available, "detail": handle.detail}


@st.cache_resource
def _cached_skill_store(skills_dir: str, user_skills_dir: str) -> Any:
    """Cache the shared :class:`SkillStore` (keyed on its directories)."""
    return get_skill_store(get_settings())


@st.cache_resource(show_spinner="Building agent...")
def _cached_agent(
    model: str,
    temperature: float,
    enable_charts: bool,
    enable_skills: bool,
) -> Agent[Any, Any]:
    """Build (and cache) the agent for the current configuration.

    Rebuilt automatically whenever model, temperature, or the charts/skills
    toggles change, because those values form the cache key.
    """
    from finance_agent.agent import build_agent

    settings = build_settings(model, temperature)
    store = (
        _cached_skill_store(str(settings.skills_dir), str(settings.user_skills_dir))
        if enable_skills
        else None
    )
    return build_agent(settings, enable_charts=enable_charts, skill_store=store)


# --------------------------------------------------------------------------- #
# Session state
# --------------------------------------------------------------------------- #


def _init_state(settings: Settings) -> None:
    """Initialise per-session config, chat history, and trace containers."""
    st.session_state.setdefault("cfg_model", MODEL_OPTIONS[0])
    st.session_state.setdefault("cfg_temperature", float(settings.temperature))
    st.session_state.setdefault("cfg_enable_charts", True)
    st.session_state.setdefault("cfg_enable_skills", True)

    st.session_state.setdefault("messages", [])  # display dicts for st.chat_message
    st.session_state.setdefault("history", None)  # pydantic-ai ModelMessage list
    st.session_state.setdefault("turns", [])  # list of TurnResult for the trace tab
    st.session_state.setdefault("_pending", None)  # queued prompt for the Chat tab


def _new_conversation() -> None:
    """Clear chat history, agent message history, and per-turn traces."""
    st.session_state.messages = []
    st.session_state.history = None
    st.session_state.turns = []
    st.session_state._pending = None


def _queue_prompt(prompt: str) -> None:
    """Stage ``prompt`` for the Chat tab to consume on the next rerun."""
    st.session_state._pending = prompt


# --------------------------------------------------------------------------- #
# Settings dialog
# --------------------------------------------------------------------------- #


@st.dialog("Settings", width="large")
def _settings_dialog(settings: Settings) -> None:
    """Edit model/temperature/toggles and manage skills, applied on confirm.

    Widgets are bound to dialog-scoped keys (``dlg_*``) seeded from the canonical
    config so editing here does not mutate the live config until **Apply**. On
    Apply the staged values are copied to the canonical keys and the app reruns,
    rebuilding the cached agent on the new key.
    """
    st.caption("Configure the agent. Changes apply when you press Apply.")

    model = st.selectbox(
        "Model",
        MODEL_OPTIONS,
        index=MODEL_OPTIONS.index(st.session_state.cfg_model),
        key="dlg_model",
    )
    temperature = st.slider(
        "Temperature",
        0.0,
        1.0,
        float(st.session_state.cfg_temperature),
        0.1,
        key="dlg_temperature",
    )
    col_charts, col_skills = st.columns(2)
    enable_charts = col_charts.toggle(
        "Enable charts",
        value=bool(st.session_state.cfg_enable_charts),
        key="dlg_enable_charts",
    )
    enable_skills = col_skills.toggle(
        "Enable skills",
        value=bool(st.session_state.cfg_enable_skills),
        key="dlg_enable_skills",
    )

    if st.button("Apply", type="primary", icon=":material/check:", width="stretch"):
        st.session_state.cfg_model = model
        st.session_state.cfg_temperature = temperature
        st.session_state.cfg_enable_charts = enable_charts
        st.session_state.cfg_enable_skills = enable_skills
        st.rerun()

    with st.expander("Skills", icon=":material/library_books:"):
        store = get_skill_store(settings)
        render_skills_tab(store, settings)


# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #


def _render_sidebar(settings: Settings, *, charts_requested: bool) -> None:
    """Render the slim sidebar: title, new-conversation, MCP badges, Settings."""
    st.sidebar.title("Finance Agent")

    st.sidebar.button(
        "New conversation",
        on_click=_new_conversation,
        width="stretch",
        type="primary",
        icon=":material/refresh:",
    )

    st.sidebar.subheader("MCP status")
    with st.sidebar:
        _status_badge("Belvo MCP", url_reachable(settings.belvo_mcp_url))

        if charts_requested:
            verdict = _cached_chart_server(settings.chart_mcp_host, settings.chart_mcp_port)
            _status_badge("Chart MCP", bool(verdict["available"]))
        else:
            _status_badge("Chart MCP", False, off_label="disabled")

    if st.sidebar.button("Settings", width="stretch", icon=":material/settings:"):
        _settings_dialog(settings)


def _status_badge(label: str, ok: bool, *, off_label: str | None = None) -> None:
    """Render a single MCP reachability indicator as a colored ``st.badge``."""
    if ok:
        st.badge(label, icon=":material/check_circle:", color="green")
    else:
        text = label if off_label is None else f"{label} ({off_label})"
        st.badge(text, icon=":material/cancel:", color="red")


# --------------------------------------------------------------------------- #
# Chat tab
# --------------------------------------------------------------------------- #


def _render_persisted_status(message: dict[str, Any]) -> None:
    """Re-render the collapsed process panel for a past assistant turn.

    The live ``st.status`` is lost on rerun, so we rebuild it from the stored
    transcript (reasoning + tool/skill activity) and the tool-call count.
    """
    transcript = message.get("transcript")
    if not transcript:
        return
    count = int(message.get("tool_calls", 0) or 0)
    label = f"Done — {count} tool call{'s' if count != 1 else ''}" if count else "Done"
    with st.status(label, state="complete", expanded=False):
        st.markdown(transcript)


def _render_message_footer(meta: dict[str, Any] | None) -> None:
    """Render a small gray metadata caption under an assistant answer.

    Shows model, time of day, response time, and (when present) output tokens and
    tool-call count -- the per-message footer pattern from langchain-mcp-client.
    """
    if not meta:
        return
    parts: list[str] = []
    model = str(meta.get("model", "")).split(":")[-1]
    if model:
        parts.append(model)
    if meta.get("ts"):
        parts.append(str(meta["ts"]))
    elapsed = meta.get("elapsed_s")
    if isinstance(elapsed, int | float):
        parts.append(f"{elapsed * 1000:.0f}ms" if elapsed < 1 else f"{elapsed:.1f}s")
    usage = meta.get("usage") or {}
    output_tokens = usage.get("output_tokens")
    if output_tokens:
        parts.append(f"{output_tokens} tok")
    tools = usage.get("tool_calls")
    if tools:
        parts.append(f"{tools} tool{'s' if tools != 1 else ''}")
    if parts:
        st.caption(":material/smart_toy: " + " · ".join(parts))


def _render_chat(agent: Agent[Any, Any], settings: Settings, config: dict[str, Any]) -> None:
    """Render chat history, the empty-state pills, and any queued turn.

    A queued prompt (from the pinned ``st.chat_input`` or a suggestion pill) is
    consumed from ``st.session_state._pending`` at the top of this render so the
    turn runs inside the Chat tab regardless of which tab the user submitted from.
    """
    store = (
        _cached_skill_store(str(settings.skills_dir), str(settings.user_skills_dir))
        if config["enable_skills"]
        else None
    )

    pending: str | None = st.session_state._pending

    if not st.session_state.messages and pending is None:
        _render_suggestions()

    for index, message in enumerate(st.session_state.messages):
        with st.chat_message(message["role"]):
            if message["role"] == "assistant" and "result" in message:
                _render_persisted_status(message)
                render_answer(message["result"])
                _render_message_footer(message.get("meta"))
                st.feedback(
                    "thumbs",
                    key=f"feedback-{index}",
                    on_change=_on_feedback,
                    args=(index,),
                )
                _render_skill_confirm(index, message, store)
            else:
                st.markdown(md_escape(message["content"]))

    if pending is None:
        return

    # Consume the queued prompt exactly once.
    st.session_state._pending = None
    prompt = pending

    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(md_escape(prompt))

    started = time.perf_counter()
    with st.chat_message("assistant"):
        turn, transcript, tool_calls = _execute_turn(agent, settings, prompt, store, config)
        if turn is None:
            return
        # The status panel streamed the process and the answer text streamed into
        # its own placeholder; render only the structured extras (figures, cards,
        # dashboard, chart, caveats, ids) below -- show_text=False avoids
        # duplicating the already-streamed answer text.
        render_answer(turn.output, show_text=False)
    elapsed = time.perf_counter() - started

    st.session_state.messages.append(
        {
            "role": "assistant",
            "result": turn.output,
            "transcript": transcript,
            "tool_calls": tool_calls,
            "pending_skill": turn.pending_skill,
            "meta": {
                "model": st.session_state.cfg_model,
                "ts": datetime.now().strftime("%H:%M"),
                "elapsed_s": elapsed,
                "usage": turn.usage,
            },
        }
    )
    st.session_state.history = turn.history
    st.session_state.turns.append(turn)
    # Re-run so the just-finished answer renders through the HISTORY loop above,
    # which re-creates the collapsed status panel from the stored transcript and
    # attaches the single index-keyed thumbs widget. The agent is NOT re-run --
    # the assistant message is already in session_state.
    st.rerun()


def _on_feedback(i: int) -> None:
    """Record a thumbs rating for the assistant message at index ``i``.

    ``st.feedback("thumbs", ...)`` stores ``1`` (up), ``0`` (down) or ``None``
    (cleared) under ``feedback-{i}``. We map that to ``"up"``/``"down"``, pair it
    with the nearest preceding user message and the answer text, and append one
    row to the feedback log. A cleared rating (``None``) is a no-op.
    """
    rating_idx = st.session_state.get(f"feedback-{i}")
    if rating_idx is None:
        return
    rating = "up" if rating_idx == 1 else "down"

    messages: list[dict[str, Any]] = st.session_state.messages
    question = ""
    for j in range(i - 1, -1, -1):
        if messages[j].get("role") == "user":
            question = str(messages[j].get("content", ""))
            break

    answer = messages[i]["result"].answer_text
    model = st.session_state.cfg_model
    record_feedback(
        get_settings().feedback_log,
        rating=rating,
        question=question,
        answer=answer,
        model=model,
    )
    st.toast("Thanks for the feedback!", icon=":material/favorite:")


def _render_skill_confirm(index: int, message: dict[str, Any], store: Any | None) -> None:
    """Render the confirm UI for a skill the agent *staged* via ``save_skill``.

    ``save_skill`` never writes to disk -- it only stages a proposal
    (``{"name", "description", "body"}``) on the turn. Nothing is persisted until the
    user clicks **Save** here, which calls :meth:`SkillStore.save`. The user's choice
    is recorded on the message (``skill_resolved``) so the prompt does not reappear
    after the rerun.
    """
    pending = message.get("pending_skill")
    if not pending:
        return

    resolved = message.get("skill_resolved")
    if resolved == "saved":
        st.caption(f":material/check: Saved skill `{pending['name']}`.")
        return
    if resolved == "discarded":
        st.caption(f":material/close: Discarded the drafted skill `{pending['name']}`.")
        return

    name, description, body = pending["name"], pending["description"], pending["body"]
    with st.container(border=True):
        st.markdown(f":material/auto_stories: **The agent drafted a reusable skill:** `{name}`")
        st.caption(md_escape(description))
        with st.expander("Preview SKILL.md"):
            st.code(body, language="markdown")
        save_col, discard_col = st.columns(2)
        if save_col.button(
            "Save skill", key=f"save-skill-{index}", type="primary", icon=":material/save:"
        ):
            if store is None:
                st.warning("Skills are disabled -- enable them in Settings to save.")
            else:
                try:
                    store.save(name, description, body)
                except Exception as exc:  # noqa: BLE001 - surface, don't crash the chat
                    st.error(f"Could not save skill: {exc}")
                else:
                    message["skill_resolved"] = "saved"
                    st.toast(f"Saved skill '{name}'", icon=":material/check:")
                    st.rerun()
        if discard_col.button("Discard", key=f"discard-skill-{index}", icon=":material/close:"):
            message["skill_resolved"] = "discarded"
            st.rerun()


def _render_suggestions() -> None:
    """Show clickable example questions on an empty chat; selecting one runs it."""
    st.caption("Try asking:")
    selected = st.pills(
        "Suggestions",
        list(SUGGESTIONS.keys()),
        label_visibility="collapsed",
        key="suggestion_pills",
    )
    if selected:
        _queue_prompt(SUGGESTIONS[selected])
        st.rerun()


def _execute_turn(
    agent: Agent[Any, Any],
    settings: Settings,
    prompt: str,
    store: Any | None,
    config: dict[str, Any],
) -> tuple[TurnResult | None, str, int]:
    """Stream one turn into a live ``st.status`` panel.

    Consumes :func:`app._agent_turn.stream_turn`, updating an expanded
    ``st.status`` as events arrive -- accumulating reasoning text, logging each
    tool call/result and skill call/result. Returns ``(turn, transcript,
    tool_calls)``: the :class:`TurnResult` (``None`` on error, after dropping the
    dangling user turn) plus the rendered transcript and tool-call count, so the
    Chat tab can rebuild a collapsed status panel after the post-turn rerun.
    """
    history = st.session_state.history
    enable_charts = config["enable_charts"]

    status = st.status("Thinking...", expanded=True)
    # A single placeholder we *rewrite* each event (container.markdown would
    # otherwise append, duplicating content). The transcript preserves order:
    # reasoning text streams in, and each tool/skill call adds a line.
    body = status.empty()
    # The final answer renders below the status once the typed AnswerResult is
    # complete -- it is a validated tool-call payload, not a text stream, so it is
    # NOT shown token-by-token (a deliberate trade-off of structured output).
    answer_box = st.empty()
    transcript = ""
    tool_calls = 0
    turn: TurnResult | None = None
    error: str | None = None

    def _show() -> None:
        body.markdown(transcript)

    try:
        for event in stream_turn(agent, settings, prompt, history, store, enable_charts):
            kind = event["kind"]
            if kind == "reasoning":
                transcript += md_escape(event["text"])
                _show()
            elif kind in ("tool_call", "skill_call"):
                tool_calls += 1
                icon = ":material/auto_stories:" if kind == "skill_call" else ":material/build:"
                transcript += f"\n\n{icon} `{_format_call(event)}`"
                _show()
            elif kind in ("tool_result", "skill_result"):
                transcript += " :material/check:"
                _show()
            elif kind == "answer":
                answer_box.markdown(md_escape(event["text"]))
            elif kind == "done":
                turn = event["result"]
            elif kind == "error":
                error = event["message"]
    except Exception as exc:  # noqa: BLE001 - surface the real failure to the user
        error = str(exc)

    if error is not None or turn is None:
        message = error or "Agent run produced no result."
        answer_box.empty()
        status.update(label="Agent run failed", state="error", expanded=True)
        status.error(message)
        st.session_state.messages.pop()  # drop the dangling user turn
        return None, transcript, tool_calls

    # Render the complete, validated answer text.
    if turn.output.answer_text:
        answer_box.markdown(md_escape(turn.output.answer_text))

    plural = "s" if tool_calls != 1 else ""
    status.update(
        label=f"Done — {tool_calls} tool call{plural}",
        state="complete",
        expanded=False,
    )
    return turn, transcript, tool_calls


def _format_call(event: dict[str, Any]) -> str:
    """Render a tool/skill call event as ``name(args)`` for the status panel."""
    args = event.get("args", "")
    return f"{event['name']}({args})"


# --------------------------------------------------------------------------- #
# Trace tab
# --------------------------------------------------------------------------- #


def _render_trace_view() -> None:
    """Render the per-turn observability panel and the persisted user feedback."""
    st.subheader("Observability")

    _render_feedback_summary()

    turns: list[TurnResult] = st.session_state.turns
    if not turns:
        st.info("Run a chat turn to see tool traces and token usage here.")
        return

    for index, turn in enumerate(reversed(turns), start=1):
        turn_number = len(turns) - index + 1
        with st.expander(f"Turn {turn_number}", expanded=index == 1):
            render_trace(turn.trace, turn.usage)


def _render_feedback_summary() -> None:
    """Show 👍/👎 counts and a recent-feedback table from the persisted log."""
    st.markdown("#### User feedback")
    entries = load_feedback(get_settings().feedback_log)
    if not entries:
        st.caption("No feedback yet.")
        return

    ups = sum(1 for e in entries if e.get("rating") == "up")
    downs = sum(1 for e in entries if e.get("rating") == "down")
    col_up, col_down = st.columns(2)
    col_up.metric("👍 Up", ups)
    col_down.metric("👎 Down", downs)

    recent = [
        {
            "timestamp": str(e.get("timestamp", "")),
            "rating": str(e.get("rating", "")),
            "question": _truncate(str(e.get("question", "")), 80),
        }
        for e in reversed(entries[-20:])
    ]
    st.dataframe(recent, width="stretch", hide_index=True)


def _truncate(text: str, limit: int) -> str:
    """Trim ``text`` to ``limit`` chars with an ellipsis for table display."""
    return text if len(text) <= limit else text[: limit - 1] + "…"


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #


def main() -> None:
    """Wire settings, the API-key bridge, the sidebar dialog, and the tabbed area."""
    inject_theme()
    base_settings = get_settings()
    _init_state(base_settings)

    if not ensure_api_key(base_settings):
        st.error(
            "No ANTHROPIC_API_KEY available (checked the environment and .env). "
            "Set it before running the agent."
        )
        st.stop()

    # Read configuration from session state (edited by the Settings dialog).
    model: str = st.session_state.cfg_model
    temperature: float = st.session_state.cfg_temperature
    charts_requested: bool = st.session_state.cfg_enable_charts
    enable_skills: bool = st.session_state.cfg_enable_skills

    _render_sidebar(base_settings, charts_requested=charts_requested)

    # Charts are only effective when requested AND the chart MCP is reachable.
    chart_available = False
    if charts_requested:
        verdict = _cached_chart_server(base_settings.chart_mcp_host, base_settings.chart_mcp_port)
        chart_available = bool(verdict["available"])
    enable_charts = charts_requested and chart_available

    if charts_requested and not chart_available:
        st.warning(
            "Chart MCP server is not reachable; charts are disabled for this session. "
            "Numeric answers still work, and any chart spec the model emits will still "
            "be rendered.",
            icon=":material/warning:",
        )

    settings = build_settings(model, temperature)
    agent = _cached_agent(model, temperature, enable_charts, enable_skills)
    config: dict[str, Any] = {"enable_charts": enable_charts, "enable_skills": enable_skills}

    chat_tab, trace_tab = st.tabs([":material/chat: Chat", ":material/search: Trace"])
    with chat_tab:
        _render_chat(agent, settings, config)
    with trace_tab:
        _render_trace_view()

    # Keep the chat input at the top level so it stays pinned to the page bottom.
    # On submit, queue the prompt and rerun; the Chat tab consumes it (so a submit
    # from the Trace tab still renders the turn in the Chat tab).
    if prompt := st.chat_input("Ask about balances, spending, income..."):
        _queue_prompt(prompt)
        st.rerun()


if __name__ == "__main__":
    main()
