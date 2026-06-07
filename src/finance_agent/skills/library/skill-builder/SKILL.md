---
name: skill-builder
description: Use after completing a non-trivial, multi-step analysis that the user (or others) is likely to repeat -- to offer to crystallize the procedure into a new reusable skill via save_skill, with a well-formed name, a when-to-use description, and numbered steps referencing the agent's tools.
---

# Crystallizing analyses into new skills

When you have just worked out a reusable, multi-step procedure (several tool
calls and decisions that produced a useful answer), offer to save it as a skill
so the same question is answered faster and more consistently next time.

## When to offer

Offer only when **all** of the following hold:

- the analysis took **multiple steps** (not a single lookup);
- it is **generalizable** (the user would plausibly ask a variant again);
- no existing skill already covers it (check the skill catalog first).

Make it a brief, optional offer -- e.g. "Want me to draft this as a reusable
skill so it's faster next time?" When the user agrees, call `save_skill` to
*draft* it: that stages the skill for the user to review and **Save** in the UI --
it is never written to disk on its own, so the user always has the final say.

## How to author a good skill

Call `save_skill(name, description, body)` to draft (stage) the skill:

1. **`name`** -- lowercase letters/digits with single hyphens, 1-64 chars
   (no leading/trailing/consecutive hyphens), e.g. `monthly-cashflow-report`.
   It becomes the folder name.
2. **`description`** -- 1-1024 chars, written as a **when-to-use trigger** so
   future discovery matches the right questions. Start with "Use when ..." and
   list the phrasings/intents that should activate it.
3. **`body`** -- Markdown with a short intro then **numbered steps**. Each step
   should name the concrete agent tool(s) it uses (retrieval, the specific
   aggregation, charting) and the decision made. End with how to present the
   result (figures, chart, caveats).

## Quality bar for the body

- Steps are concrete and ordered; another run could follow them verbatim.
- Reference real tools by name; don't invent capabilities.
- Note relevant data quirks (e.g. paginate fully -- see `open-finance-schema`).
- Keep it tight: a focused procedure, not an essay.

## Example skeleton

```markdown
# <Short title>

<One-sentence purpose.>

## Procedure
1. Retrieve <data> with <retrieval tool> (full history; pagination is handled).
2. Compute <metric> with the <aggregation> tool over <window>.
3. <Decision / interpretation step>.
4. Present: <figures>, optional <chart kind>, and <caveats>.
```

`save_skill` does NOT persist the skill -- it stages a draft. After calling it,
tell the user you've drafted the skill (name it) and that they can review and
**Save** it in the UI; once they do, it appears in the catalog for future questions.
