# Prefab (`prefab_ui`) — Implementation Reference

> Curated for the Belvo Financial Specialist Agent build (in-response charts via a chart MCP server).
> **Verified via Context7** (`/prefecthq/prefab`) on 2026-06-06.
> Sources: prefab docs `components/bar-chart.mdx`, `components/pie-chart.mdx`,
> `snippets/.../welcome`, `examples/sales-dashboard.mdx`, `running/fastmcp.mdx`, `serve.mdx`,
> `references/reactive.md`, `VISION.md`.

**What Prefab is:** a Python *generative UI* framework (100+ prebuilt components + bundled React
renderer). It is **not** a workflow/DAG tool — for this project "build graphs" means **build charts**.
It supports being exposed as an **MCP app** out of the box (FastMCP), and can emit **self-contained
HTML** — which is our bridge for rendering inside Streamlit.

---

## 1. Imports

```python
from prefab_ui.app import PrefabApp
from prefab_ui.components.charts import BarChart, PieChart, ChartSeries   # LineChart, sparkline also exist
from prefab_ui.components import Card, CardHeader, CardTitle, CardContent, Column, Row, Heading, Text
from prefab_ui.rx import Rx
```
CLI entry point: `prefab`.

---

## 2. Composition DSL (context managers)

```python
with PrefabApp(title="Spend by category", css_class="p-6") as app:
    with Card():
        with CardHeader():
            CardTitle("Food & Groceries — last 30 days")
        with CardContent():
            BarChart(
                data=[
                    {"week": "W1", "spend": 120.5},
                    {"week": "W2", "spend": 98.0},
                    {"week": "W3", "spend": 210.3},
                    {"week": "W4", "spend": 75.4},
                ],
                series=[ChartSeries(data_key="spend", label="Spend (R$)")],
                x_axis="week",
                height=240, bar_radius=4,
                show_legend=True, show_tooltip=True, show_grid=True,
            )
```

### Output / rendering (the important part for Streamlit)
```python
html = app.html()      # self-contained HTML  ->  st.iframe(html, height=300)
wire = app.to_json()   # compact JSON wire format (view + state)
```

---

## 3. Chart components

### BarChart
```python
BarChart(
    data=[{"month": "Jan", "desktop": 186, "mobile": 80}, ...],
    series=[ChartSeries(data_key="desktop", label="Desktop"),
            ChartSeries(data_key="mobile",  label="Mobile")],
    x_axis="month",
    show_legend=True,        # plus: height, stacked, horizontal, bar_radius, show_tooltip,
                             #       animate, show_grid, show_y_axis, y_axis_format
)
```

### PieChart
```python
PieChart(
    data=[{"category": "Food", "amount": 420}, {"category": "Transport", "amount": 180}, ...],
    data_key="amount",
    name_key="category",
    inner_radius=60,         # 0 = pie, >0 = donut
    show_legend=True,
    height=250,
)
```

> Note: snippets show both `dataKey`/`data_key` forms; the Python API uses **snake_case**
> (`data_key`, `x_axis`) and serializes to camelCase in the wire JSON.

---

## 4. Expose as an MCP app (FastMCP)

```python
from fastmcp import FastMCP
from prefab_ui.app import PrefabApp

mcp = FastMCP("Charts")

@mcp.tool(app=True)
def build_bar_chart(title: str, data: list[dict], series: list[dict], x_axis: str) -> PrefabApp:
    """Render a bar chart from rows + series definitions."""
    with PrefabApp(title=title, css_class="p-4") as app:
        BarChart(data=data,
                 series=[ChartSeries(**s) for s in series],
                 x_axis=x_axis, show_legend=True, show_tooltip=True)
    return app
```

Alternative return shape (component tree + state):
```python
# from prefab_ui import UIResponse
@mcp.tool()
async def list_users() -> UIResponse:
    with DataTable(data=users, sortable=True) as view:
        pass
    return UIResponse(view=view, state={"users": users})
```

---

## 5. Serve standalone (dev only)

```bash
prefab serve app.py --reload     # -> http://127.0.0.1:5175 with hot reload
```

---

## 6. Reactive references (probably not needed for static charts)

```python
slider = Slider(min=0, max=100, name="brightness")
Metric(value=slider.rx)               # {{ brightness }}
price, qty = Rx("price"), Rx("quantity")
(price * qty).currency()              # {{ price * quantity | currency }}
(qty > 0).then("In stock", "")        # conditional
```

---

## Decision for this project
- The **chart MCP server** (FastMCP, `prefab_ui`) exposes `build_bar_chart` / `build_pie_chart` /
  `build_line_chart` (or one `build_chart(spec)`), returning the **compact wire JSON / spec** as the
  tool result — *not* a giant HTML blob through the LLM.
- The agent puts that spec into `AnswerResult.chart`.
- **Streamlit** rebuilds the `PrefabApp` from the spec and embeds `app.html()` via
  `st.iframe(...)`.
- **Fallback:** if Prefab embedding misbehaves, render the same spec with **Altair** (ships with
  Streamlit) — the spec is plain data, so the fallback is cheap.
