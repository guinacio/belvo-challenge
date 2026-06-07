"""Application settings loaded from the environment / ``.env``.

All settings use the ``BELVO_`` env prefix except ``anthropic_api_key``, which is
read from the canonical ``ANTHROPIC_API_KEY`` variable (with a ``BELVO_`` fallback)
so the Anthropic provider picks it up without extra wiring.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_PACKAGE_DIR = Path(__file__).resolve().parent
_DEFAULT_SKILLS_DIR = _PACKAGE_DIR / "skills" / "library"
_DEFAULT_USER_SKILLS_DIR = Path("skills_user")


class Settings(BaseSettings):
    """Runtime configuration for the finance agent."""

    model_config = SettingsConfigDict(
        env_prefix="BELVO_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Model / generation
    model: str = "anthropic:claude-sonnet-4-6"
    temperature: float = 0.0

    # Belvo Open Finance MCP
    belvo_mcp_url: str = "http://localhost:8000/mcp"
    belvo_mcp_token: str = "belvo-demo-token"

    # Chart MCP (Prefab)
    chart_mcp_url: str = "http://localhost:8001/mcp"
    chart_mcp_host: str = "127.0.0.1"
    chart_mcp_port: int = 8001

    # Skills
    skills_dir: Path = _DEFAULT_SKILLS_DIR
    user_skills_dir: Path = _DEFAULT_USER_SKILLS_DIR

    # Observability
    log_level: str = "INFO"
    logfire_enabled: bool = False
    feedback_log: Path = Path("feedback.jsonl")

    # Credentials (read from ANTHROPIC_API_KEY, not BELVO_ prefixed)
    anthropic_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("ANTHROPIC_API_KEY", "BELVO_ANTHROPIC_API_KEY"),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached, process-wide :class:`Settings` instance."""
    return Settings()
