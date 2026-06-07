# How this project was built — an AI-native, human-steered process

This document is a candid record of *how* the Belvo Financial Specialist Agent was built, not
just what it is. The work was done with **Claude Code as an orchestrator**, but every important
decision — scope, architecture, separation of concerns, quality bar — was **driven by the human**
through tight specification, constraints, and course corrections. The aim here is to make the
collaboration legible: where the human set direction, where agents did the heavy lifting, and how
the two were kept honest.

---

## 1. The human brought the spec, the constraints, and a point of view

This did not start from "build me an app." It started from a clear framing:

- **Recon before code.** The live MCP was probed first and the findings written up in
  [`mcp-tools-report.md`](mcp-tools-report.md) — including the two drifts that became the project's
  "production sensibility" centerpiece: **T-1** (dead pagination cursors — page by incrementing, or
  silently lose ~348/350 transactions) and **O-1** (owners returned as a bare array, not an
  envelope). Knowing the foot-guns *up front* shaped the whole data layer.
- **An explicit point of view on the stack.** The human proposed **Pydantic AI** (Belvo's default)
  or the Anthropic Agent SDK, **Streamlit** for the UI, and called out the exact evaluation
  dimensions to optimize for: *agent design* (sensible tool boundaries, agent-vs-workflow,
  structured outputs, state), *production sensibility* (validation, error paths, observability,
  configurable models, no foot-guns), and *eval/verification*.
- **Ambitions, stated as ambitions.** A Prefab-based chart capability, an uploadable **Skills**
  manager, and a **skill-builder** skill that the agent could offer when an analysis was worth
  crystallizing.

The value of this framing: the agent never had to guess the success criteria. They were given.

---

## 2. Discussion and scoping happened *before* building (plan mode)

Rather than jump in, we used **plan mode** to converge:

- **Honest pushback on scope.** The brief is loud about *quality over breadth* ("one slice done
  well > five half-baked"). The human's list was ambitious, so the trade-off was surfaced directly
  and the plan was structured **core-first with graceful degradation** — each layer independently
  shippable, with a documented cut-list.
- **Grounding against new libraries.** "Build charts with Prefab" was checked against reality — Prefab
  turned out to be a **Python MCP-app UI framework**.
- **Clarifying forks with the human, not assumptions.** Key decisions (Anthropic key → Pydantic AI;
  Streamlit + Prefab charts; "go broad" but core-first; skills following the **Agent Skills open
  standard** the human pointed to at agentskills.io) were resolved by *asking*, then written into
  the plan before any code.

---

## 3. Context7 for fresh, version-correct documentation

A recurring rule throughout: **don't code library APIs from memory — pull current docs.** Context7
was used to fetch up-to-date specs for every framework touched, and the distilled results were saved
into the repo so they're reviewable:

- [`pydantic-ai-reference.md`](pydantic-ai-reference.md) — the MCP client toolset, structured
  `output_type`, dependency injection, streaming, usage. This caught a genuine gotcha: **Anthropic's
  *native* MCP integration ignores custom auth headers**, so the localhost MCP must be reached via
  the **client toolset** (`MCPServerStreamableHTTP`), not the native path.
- [`prefab-reference.md`](prefab-reference.md) — `prefab_ui` chart components and, crucially,
  `PrefabApp(...).html()` (self-contained HTML), which became the Streamlit embedding bridge.
- FastMCP docs — confirmed `@mcp.custom_route("/health", ...)` and the `http` transport, used to
  give the chart server its own `/health` symmetric with the Belvo MCP.

Grounding first meant the generated code used the *real* current APIs, not plausible-but-stale ones.

---

## 4. Orchestration: a deterministic multi-agent workflow

When the human said **"act an orchestrator"** and explicitly opted into a dynamic workflow,
the build was run as a **4-phase Workflow** rather than one long linear pass.

> **This is brand-new tooling — days old at build time.** Dynamic Workflows in Claude Code were
> [announced on 28 May 2026](https://claude.com/blog/introducing-dynamic-workflows-in-claude-code),
> roughly a week before this project was built (early June 2026). They let the orchestrator script a
> *deterministic* multi-agent pipeline (loops, fan-out, barriers, verify stages) in code instead of
> hoping a single model run does everything. This build is an early, practical use of that capability:
> parallel module generation under fixed contracts, with a verification phase baked into the pipeline.

The phases:

```
Phase 1  Foundation   (1 agent, sequential)  — config, models, data_access (T-1/O-1),
                                                aggregations + tests; emits a CONTRACT MANIFEST
Phase 2  Core modules (3 agents, parallel)   — agent core | chart MCP | skills system
Phase 3  Eval         (1 agent)              — cases + ground-truth-from-dataset + runner
Phase 4  Verify       (1 agent)              — ruff + mypy --strict + pytest + live eval, fix to green
```

Two deliberate choices made the parallelism safe and the result coherent:

- **Shared contracts up front.** Before fan-out, the exact module signatures (model names,
  `DataAccess` methods, `build_agent` shape, `SkillStore` API) were fixed and passed to every
  Phase-2 agent. Parallel agents working from the same contract don't drift.
- **A quality gate as its own phase.** Phase 4 existed only to run `ruff`/`mypy --strict`/`pytest`
  and the **live eval**, and fix until green — so "done" meant *verified*, not *written*.

The workflow reported a clean result: foundation tests proving T-1/O-1 against the live server, and
a **6/6 live eval** that required two *real* agent fixes (a deterministic "today" anchor; a
recurring-count) — not eval fudging.

---

## 5. Specialized agents — including the official Streamlit skill

Different work went to differently-shaped agents:

- **Workflow subagents** for foundation / core / eval / verify, each with a narrow brief and the
  shared contract.
- **A dedicated Streamlit agent** for the UI — and per the human's explicit instruction, it used
  **Streamlit's official Agent Skill** (`developing-with-streamlit`, published by the Streamlit team
  at [github.com/streamlit/agent-skills](https://github.com/streamlit/agent-skills)) rather than
  improvising Streamlit idioms. Using the *vendor's own* skill meant current, idiomatic Streamlit —
  and it shows the Agent Skills standard working end-to-end: an official, versioned skill consumed by
  a subagent here, the same format we *author* skills in for the agent itself (§6). That agent also
  handled a subtle constraint on its own: because the agent uses a structured `output_type`, Pydantic
  AI's `stream_text()` doesn't apply, so turns run **non-streaming**: the answer renders once the typed
  `AnswerResult` is complete (a validated tool-call payload, not a token stream). That's a deliberate
  *trade-off of the structured output* — the tool/skill **activity** still shows live, but the answer
  itself is not token-streamed.

The orchestrator's job was to **scope each agent precisely and review its output** (types, tool
boundaries, foot-guns), not to hand-write everything.

---

## 6. Smart, on-demand use of skills (the human pushed for this)

The human wanted skills to be **first-class and intelligently used**, following the
[Agent Skills standard](https://agentskills.io) (`SKILL.md` folders, **progressive disclosure**:
discovery → activation → execution). The result:

- The agent sees only each skill's **name + description** by default (discovery), and pulls a full
  `SKILL.md` (`load_skill`) or a referenced file (`read_skill_file`) **only when relevant** — keeping
  context small.
- The Open Finance schema (incl. the T-1/O-1 drift notes) ships as the `open-finance-schema`
  **skill's references**, so deep schema detail is loaded on demand instead of bloating the prompt —
  satisfying the brief's "skill-style context management" bonus with the *same* mechanism.
- A **`skill-builder` skill** lets the agent offer to **crystallize a repeated multi-step analysis
  into a new skill** (`save_skill`), and the Streamlit **Skills manager** lets a user upload/view/
  delete skills — agent-authored and user-uploaded skills share one store.

This is the "smart agent use of skills" the human asked for: skills as portable, on-demand context
and as a way for the agent to *teach itself* repeatable procedures.

---

## 7. Separation of concerns — the human's steering on architecture

A consistent thread in the human's direction was **separating processes cleanly** rather than
bundling everything into one app:

- **The chart capability is its own MCP server**, not an in-process function — matching the
  "MCP server for building charts" intent and demonstrating MCP authoring.
- **That chart server became a standalone Docker service**, *symmetric with the provided Belvo MCP*
  (own `/health`, container healthcheck, its own port `:8001` distinct from Belvo's `:8000`),
  managed via `docker-compose.yml`.
- **The Streamlit app no longer spawns the chart server.** At the human's push, the in-app
  subprocess-spawning was removed entirely; the app simply **probes** the externally-managed server
  and disables charts gracefully (numeric answers still work) if it isn't reachable. Each process is
  independently runnable, testable, and replaceable.

This separation makes the system read like a small set of cooperating services — data MCP, chart MCP,
skills layer, agent, UI — each with a single responsibility.

---

## 8. Verification discipline throughout

Quality was treated as non-negotiable and checked continuously, not just at the end:

- `ruff` + `ruff format` + **`mypy --strict`** + `pytest` green at every stage; a PEP 561
  `py.typed` marker was added so the package's types are visible to consumers (`app/`, `chart_mcp/`).
- **Live tests** that hit the running Belvo MCP prove the T-1/O-1 handling (350 transactions, owner
  normalized, 3 accounts).
- An **eval harness whose ground truth is computed directly from the dataset** — the agent's
  structured figures are compared to the true numbers within tolerance (6/6).
- The orchestrator **reviewed subagent output** and fixed real issues (the `py.typed` marker, a
  Pydantic AI deprecation, a return-type `cast`) rather than trusting "it ran."

---

## 9. What this collaboration looked like, in one line each

- **Human:** set the spec, the constraints, the success criteria, and the architecture's separation
  of concerns; pushed for fresh docs, the official Streamlit skill, and smart skill use; controlled
  scope and the commit gate.
- **Agent:** grounded every API in current docs, orchestrated a multi-phase workflow with shared
  contracts, delegated to specialized subagents, and held a hard verification bar — surfacing
  trade-offs and foot-guns instead of hiding them.

The throughline: **AI did the volume, the human kept the judgment** — and the process was structured
so that division was explicit at every step.
