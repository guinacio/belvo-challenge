# Owners (`get_owners`)

Returns the account owner(s) for the linked user. This synthetic dataset has
**exactly one owner** (Beatriz Martins de Souza, CPF `12345678900`).

## Fields

| Field | Type | Meaning |
|---|---|---|
| `id` | string (UUID) | Owner identifier |
| `link` | string (UUID) | Belvo link the owner belongs to |
| `display_name` | string | Full display name, e.g. "Beatriz Martins de Souza" |
| `first_name` / `last_name` / `second_last_name` | string | Legacy split name parts |
| `email` | string | Single contact email (scalar, not an array) |
| `phone_number` | string | Single contact phone (scalar) |
| `address` | string | Single free-text address (scalar) |
| `document_id` | object `{type, number}` | Identity document, e.g. `{ "CPF", "12345678900" }` |
| `institution` | object `{name, type}` | Institution embedded on the owner (non-canonical) |
| `internal_identification`, `collected_at`, `created_at` | string | Bookkeeping metadata |

## Quirks / drift

- **O-1 (High):** Not paginated. Real Belvo `GET /api/owners/` returns a
  `{count, next, previous, results}` envelope; this MCP returns a **bare array**
  (FastMCP wraps it as `{"result": [...]}`). The data layer normalizes both
  shapes via `get_owner()`, which returns the single `Owner`.
- **O-2/O-3:** Uses the legacy name shape (`first_name`/`last_name`) and omits
  ~14 Brazil-OFDA fields (`social_name`, `birth_date`, `gender`,
  `financial_profile`, the `emails[]`/`phone_numbers[]`/`addresses[]` arrays,
  etc.). Don't promise data that isn't here.
- **O-5:** `institution` is embedded on the owner; canonically institution lives
  on accounts. Harmless but non-standard.
