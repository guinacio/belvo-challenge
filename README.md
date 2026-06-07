# Belvo Financial Specialist Agent

A natural-language agent over a single Belvo Open Finance user's financial data. Ask
*"how much did I spend on food last month?"* or *"what's my biggest recurring expense?"*
and get an answer **grounded in the actual data**, with the supporting figures, an optional
chart, and a full trace of every tool the agent called.

Built with **Pydantic AI** (Belvo's default), talking to the provided **Belvo MCP** for data
and a small **Prefab-powered chart MCP** for visuals, with a **Streamlit** chat UI, an
**Agent-Skills** layer for on-demand context, and a **deterministic eval harness** that scores
the agent against ground truth computed straight from the dataset.

---

## TL;DR — run it in under 10 minutes

**Prerequisites:** Docker, Python 3.12+, and [`uv`](https://docs.astral.sh/uv/).

```powershell
# 1. Start both MCP servers: the provided Belvo data MCP (:8000) and the
#    Prefab chart MCP built from this repo (:8001). Compose builds + runs both.
docker compose up -d --build
curl http://localhost:8000/health        # -> {"status":"ok"}  (Belvo data MCP)
curl http://localhost:8001/health        # -> {"status":"ok"}  (chart MCP)

# 2. Install deps
uv sync

# 3. Add your Anthropic key (the agent's LLM)
copy .env.example .env      # then edit .env: ANTHROPIC_API_KEY=sk-ant-...

# 4. Verify the agent works on representative questions (live eval)
uv run python -m eval.run_eval        # -> 7/7 PASS, writes eval/results.md

# 5. Run the app
uv run streamlit run app/streamlit_app.py
```

> Prefer to run them separately? The Belvo MCP standalone is
> `docker run -d -p 8000:8000 --name ofda-mcp gniparcs/intelligence-se-hiring-ofda-mcp:latest`,
> and just the chart server is `docker compose up -d --build chart-mcp`. The app does **not**
> spawn the chart server — start it first (charts are disabled with a warning if it's unreachable,
> and numeric answers still work).

Run the test suite anytime with `uv run pytest` (includes live data-layer tests against the MCP).

---

## What it does

The end user chats in natural language. The agent uses tools to query the Belvo MCP, runs
**deterministic** aggregations over the data, and returns a typed answer:

```
AnswerResult {
  answer_text                 # short, leads with the answer
  figures[]                   # {label, value, currency} — the numbers it reports
  supporting_transaction_ids  # provenance
  chart?                      # optional bar/line/pie spec
  caveats[]                   # honest limitations
}
```

Representative questions it handles (the live-eval set, all passing):

| Question | How |
|---|---|
| Current total balance across all accounts | `total_balance` (assets − liabilities) |
| How much did I spend on food in the last 30 days | `spend_on_category` |
| Did my salary come in this month, and how much | `income_in_month` |
| Largest transaction over R$500 in the last 90 days | `transactions_over` |
| My biggest recurring expense | `biggest_recurring_expense` |
| How many recurring expenses do I have | `biggest_recurring_expense` (count) |
| Which month did I spend the most, and how much | `query_transactions` (group by month, sum) |

---

## Architecture

```
Streamlit UI  (chat · trace panel · skills manager · charts)
      │
Pydantic AI Agent ── output_type = AnswerResult (validated)
      │  deps: DataAccess · Settings · TraceBuffer · SkillStore · session tx cache
      │
      ├─ local tools  ── retrieval (compact) + DETERMINISTIC aggregations + skill tools
      │       └─ DataAccess ──▶ Belvo MCP   http://localhost:8000/mcp   (provided)
      └─ chart toolset ───────▶ Chart MCP   http://localhost:8001/mcp   (this repo, Prefab)
```

| Module | Responsibility |
|---|---|
| `finance_agent/data_access.py` | Safe layer over the Belvo MCP — **absorbs the two MCP foot-guns** (below) and returns typed models |
| `finance_agent/aggregations.py` | Pure, deterministic math (balances, spend-by-category, recurring detection, a general filter→group→aggregate query) |
| `finance_agent/tools.py` | Agent tools: thin compact retrieval + the deterministic aggregations + trace/error wrapping |
| `finance_agent/agent.py` | Agent wiring: model, structured output, DI, instructions, run/stream helpers |
| `finance_agent/skills/` | Agent-Skills store (progressive disclosure) + bundled skills |
| `finance_agent/observability.py` | Structured logging, per-run tool-call trace, token-usage logging, optional Logfire |
| `chart_mcp/` | FastMCP server that builds chart specs with Prefab + render helpers (Prefab HTML / Altair) |
| `eval/` | Deterministic eval harness (ground truth computed from the dataset) |
| `app/streamlit_app.py` | Chat UI, trace panel, skills manager, chart rendering |

---

## Design decisions (and why)

**Pydantic AI + Anthropic Claude.** Pydantic AI is Belvo's default and its sweet spot — typed
structured outputs, dependency injection for state, a first-class MCP client, and Logfire
observability — maps almost 1:1 onto this challenge's rubric. The model is **configurable**
(`BELVO_MODEL`); default `anthropic:claude-sonnet-4-6` (good cost/quality for tool-calling),
switchable to Opus 4.8 or Haiku 4.5 from the env or the UI. `temperature=0.0` for reproducible,
trustworthy financial answers.

**Agent for orchestration, code for arithmetic (the key boundary).** The LLM decides *which*
data to fetch and *how to explain* it, but it **never does arithmetic**. Every sum, total, and
comparison runs through deterministic Python in `aggregations.py`, exposed as tools. LLMs are
unreliable at adding hundreds of rows; deterministic compute is correct, cheap, and — crucially —
**verifiable** (which is exactly why the eval can assert on exact numbers). This is the
"agent vs workflow" line: orchestration is agentic, computation is a workflow. For the long tail
the specific aggregations don't cover, one general `query_transactions` tool (a typed
filter→group→aggregate) keeps that boundary intact — it extends coverage *without* resorting to
model-authored code execution (e.g. MCP "code mode"), which would trade away exactly this
verifiability.

**Thin, controlled data access instead of exposing raw MCP tools.** Rather than handing the raw
Belvo MCP tools to the model, all data flows through `DataAccess`. This lets us absorb the MCP's
real-world quirks once, return typed models, and keep tool payloads compact. The two quirks
(documented in `docs/mcp-tools-report.md`, found by probing the live server):

- **T-1 — dead pagination cursors.** `list_transactions` always returns `next: null`. A client
  following the cursor silently stops after page 1 and **misses ~348 of 350 transactions**. We
  paginate by incrementing `page` until a short page returns. A live test asserts we get all 350.
- **O-1 — owners aren't enveloped.** `get_owners` returns a bare array (FastMCP-wrapped as
  `{"result": [...]}`), not Belvo's `{count, results, ...}` envelope. We normalize all shapes.

