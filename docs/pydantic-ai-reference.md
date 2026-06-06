# Pydantic AI — Implementation Reference

> Curated for the Belvo Financial Specialist Agent build.
> **Verified via Context7** (`/pydantic/pydantic-ai`) on 2026-06-06.
> Sources: pydantic-ai docs `mcp/client.md`, `mcp/fastmcp-client.md`, `output.md`, `agent.md`,
> `native-tools.md`, project `README.md`.

This is a task-focused cheat sheet — only the surface area we need for an agent that connects to a
remote MCP over Streamable HTTP (with auth), returns structured output, streams, and carries state
via dependency injection. Confirm exact kwargs against the installed version before coding.

---

## 1. Model selection (Anthropic, configurable)

Models are selected by a provider-prefixed string. Make this an env-driven setting.

```python
from pydantic_ai import Agent

agent = Agent('anthropic:claude-sonnet-4-6')   # default
# configurable: 'anthropic:claude-opus-4-8' | 'anthropic:claude-haiku-4-5'
```

`ANTHROPIC_API_KEY` is read from the environment by the Anthropic provider.

---

## 2. Connecting to an MCP server — use the **client toolset** (not native MCP)

The Belvo MCP is on `localhost` and requires `Authorization: Bearer belvo-demo-token`. Use the
**client-side toolset**, which makes *Pydantic AI* (running locally) call the MCP and proxy results
to the model:

```python
from pydantic_ai import Agent
from pydantic_ai.mcp import MCPServerStreamableHTTP

belvo = MCPServerStreamableHTTP(
    'http://localhost:8000/mcp',
    headers={'Authorization': 'Bearer belvo-demo-token'},
)
charts = MCPServerStreamableHTTP('http://localhost:8001/mcp')   # our Prefab chart MCP

agent = Agent('anthropic:claude-sonnet-4-6', toolsets=[belvo, charts])  # multiple toolsets
```

Alternative client class: `from pydantic_ai.toolsets.fastmcp import FastMCPToolset` →
`FastMCPToolset('http://localhost:8000/mcp')`.

### ⚠️ Do NOT use Anthropic native MCP for this
`MCPServerTool` / `NativeTool` (from `pydantic_ai.capabilities`) ask the **model provider** to reach
the MCP server directly. Two problems here:
- Anthropic cannot reach a `localhost` server.
- Per `native-tools.md` "Provider Support", the `headers` and `description` params of `MCPServerTool`
  are **supported by OpenAI and xAI, but NOT by Anthropic** — so we couldn't pass the bearer token.

The client toolset (`MCPServerStreamableHTTP`) avoids both issues.

### Connection lifecycle
```python
async with agent:          # opens/closes all registered MCP connections around the runs
    result = await agent.run('...')
```
If you don't enter the context manager, connections are opened automatically when first needed, but
wrapping the work is more efficient. In Streamlit, either open per request or hold the agent open.

> `MCPServerStreamableHTTP` requires the MCP server to already be running — Pydantic AI does not
> start it.

---

## 3. Structured output (`output_type`)

Force the agent to return a validated Pydantic model. Validation failures auto-reprompt the model.

```python
from pydantic import BaseModel, Field
from pydantic_ai import Agent

class AnswerResult(BaseModel):
    answer_text: str
    figures: list[Figure]
    supporting_transaction_ids: list[str] = []
    chart: ChartSpec | None = None
    caveats: list[str] = []

agent = Agent('anthropic:claude-sonnet-4-6', output_type=AnswerResult)
result = await agent.run('What is my balance across all accounts?')
result.output    # -> AnswerResult instance
```

Multiple possible shapes: pass a list, optionally naming the output tools:
```python
from pydantic_ai import ToolOutput
agent = Agent(..., output_type=[ToolOutput(Fruit, name='return_fruit'),
                                ToolOutput(Vehicle, name='return_vehicle')])
```

Use `Field(description=...)` on output fields — it guides the model.

---

## 4. Dependency injection / state (`deps_type` + `RunContext`)

DI is how we carry the data-access client, settings, skill store, and a per-session cache into tools
and instructions in a type-safe way.

```python
from dataclasses import dataclass
from pydantic_ai import Agent, RunContext

@dataclass
class Deps:
    data: DataAccess
    settings: Settings
    skills: SkillStore

agent = Agent('anthropic:claude-sonnet-4-6', deps_type=Deps, output_type=AnswerResult)

result = await agent.run('...', deps=Deps(data=..., settings=..., skills=...))
```

---

## 5. Tools (`@agent.tool`)

The docstring + signature become the tool schema sent to the model.

```python
@agent.tool
async def list_transactions(
    ctx: RunContext[Deps],
    category: str | None = None,
    value_date__gte: str | None = None,
    amount__gte: float | None = None,
) -> list[dict]:
    """List the user's transactions with Belvo-style filters."""
    return await ctx.deps.data.transactions(category=category, ...)
```

For our **deterministic aggregations**, expose them as tools too (the LLM orchestrates; the math
runs in Python).

---

## 6. Dynamic instructions — perfect for the skill catalog

`@agent.instructions` runs at request time and can use deps. Use it to inject each available skill's
`name` + `description` (Agent-Skills progressive-disclosure stage 1):

```python
@agent.instructions
async def skill_catalog(ctx: RunContext[Deps]) -> str:
    lines = [f"- {s.name}: {s.description}" for s in ctx.deps.skills.list()]
    return "Available skills (call load_skill to activate):\n" + "\n".join(lines)
```

---

## 7. Streaming

**Simple token streaming** (good default for the Streamlit chat):
```python
async with agent.run_stream('...', deps=deps) as stream:
    async for text in stream.stream_text():     # or stream.stream_output() for structured
        ...
```

**Full event trace** (powers the observability/trace panel — tool calls + token deltas):
```python
async with agent.iter(user_prompt, deps=deps) as run:
    async for node in run:
        if Agent.is_model_request_node(node):
            async with node.stream(run.ctx) as request_stream:
                async for event in request_stream:
                    # PartStartEvent / PartDeltaEvent(TextPartDelta|ThinkingPartDelta|ToolCallPartDelta)
                    # FinalResultEvent -> then request_stream.stream_text()/stream_output()
                    ...
        elif Agent.is_call_tools_node(node):
            async with node.stream(run.ctx) as handle_stream:
                async for event in handle_stream:
                    # FunctionToolCallEvent / FunctionToolResultEvent
                    ...
```

---

## 8. Observability — token usage

```python
result = await agent.run('...')
result.usage          # RunUsage(input_tokens=..., output_tokens=..., requests=...)
```
Log per-turn usage alongside tool-call latency/row-counts. Optional: Logfire integration.

---

## Quick checklist for this project
- [ ] `MCPServerStreamableHTTP(url, headers={'Authorization': 'Bearer belvo-demo-token'})`
- [ ] `Agent(model, toolsets=[belvo, charts], deps_type=Deps, output_type=AnswerResult)`
- [ ] `async with agent:` around runs
- [ ] `@agent.tool` for retrieval + deterministic aggregations + skill tools
- [ ] `@agent.instructions` for the dynamic skill catalog
- [ ] `run_stream().stream_text()` for chat; `agent.iter(...)` for the trace panel
- [ ] `result.usage` for token observability
