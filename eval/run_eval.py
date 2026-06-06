"""Run the live eval: agent answers vs. dataset-derived ground truth.

For each case in ``cases.yaml`` this:

1. computes the TRUE primary figure from the live dataset (``ground_truth.py``),
2. runs the agent on the question with ``today`` pinned to the dataset anchor,
3. extracts the agent's primary figure and compares it within ``tolerance``,
4. prints a pass/fail table and writes ``eval/results.md``.

If ``ANTHROPIC_API_KEY`` is not available (env or ``.env``), the live eval is
skipped with a clear message and the process exits 0 (the harness still imports
and the ground-truth functions still run against the live data, so it is safe to
invoke in CI without a key).

Run::

    uv run python -m eval.run_eval
"""

from __future__ import annotations

import asyncio
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from eval.ground_truth import GROUND_TRUTH_FNS, Dataset, GroundTruth, load_dataset
from finance_agent.config import Settings, get_settings
from finance_agent.models import AnswerResult, Figure

_CASES_PATH = Path(__file__).resolve().parent / "cases.yaml"
_RESULTS_PATH = Path(__file__).resolve().parent / "results.md"


@dataclass
class Case:
    """A single eval case parsed from ``cases.yaml``."""

    id: str
    question: str
    fn: str
    params: dict[str, Any]
    tolerance: float


@dataclass
class Outcome:
    """The result of evaluating one case against the agent."""

    case: Case
    truth: GroundTruth
    agent_value: float | None
    passed: bool
    note: str


def load_cases() -> list[Case]:
    """Parse ``cases.yaml`` into typed :class:`Case` objects."""
    raw = yaml.safe_load(_CASES_PATH.read_text(encoding="utf-8"))
    cases: list[Case] = []
    for item in raw["cases"]:
        cases.append(
            Case(
                id=item["id"],
                question=" ".join(item["question"].split()),
                fn=item["fn"],
                params=item.get("params") or {},
                tolerance=float(item["tolerance"]),
            )
        )
    return cases


def _pick_primary_figure(figures: list[Figure], target: float) -> float | None:
    """Pick the agent figure closest to ``target`` (robust to extra figures).

    The agent may surface several figures; the one nearest the ground truth is the
    primary answer for comparison. Returns ``None`` if no figures were produced.
    """
    if not figures:
        return None
    return float(min((f.value for f in figures), key=lambda v: abs(v - target)))


def _compute_truth(case: Case, dataset: Dataset) -> GroundTruth:
    """Resolve and call the ground-truth function named by ``case.fn``."""
    fn = GROUND_TRUTH_FNS.get(case.fn)
    if fn is None:
        raise KeyError(f"unknown ground-truth fn {case.fn!r} for case {case.id!r}")
    result: GroundTruth = fn(dataset, **case.params)
    return result


def has_api_key(settings: Settings) -> bool:
    """True when an Anthropic API key is available (env or ``.env`` via Settings)."""
    return bool(settings.anthropic_api_key)


def _export_api_key(settings: Settings) -> None:
    """Mirror the key from Settings (which reads ``.env``) into ``os.environ``.

    Pydantic AI's Anthropic provider reads ``ANTHROPIC_API_KEY`` from the process
    environment directly, not from our ``Settings``; bridge it so a key kept only
    in ``.env`` is honoured without requiring it to be pre-exported.
    """
    if settings.anthropic_api_key and not os.environ.get("ANTHROPIC_API_KEY"):
        os.environ["ANTHROPIC_API_KEY"] = settings.anthropic_api_key