We still demonstrate the Pydantic-AI MCP *client* pattern — the **chart MCP** is attached as a
proper toolset — so both styles are shown, each where it fits.

**Structured output.** `output_type=AnswerResult` means the UI renders figures/charts
deterministically and the eval compares *numbers*, not regex over prose.

**Agent Skills as context management.** Skills follow the open
[Agent Skills standard](https://agentskills.io) (`SKILL.md` folders, progressive disclosure:
discovery → activation → execution). The same mechanism delivers the "skill-style context for the
Open Finance schema" bonus — the `open-finance-schema` skill ships the field guides + drift notes
as `references/`, loaded only when a question needs them. A `skill-builder` skill lets the agent
offer to **crystallize a repeated multi-step analysis into a new skill** on the fly, and the
Streamlit Skills tab lets a user upload/manage their own.

**Production sensibility.** Env-driven config (`pydantic-settings`); typed parsing of every MCP
response (drift caught at the boundary); tools degrade to `{"error": ...}` instead of aborting a
run; every tool call recorded (name, args, latency, row count) with token usage per turn, all
surfaced in the UI's trace panel; optional Logfire.

---

## Eval / verification

`uv run python -m eval.run_eval` runs the agent on the 7 representative questions and compares its
structured figure to **ground truth computed directly from the live dataset** (`eval/ground_truth.py`),
within tolerance. Time-relative windows are anchored to a fixed "today" (the dataset's latest
transaction date, `2026-05-22`) and the agent is given the same anchor, so results are deterministic.

**Result: 7/7 pass.** Reaching the first 6 took two *real* fixes (not eval-fudging): giving the agent
a deterministic notion of "today", and exposing the recurring-group **count** so it could answer the
"how many" question. The 7th — highest-spending **month** — exercises the general `query_transactions`
aggregator, and the agent nails it (April 2026, R$ 12,239.41). Report is written to `eval/results.md`.

`uv run pytest` adds smoke/integration tests: live data-layer tests proving the T-1/O-1 handling
(350 transactions, owner normalized, 3 accounts), exact-number aggregation tests, skill validation
roundtrips, and chart-spec tests. **64 tests pass**; `ruff` and `mypy --strict` are clean — a single
`uv run mypy src chart_mcp app eval tests` type-checks the whole tree (src, app, chart MCP, eval, tests).

---

## Trade-offs considered

- **Wrapping the MCP vs. exposing it raw.** Wrapping costs a little indirection but buys foot-gun
  safety, typing, compact payloads, and testability. Worth it.
- **Skills as instructions vs. replayable workflows.** Skills here are saved *procedures*
  (instructions the agent re-executes), not compiled deterministic pipelines. Simpler and robust;
  the deterministic-workflow variant is noted as a future step.
- **Charts via a standalone MCP server.** More moving parts than a local function, but it matches
  the "MCP server for building viz" intent, shows MCP authoring, and runs as its **own Docker
  service** symmetric with the Belvo MCP (own `/health` + container healthcheck). The app probes it
  and disables charts (with a warning) if it's unreachable — numeric answers still work.
- **Per-turn data-layer connection.** Simpler lifecycle than a long-lived pool; the session
  transaction cache avoids refetching within a turn.
