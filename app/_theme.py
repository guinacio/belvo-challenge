"""Belvo brand CSS layered on top of Streamlit's native theme.

``config.toml`` carries the heavy lifting (colors, fonts, radii). This module
adds the restrained brand touches Streamlit's theme options cannot express:
the lime accent on hovers/focus, branded chat bubbles, tab underline, badge and
metric polish. Call :func:`inject_theme` at the top of ``main()`` -- it must run
on every rerun (CSS added via ``st.markdown`` is re-rendered each run).
"""

from __future__ import annotations

import streamlit as st

# Belvo design tokens (kept local so the CSS reads as one self-contained block).
_PRIMARY = "#0663F9"
_PRIMARY_HOVER = "#0550D0"
_ACCENT = "#D4FB50"
_ACCENT_TEXT = "#0B0B0C"
_INK = "#0B0B0C"
_SLATE = "#62666E"
_CREAM = "#F6F4EC"
_BONE = "#FBFAF4"
_WARM_LINE = "#E4E1D8"

BELVO_CSS: str = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Figtree:wght@400;500;600;700&family=Geist:wght@300;400;500;600;700&family=Geist+Mono:wght@400;500&display=swap');

:root {{
    --belvo-primary: {_PRIMARY};
    --belvo-primary-hover: {_PRIMARY_HOVER};
    --belvo-accent: {_ACCENT};
    --belvo-cream: {_CREAM};
    --belvo-warm-line: {_WARM_LINE};
}}

/* Body uses Geist; headings/titles use Figtree 700. */
html, body, .stApp,
[data-testid="stAppViewContainer"], [data-testid="stSidebar"] {{
    font-family: 'Geist', system-ui, sans-serif;
}}
h1, h2, h3, h4,
[data-testid="stHeading"] h1, [data-testid="stHeading"] h2,
[data-testid="stHeading"] h3, [data-testid="stHeading"] h4 {{
    font-family: 'Figtree', system-ui, sans-serif;
    font-weight: 700;
    letter-spacing: -0.01em;
    color: {_INK};
}}

/* Pill buttons; lime accent on hover/focus for the secondary ones. */
[data-testid="stBaseButton-secondary"]:hover {{
    border-color: var(--belvo-primary);
    color: var(--belvo-primary);
}}
[data-testid="stBaseButton-secondary"]:focus-visible,
[data-testid="stBaseButton-primary"]:focus-visible {{
    outline: 3px solid var(--belvo-accent);
    outline-offset: 1px;
}}
[data-testid="stBaseButton-primary"]:hover {{
    background-color: var(--belvo-primary-hover);
    border-color: var(--belvo-primary-hover);
}}

/* Tabs: Belvo-blue active label with a lime underline accent. */
[data-baseweb="tab-list"] {{ gap: 0.25rem; }}
[data-baseweb="tab"][aria-selected="true"] {{ color: var(--belvo-primary); }}
[data-baseweb="tab-highlight"] {{ background-color: var(--belvo-accent); height: 3px; }}

/* Suggestion / selection pills: blue when active. */
[data-testid="stPills"] [aria-checked="true"],
[data-baseweb="tag"] {{
    background-color: var(--belvo-primary);
    border-color: var(--belvo-primary);
    color: #FFFFFF;
}}

/* Chat bubbles: cream for the assistant, faint blue tint for the user. */
[data-testid="stChatMessage"] {{
    border-radius: 16px;
    border: 1px solid var(--belvo-warm-line);
    background-color: {_BONE};
}}
[data-testid="stChatMessageAvatarUser"] + [data-testid="stChatMessageContent"],
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {{
    background-color: rgba(6, 99, 249, 0.05);
    border-color: rgba(6, 99, 249, 0.18);
}}

/* Metric cards: subtle warm surface and rounded corners. */
[data-testid="stMetric"] {{
    background-color: var(--belvo-cream);
    border: 1px solid var(--belvo-warm-line);
    border-radius: 12px;
    padding: 0.75rem 1rem;
}}
[data-testid="stMetricValue"] {{
    font-family: 'Figtree', system-ui, sans-serif;
    font-weight: 700;
}}
[data-testid="stMetricLabel"] {{ color: {_SLATE}; }}

/* Badges: rounded pill, inherit semantic colors from the native theme. */
[data-testid="stBadge"] > div {{
    border-radius: 999px;
    font-weight: 500;
}}

/* Inputs / text areas: focus ring in Belvo blue. */
[data-baseweb="input"]:focus-within,
[data-baseweb="textarea"]:focus-within,
[data-testid="stChatInput"]:focus-within {{
    border-color: var(--belvo-primary) !important;
    box-shadow: 0 0 0 1px var(--belvo-primary);
}}
</style>
"""


def inject_theme() -> None:
    """Inject :data:`BELVO_CSS`. Must run on EVERY rerun.

    Streamlit re-renders the page from scratch each run, so CSS added via
    ``st.markdown`` belongs to that run's output. A once-per-session guard would
    drop the styles after the first ``st.rerun()`` (e.g. the tabs revert) -- so
    this re-injects unconditionally every time.
    """
    st.markdown(BELVO_CSS, unsafe_allow_html=True)
