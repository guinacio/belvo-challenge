# Transactions (`list_transactions`)

Lists transactions across the user's accounts. This dataset has **350
transactions** (35 of them `INFLOW`). Sorted by `value_date` descending. Filters
combine with AND. Returns the `{count, next, previous, results}` envelope.

## Fields

| Field | Type | Meaning |
|---|---|---|
| `id` | string (UUID) | Transaction identifier (use for `supporting_transaction_ids`) |
| `account` | object | **Lean** account reference (`id, link, institution, category, type, name, currency, number, agency`) -- no balance/timestamps |
| `value_date` | string `YYYY-MM-DD` | Primary transaction date; prefer this |
| `accounting_date` | string `YYYY-MM-DD` | Posting date; fallback when `value_date` absent |
| `amount` | number > 0 | **Always positive**; direction is in `type` |
| `balance` | number\|null | Running account balance (null for card transactions) |
| `currency` | string | `BRL` |
| `description` | string | Free text, e.g. "VIVO FIBRA INTERNET" |
| `merchant` | object | `{name, logo, website}` (logo/website often null) |
| `category` | string | Top-level category (vocabulary below) |
| `subcategory` | string | Finer label, e.g. "Internet", "Rideshare", "Salary" |
| `type` | enum | **`INFLOW`** (money in) or **`OUTFLOW`** (money out) |
| `status` | enum | `PROCESSED`, `PENDING`, `UNCATEGORIZED` |
| `credit_card_data` | object\|null | Card-only: `{bill_name, bill_status, card_number, collected_at}` |
| `reference`, `observations` | string\|null | Non-standard / always null extras |

## Category vocabulary (observed)

`Food & Groceries`, `Transport`, `Bills & Utilities`, `Income`, `Transfers`
(and others). `Income` (`INFLOW`, subcategory `Salary`) is the salary signal.

## Filters

`account`, `value_date__gte`/`__lte`, `accounting_date__gte`/`__lte`,
`amount__gte`/`__lte`/`__gt`/`__lt`, `type`, `status`, `category`, `currency`,
`description__icontains`, `page`, `page_size` (1-500, default 100).

## Quirks / drift (critical)

- **T-1 (High):** `next`/`previous` cursors are **always `null`**, even when more
  pages exist. Page offset (`page=1`, `page=2`, ...) works. **Paginate by
  incrementing `page` until `len(results) < page_size`** -- a client that follows
  `next` stops after page 1 and silently misses ~348 rows. The data-access layer
  handles this; `get_all_transactions()` returns all 350.
- **T-2:** `subcategory` and `reference` are non-standard top-level fields
  (pass through via `extra="allow"`).
- **T-3:** The embedded `account` is a lean subset (no `balance`/`balance_type`);
  use `list_accounts` for full account data.
- **T-4:** `observations` is always `null`.
