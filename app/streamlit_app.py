"""Streamlit frontend for the Belvo finance agent.

A single-page app navigated by sidebar selection with three views:

* **Chat** -- converse with the agent; answers stream token-by-token, then render
  figures (BRL metrics), an optional chart, caveats, and supporting transaction
  ids. Conversation is threaded across turns via the pydantic-ai message history.
* **Trace** -- per-turn tool-call records (tool, args, latency, rows, ok/error)
  and token usage.
* **Skills** -- list/view/upload/delete skills via the shared ``SkillStore``.

The sidebar controls model, temperature, charts/skills toggles, shows MCP
reachability, and starts a new conversation. The agent, skill store, and chart
MCP server are cached as resources (the chart server keyed only to its address;
the agent keyed on model/temperature/charts/skills) so reruns are cheap.

Run::

    uv run streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

# Put the repo root on sys.path BEFORE importing chart_mcp (it is not installed).
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import streamlit as st  # noqa: E402
from app._agent_turn import TurnResult, run_turn  # noqa: E402
from app._render import render_answer, render_trace  # noqa: E402
from app._runtime import (  # noqa: E402
    build_settings,
    ensure_api_key,
    ensure_chart_server,
    get_skill_store,
    url_reachable,
)
from app._skills_ui import render_skills_tab  # noqa: E402

from finance_agent.config import get_settings  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Iterator

    from pydantic_ai import Agent

    from finance_agent.config import Settings

MODEL_OPTIONS = [
    "anthropic:claude-sonnet-4-6",
    "anthropic:claude-opus-4-8",
    "anthropic:claude-haiku-4-5",
]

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
    """Build (and cache) the agent for the current sidebar configuration.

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


def _init_state() -> None:
    """Initialise per-session containers for chat history and traces."""
    st.session_state.setdefault("messages", [])  # display dicts for st.chat_message
    st.session_state.setdefault("history", None)  # pydantic-ai ModelMessage list
    st.session_state.setdefault("turns", [])  # list of TurnResult for the trace tab


def _new_conversation() -> None:
    """Clear chat history, agent message history, and per-turn traces."""
    st.session_state.messages = []
    st.session_state.history = None
    st.session_state.turns = []


# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #


def _render_sidebar(settings: Settings) -> dict[str, Any]:
    """Render sidebar controls and MCP status; return the selected config."""
    st.sidebar.title(":material/savings: Finance Agent")

    model = st.sidebar.selectbox("Model", MODEL_OPTIONS, index=0)
    temperature = st.sidebar.slider("Temperature", 0.0, 1.0, float(settings.temperature), 0.1)
    enable_charts = st.sidebar.toggle("Enable charts", value=True)
    enable_skills = st.sidebar.toggle("Enable skills", value=True)

    st.sidebar.button(
        "New conversation",
        on_click=_new_conversation,
        use_container_width=True,
        icon=":material/refresh:",
    )

    st.sidebar.divider()
    st.sidebar.subheader("MCP status")

    belvo_ok = url_reachable(settings.belvo_mcp_url)
    _status_line("Belvo MCP", belvo_ok)

    chart_ok = False
    chart_detail = "disabled"
    if enable_charts:
        verdict = _cached_chart_server(settings.chart_mcp_host, settings.chart_mcp_port)
        chart_ok = bool(verdict["available"])
        chart_detail = str(verdict["detail"])
    _status_line("Chart MCP", chart_ok, detail=chart_detail)

    return {
        "model": model,
        "temperature": temperature,
        "enable_charts": enable_charts and chart_ok,
        "enable_charts_requested": enable_charts,
        "chart_available": chart_ok,
        "enable_skills": enable_skills,
    }


def _status_line(label: str, ok: bool, detail: str | None = None) -> None:
    """Render a single colored MCP reachability indicator in the sidebar."""
    icon = ":material/check_circle:" if ok else ":material/cancel:"
    color = "green" if ok else "red"
    text = f":{color}[{icon} {label}]"
    if detail:
        text += f"  \n:gray[{detail}]"
    st.sidebar.markdown(text)


# --------------------------------------------------------------------------- #
# Chat view
# --------------------------------------------------------------------------- #


