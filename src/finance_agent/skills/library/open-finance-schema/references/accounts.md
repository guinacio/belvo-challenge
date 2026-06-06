# Accounts (`list_accounts`)

Lists the user's accounts. This dataset has **3 accounts**: an Itau checking
account, an Itau savings account, and a Nubank credit card. Filters combine with
AND. Returns the `{count, next, previous, results}` envelope (the data layer
unwraps `results`).

## Fields

| Field | Type | Meaning |
|---|---|---|
| `id` | string (UUID) | Account identifier |
| `link` | string (UUID) | Belvo link |
| `institution` | object `{name, type}` | e.g. `{ "itau_br_retail", "bank" }` |
| `category` | string | `CHECKING_ACCOUNT`, `SAVINGS_ACCOUNT`, `CREDIT_CARD`, `LOAN_ACCOUNT` |
| `balance_type` | enum | **`ASSET`** (checking/savings) or **`LIABILITY`** (credit card) |
| `type` | string | Institution label, e.g. "Conta corrente" |
| `name` | string | Display name, e.g. "Conta Corrente Itau" |
| `number` / `agency` | string | Account/agency identifiers (`agency` is null on cards) |
| `currency` | string | ISO-4217, `BRL` here |
| `balance` | object | `{ current, available, blocked, automatically_invested }` |
| `credit_data` | object\|null | Present only for `CREDIT_CARD` (see below) |

### `balance` sub-fields

- `current` -- the figure to use for balances and net worth.
- `available` -- spendable/available (for cards this is remaining credit).
- `blocked`, `automatically_invested` -- usually `0.0` here.

### `credit_data` (credit card only)

`credit_limit`, `cutting_date`, `next_payment_date`, `minimum_payment`,
`no_interest_payment`, `last_payment_date`, `last_period_balance`, `network`,
and `cards[]` (`{name, last_four_digits, network, type}`).

## Filters

`category`, `type`, `currency`, `balance__gte`, `balance__lte`, `page`,
`page_size` (1-500, default 100). No `link` filter (server is hard-scoped).

## Quirks / drift

- **Net worth:** a `LIABILITY` card balance is money **owed**; subtract it.
  `total_balance(accounts)` returns `{ASSET, LIABILITY, net}` with
  `net = ASSET - LIABILITY`.
- **A-1/A-2:** `subtype` and `check_digit` are omitted; `bank_product_id` is a
  non-standard extra field (passes through via `extra="allow"`).
- **A-3:** Brazil-OF "not applicable / deprecated" credit fields
  (`next_payment_date`, `no_interest_payment`, `interest_rate`,
  `last_payment_date`) carry synthetic values -- treat as illustrative.
- **A-5:** `page_size` max is 500 (Belvo's real cap is higher).
