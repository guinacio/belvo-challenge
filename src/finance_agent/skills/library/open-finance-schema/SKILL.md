---
name: open-finance-schema
description: Use when a question needs the exact meaning, type, or quirks of a Belvo Open Finance field (owners, accounts, transactions) -- e.g. what `balance_type`, `amount`/`type` direction, `value_date` vs `accounting_date`, `category`/`subcategory`, or `credit_data` mean, or how pagination and the owners envelope behave. Pulls precise field references so answers cite the right fields and avoid sign/pagination mistakes.
---

# Open Finance schema reference

Authoritative field meanings for the Belvo Open Finance MCP this agent reads
(`get_owners`, `list_accounts`, `list_transactions`). Use it whenever the answer
depends on what a field means, what type it has, or a known data quirk -- not for
arithmetic (the aggregation tools already encode the conventions below).

## Core conventions (memorize these)

- **`amount` is always positive.** Direction comes from `type`:
  `INFLOW` (money in) or `OUTFLOW` (money out). Never infer direction from sign.
- **Balances split by `balance_type`:** `ASSET` (checking, savings) vs
  `LIABILITY` (credit card). Net worth = sum(ASSET) - sum(LIABILITY).
- **Dates are `YYYY-MM-DD` strings.** Prefer `value_date`; fall back to
  `accounting_date`. Transactions are returned sorted by `value_date` descending.
- **Currency is BRL** throughout this dataset.

## When you need exact fields

Read the matching reference file with `read_skill_file`:

- `references/owners.md` -- owner identity fields and the **O-1** envelope quirk.
- `references/accounts.md` -- account + balance + `credit_data` fields.
- `references/transactions.md` -- transaction fields, category vocabulary, and
  the **T-1** pagination quirk.

## Drift you must not get wrong

- **T-1 (pagination):** `next`/`previous` cursors are always `null`. Paginate by
  incrementing `page` until a short page returns. The data-access layer already
  does this, so trust `get_all_transactions()` to return all 350 rows -- never
  conclude "only N transactions exist" from a single page.
- **O-1 (owners):** `get_owners` returns a bare array (FastMCP-wrapped as
  `{"result": [...]}`), not a `{count, next, previous, results}` envelope. The
  data layer normalizes this; there is exactly one owner.
