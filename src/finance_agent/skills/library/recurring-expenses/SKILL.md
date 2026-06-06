---
name: recurring-expenses
description: Use when the user asks about recurring charges, subscriptions, monthly bills, regular payments, or "what am I paying every month" -- to detect merchants/descriptions that recur on a monthly cadence, rank them, and report likely subscriptions with average amounts.
---

# Detecting recurring expenses & subscriptions

Identifies OUTFLOW charges that repeat on a roughly monthly cadence (streaming,
utilities, gym, telecom, etc.) so the user can see their recurring commitments.
The heavy lifting is a deterministic aggregation -- your job is to invoke it,
interpret the ranked groups, and present them clearly.

## Procedure

1. **Load the data.** Use the transaction-retrieval tool to get the full
   transaction history (all 350 rows; the data layer paginates correctly -- see
   the `open-finance-schema` skill, T-1). Do not analyze a single page.

2. **Run the recurring detector.** Call the `recurring_expenses` aggregation tool.
   It groups OUTFLOW transactions by merchant name (falling back to a
   digit-stripped, normalized description), keeps only groups that appear in **at
   least 3 distinct calendar months**, and returns them ranked by `avg_amount`
   descending. Each entry has: `description`, `count`, `months`, `avg_amount`,
   `total_amount`, `last_date`.

3. **Interpret cadence.** More distinct `months` with a steady `avg_amount`
   signals a true subscription/bill. A high `count` but few `months` is likely
   frequent discretionary spending (e.g. groceries), not a subscription -- call
   that out rather than mislabeling it.

4. **Present the result.** Lead with the highest-value recurring items. For each,
   state the merchant, the typical monthly amount (`avg_amount`), and how many
   months it has recurred. Surface `figures` for the top items and add a
   `caveat` that detection is heuristic (cadence-based, not a contract list).

See `references/notes.md` for thresholds, edge cases, and answer tips.