- **No answer-token streaming (typed, deterministic output).** The agent returns a validated
  `AnswerResult` (figures + visuals), so the answer arrives as a structured tool-call payload, not a
  text stream — it renders once complete rather than token-by-token. I chose verifiable, structured
  output over streaming. (The agent's tool & skill *activity* still shows live in the status panel
  and the Trace tab — that's process visibility, not answer streaming.)
- **Extended thinking left off (rich schema over chain-of-thought).** Turning on Anthropic
  "thinking" makes Pydantic AI auto-select strict `NativeOutput`, which our setup can't satisfy two
  ways: (1) the *combined* grammar of all the tool schemas + the rich `AnswerResult` exceeds
  Anthropic's strict-mode limit (`400: compiled grammar is too large`), and (2) strict mode forbids
  free-form `dict` fields (it sets `additionalProperties: false`, forcing `{}`) — yet our viz specs
  deliberately carry dict payloads (chart `data` rows, table `rows`). Enabling thinking would mean
  flattening every dict into typed key/value lists (or `TypedDict`/`dataclass` pairs) and trimming the
  tool surface — sacrificing the expressive, model-friendly visualization schema. We kept the richer
  schema + tool-calling (the model still reasons *across* tool calls) at `temperature=0.0` for
  reproducible answers; thinking would add latency/cost for little gain on these grounded,
  tool-driven questions. (Re-enabling it later is a schema-adaptation task, not a rewrite.)

## Scope & breadth

The brief stresses *quality over breadth* — but it also invites a "plus" (it names streaming and
charts). So I did the **core slice well** (typed tools, deterministic aggregations, structured
output, a real eval) and added two encouraged extras — **charts** and a **skills layer** —
**core-first, with graceful degradation**: each layer (the chart MCP, the skills layer,
dashboards/theming) is independent and degrades cleanly when disabled or unreachable (charts off ⇒
numeric answers still work; no skill store ⇒ the agent runs without it). I deliberately did **not**
add answer **streaming** — a trade-off of the typed, deterministic `AnswerResult` (see Trade-offs).
Breadth never sits on the core's critical path.

## What I consciously cut (and why)

- **Auth / multi-user / deployment / CI** — out of scope per the brief (single synthetic user).
- **Exhaustive edge cases** beyond the representative eval set, and a compiled "replayable skill" format. Both are natural next steps, not needed to demonstrate the slice.

---

## How I used coding agents

This was built **AI-natively with Claude Code**, used as an *orchestrator* rather than a
line-by-line autocomplete:

- **Recon first.** Probed the live MCP and wrote `docs/mcp-tools-report.md` (the T-1/O-1 drift
  findings came from that) before writing any agent code.
- **Grounded the framework choices** by pulling current Pydantic AI and Prefab docs through
  Context7 (saved in `docs/pydantic-ai-reference.md`, `docs/prefab-reference.md`) — this caught a
  real gotcha (Anthropic's native MCP ignores custom auth headers, so the client-toolset pattern is
  required for the localhost MCP).
- **Delegated the build to a multi-agent workflow**: a foundation pass (contracts + data layer +
  tests) followed by parallel agents for the agent core, chart MCP, and skills, then eval and a
  verify/fix pass enforcing `ruff`/`mypy`/`pytest`/eval gates. The Streamlit UI was built by a
  dedicated agent using a Streamlit skill.
- **Where I corrected it:** tightening the agent-vs-workflow boundary (no LLM arithmetic), the
  deterministic "today" anchor so the eval was honest, and the MCP-pagination handling. Where it
  helped most: scaffolding typed modules + tests fast and in parallel. Where it hurt: it needed
  firm contracts up front to avoid drift between parallel agents — so shared models/signatures were
  fixed before fan-out.

---

## Configuration

All settings are env-driven (prefix `BELVO_`, loaded from `.env`); see `finance_agent/config.py`.

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | LLM credentials (required to run the agent/eval/app) |
| `BELVO_MODEL` | `anthropic:claude-sonnet-4-6` | Model id (also `...opus-4-8`, `...haiku-4-5`) |
| `BELVO_TEMPERATURE` | `0.0` | Sampling temperature |
| `BELVO_BELVO_MCP_URL` | `http://localhost:8000/mcp` | Belvo MCP endpoint |
| `BELVO_CHART_MCP_PORT` | `8001` | Chart MCP port |
| `BELVO_LOGFIRE_ENABLED` | `false` | Enable Logfire instrumentation |

## Project layout

```
src/finance_agent/   config · models · data_access · aggregations · tools · agent · observability · skills/
chart_mcp/           Prefab chart MCP server (+ Dockerfile) + render helpers
app/                 Streamlit UI
eval/                cases.yaml · ground_truth.py · run_eval.py · results.md
tests/               data_access (live) · aggregations · skills · chart_mcp
docs/                challenge brief · MCP drift report · Pydantic AI & Prefab references
docker-compose.yml   both MCP servers (Belvo data + chart) as managed services
```