async def _run_agent_cases(
    settings: Settings, dataset: Dataset, cases: list[Case]
) -> list[Outcome]:
    """Build the agent once and evaluate every case against it."""
    # Imported lazily so the module imports without pydantic_ai model creds.
    from finance_agent.agent import answer, build_agent
    from finance_agent.data_access import DataAccess
    from finance_agent.deps import Deps

    agent = build_agent(settings, enable_charts=False)
    outcomes: list[Outcome] = []

    async with agent, DataAccess(settings) as data:
        for case in cases:
            truth = _compute_truth(case, dataset)
            deps = Deps(
                data=data,
                settings=settings,
                # Pin the agent's clock to the dataset anchor + reuse the snapshot.
                today=dataset.anchor_today,
                transactions=list(dataset.transactions),
            )
            result: AnswerResult = await answer(agent, deps, case.question)
            agent_value = _pick_primary_figure(result.figures, truth.value)

            if agent_value is None:
                passed = False
                note = "agent produced no figure"
            else:
                passed = abs(agent_value - truth.value) <= case.tolerance
                note = "" if passed else f"diff {abs(agent_value - truth.value):.2f}"

            outcomes.append(Outcome(case, truth, agent_value, passed, note))
    return outcomes


def _fmt(value: float | None) -> str:
    """Format a numeric value for the table (``-`` when missing)."""
    return "-" if value is None else f"{value:,.2f}"


def _render_table(outcomes: list[Outcome]) -> str:
    """Render the pass/fail results as a GitHub-flavoured Markdown table."""
    header = (
        "| # | Question | Agent | True | Pass | Note |\n"
        "|---|----------|------:|-----:|:----:|------|"
    )
    rows = [header]
    for i, o in enumerate(outcomes, start=1):
        mark = "PASS" if o.passed else "FAIL"
        question = o.case.question if len(o.case.question) <= 60 else o.case.question[:57] + "..."
        rows.append(
            f"| {i} | {question} | {_fmt(o.agent_value)} | {_fmt(o.truth.value)} "
            f"| {mark} | {o.note or o.truth.note} |"
        )
    return "\n".join(rows)


def _write_results(outcomes: list[Outcome], anchor: str) -> None:
    """Write the Markdown report to ``eval/results.md``."""
    passed = sum(o.passed for o in outcomes)
    total = len(outcomes)
    lines = [
        "# Eval Results",
        "",
        f"- Anchor `today`: **{anchor}** (latest transaction date)",
        f"- Pass rate: **{passed}/{total}**",
        "",
        _render_table(outcomes),
        "",
    ]
    _RESULTS_PATH.write_text("\n".join(lines), encoding="utf-8")


def _print_table(outcomes: list[Outcome]) -> None:
    """Print a compact fixed-width pass/fail table to stdout."""
    print(f"{'id':<26} {'agent':>12} {'true':>12}  pass  note")
    print("-" * 78)
    for o in outcomes:
        mark = "PASS" if o.passed else "FAIL"
        agent_s = _fmt(o.agent_value)
        true_s = _fmt(o.truth.value)
        print(f"{o.case.id:<26} {agent_s:>12} {true_s:>12}  {mark}  {o.note}")


async def _main_async() -> int:
    settings = get_settings()
    cases = load_cases()

    print("Loading live dataset from Belvo MCP ...")
    dataset = await load_dataset(settings)
    print(
        f"Loaded {len(dataset.accounts)} accounts, {len(dataset.transactions)} transactions; "
        f"anchor today = {dataset.anchor_today}"
    )

    if not has_api_key(settings):
        print(
            "\nANTHROPIC_API_KEY not found (checked env and .env). "
            "The live agent eval needs it to run.\n"
            "Ground-truth functions executed successfully against the live data; "
            "skipping the agent comparison and exiting 0."
        )
        for case in cases:
            truth = _compute_truth(case, dataset)
            print(f"  [truth] {case.id:<26} = {truth.value:>12,.2f} {truth.unit}  ({truth.note})")
        return 0

    _export_api_key(settings)
    print(f"Running {len(cases)} agent cases with model {settings.model} ...\n")
    outcomes = await _run_agent_cases(settings, dataset, cases)

    _print_table(outcomes)
    _write_results(outcomes, str(dataset.anchor_today))
    passed = sum(o.passed for o in outcomes)
    print(f"\nPass rate: {passed}/{len(outcomes)}  (report: {_RESULTS_PATH})")
    return 0 if passed == len(outcomes) else 1


def main() -> int:
    """Entry point: run the eval and return a process exit code."""
    return asyncio.run(_main_async())


if __name__ == "__main__":
    sys.exit(main())