def _render_chat(agent: Agent[Any, Any], settings: Settings, config: dict[str, Any]) -> None:
    """Render the chat history and handle a new user turn."""
    store = (
        _cached_skill_store(str(settings.skills_dir), str(settings.user_skills_dir))
        if config["enable_skills"]
        else None
    )

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            if message["role"] == "assistant" and "result" in message:
                render_answer(message["result"])
            else:
                st.markdown(message["content"])

    prompt = st.chat_input("Ask about balances, spending, income...")
    if not prompt:
        return

    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        turn = _execute_turn(agent, settings, prompt, store, config)
        if turn is None:
            return
        # answer_text was already streamed/shown in _execute_turn; render only the
        # structured extras (figures, chart, caveats, supporting ids) below it.
        render_answer(turn.output, show_text=False)

    st.session_state.messages.append({"role": "assistant", "result": turn.output})
    st.session_state.history = turn.history
    st.session_state.turns.append(turn)


def _execute_turn(
    agent: Agent[Any, Any],
    settings: Settings,
    prompt: str,
    store: Any | None,
    config: dict[str, Any],
) -> TurnResult | None:
    """Run one turn and reveal its answer text with a streaming effect.

    This agent's structured ``output_type`` (``AnswerResult``) means the model
    never produces a raw text response, so pydantic-ai's ``stream_text()`` cannot
    be used. Per the stability-over-streaming guidance we run the turn to
    completion (non-streaming) under a spinner, then reveal the final
    ``answer_text`` token-by-token via ``st.write_stream`` for a streamed feel.

    Returns the :class:`TurnResult`, or ``None`` after surfacing an error.
    """
    history = st.session_state.history
    enable_charts = config["enable_charts"]

    try:
        with st.spinner("Thinking..."):
            turn = run_turn(agent, settings, prompt, history, store, enable_charts)
    except Exception as exc:  # noqa: BLE001 - surface the real failure to the user
        st.error(f"Agent run failed: {exc}")
        st.session_state.messages.pop()  # drop the dangling user turn
        return None

    st.write_stream(_reveal(turn.output.answer_text))
    return turn


def _reveal(text: str, chunk_size: int = 4, delay: float = 0.012) -> Iterator[str]:
    """Yield ``text`` in small chunks for a token-by-token reveal effect."""
    for start in range(0, len(text), chunk_size):
        yield text[start : start + chunk_size]
        time.sleep(delay)


# --------------------------------------------------------------------------- #
# Trace view
# --------------------------------------------------------------------------- #


def _render_trace_view() -> None:
    """Render the per-turn observability panel."""
    st.subheader("Observability")
    turns: list[TurnResult] = st.session_state.turns
    if not turns:
        st.info("Run a chat turn to see tool traces and token usage here.")
        return

    for index, turn in enumerate(reversed(turns), start=1):
        turn_number = len(turns) - index + 1
        with st.expander(f"Turn {turn_number}", expanded=index == 1):
            render_trace(turn.trace, turn.usage)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #


def main() -> None:
    """Wire settings, the API key bridge, the sidebar, and the selected view."""
    _init_state()

    base_settings = get_settings()
    if not ensure_api_key(base_settings):
        st.error(
            "No ANTHROPIC_API_KEY available (checked the environment and .env). "
            "Set it before running the agent."
        )
        st.stop()

    config = _render_sidebar(base_settings)

    if config["enable_charts_requested"] and not config["chart_available"]:
        st.warning(
            "Chart MCP server is not reachable; charts are disabled for this session. "
            "Numeric answers still work, and any chart spec the model emits will still "
            "be rendered.",
            icon=":material/warning:",
        )

    settings = build_settings(config["model"], config["temperature"])
    agent = _cached_agent(
        config["model"],
        config["temperature"],
        config["enable_charts"],
        config["enable_skills"],
    )

    view = st.sidebar.radio(
        "View",
        ["Chat", "Trace", "Skills"],
        label_visibility="collapsed",
        horizontal=True,
    )

    if view == "Chat":
        _render_chat(agent, settings, config)
    elif view == "Trace":
        _render_trace_view()
    else:
        store = get_skill_store(settings)
        render_skills_tab(store, settings)


if __name__ == "__main__":
    main()
