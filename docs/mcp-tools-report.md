# Belvo Open Finance MCP — Tools, Responses & Drift Report

> **Server:** `Belvo Open Finance (take-home)` v2.14.7
> **Endpoint:** `http://localhost:8000/mcp` (Streamable HTTP / SSE, FastMCP on uvicorn)
> **Protocol:** MCP `2025-06-18`
> **Auth:** `Authorization: Bearer belvo-demo-token`
> **Captured:** 2026-06-06
> **Server instructions:** *"Query a single synthetic Belvo user's financial data. Tools: get_owners, list_accounts, list_transactions. All list endpoints return Belvo-shaped paginated envelopes `{count, next, previous, results}`."*

This document records the three exposed MCP tools, real captured responses, and a field-by-field **drift analysis** comparing the MCP output against the official Belvo OpenAPI spec:

- Owners — https://developers.belvo.com/apis/belvoopenapispec/owners
- Accounts — https://developers.belvo.com/apis/belvoopenapispec/accounts
- Transactions — https://developers.belvo.com/apis/belvoopenapispec/transactions

---

## 0. Capability summary

| Capability | Advertised | Actual content |
|---|---|---|
| **Tools** | ✅ | **3** — `get_owners`, `list_accounts`, `list_transactions` |
| **Prompts** | ✅ (`listChanged`) | **0** — `prompts/list` → `[]` |
| **Resources** | ✅ (`listChanged`, `subscribe:false`) | **0** static, **0** templates |
| **Tasks** | ✅ | Async request handling (`list`, `cancel`; `tools/call`, `prompts/get`, `resources/read`). 0 in-flight. |

All real functionality lives in the 3 tools. The synthetic dataset describes a single user — **Beatriz Martins de Souza** (CPF `12345678900`), under link `aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa`, with 3 accounts (Itaú checking, Itaú savings, Nubank credit card) and 350 transactions (35 of them INFLOW).

---

## 1. `get_owners`

Returns the account owner(s) for the linked user. Mirrors Belvo's `GET /api/owners/`.

- **Input:** none (`{}`)
- **Output:** a **bare array** wrapped by FastMCP as `{ "result": [ ...owners ] }` (the dataset has exactly one owner).

### Captured response

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "link": "aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa",
    "internal_identification": "001",
    "collected_at": "2026-05-22T08:00:00Z",
    "created_at": "2025-11-22T09:00:00Z",
    "display_name": "Beatriz Martins de Souza",
    "first_name": "Beatriz",
    "last_name": "Martins",
    "second_last_name": "de Souza",
    "email": "beatriz.martins@example.com",
    "phone_number": "+5511987654321",
    "address": "Av Paulista 1000, Apto 1201, Bela Vista, Sao Paulo, SP, 01310-100",
    "document_id": { "type": "CPF", "number": "12345678900" },
    "institution": { "name": "itau_br_retail", "type": "bank" }
  }
]
```

### Drift vs. Belvo spec

| # | Severity | Codex check | Drift |
|---|----------|-------------|-------|
| O-1 | **High** | ✅ Live MCP + Belvo docs | **Not paginated.** Real `GET /api/owners/` returns a paginated envelope `{count, next, previous, results}`. The MCP tool returns a plain array (FastMCP-wrapped as `{result:[…]}`). Clients expecting `.results` will break. |
| O-2 | **Medium** | ✅ Live MCP + Belvo docs | **Schema shape is the legacy/generic owner, not Brazil OFDA.** MCP returns `first_name` / `last_name` / `second_last_name`. The current Brazil OFDA owners spec models the name via `display_name` + `social_name` and adds `birth_date`, `marital_status`, `gender`, `companies_id`, `is_local_resident`. |
| O-3 | **Medium** | ✅ Live MCP + Belvo docs | **Many spec fields omitted:** `social_name`, `birth_date`, `marital_status`(+`_additional_info`), `gender`, `companies_id`, `is_local_resident`, `additional_documents[]`, `nationalities[]`, `emails[]`, `addresses[]`, `phone_numbers[]`, `filiations[]`, `financial_profile`, `financial_relation`. |
| O-4 | **Low** | ✅ Live MCP + Belvo docs | MCP collapses contact info into scalar `email` / `phone_number` / `address` only; spec also exposes the structured array variants (`emails[]`, `phone_numbers[]`, `addresses[]`). |
| O-5 | **Low** | ✅ Live MCP + Belvo docs | `institution` is embedded on the owner object. In the spec the owner is institution-agnostic; institution lives on accounts. Harmless but non-canonical. |
| ✅ | — | ✅ Live MCP + Belvo docs | `document_id {type, number}`, `id`, `link`, `collected_at`, `created_at`, `internal_identification` match the spec. |

---

## 2. `list_accounts`

Lists accounts with Belvo-style filters. Returns the paginated envelope `{count, next, previous, results}`. Filters combine with **AND**.

### Input parameters

| Param | Type | Notes |
|---|---|---|
| `category` | string\|null | e.g. `CHECKING_ACCOUNT`, `SAVINGS_ACCOUNT`, `CREDIT_CARD`, `LOAN_ACCOUNT` |
| `type` | string\|null | Institution-designated type |
| `currency` | string\|null | ISO-4217 (e.g. `BRL`) |
| `balance__gte` | number\|null | current balance ≥ |
| `balance__lte` | number\|null | current balance ≤ |
| `page` | int ≥1 \|null | default 1 |
| `page_size` | int 1–500 \|null | default 100, **max 500** |

### Captured response (`page_size=5` → all 3 accounts; `count=3`, `next=null`)

```json
{
  "count": 3, "next": null, "previous": null,
  "results": [
    {
      "id": "22222222-2222-4222-8222-222222222222",
      "link": "aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa",
      "institution": { "name": "itau_br_retail", "type": "bank" },
      "collected_at": "2026-05-22T08:00:00Z",
      "created_at": "2025-11-22T09:00:00Z",
      "last_accessed_at": "2026-05-22T08:00:00Z",
      "category": "CHECKING_ACCOUNT",
      "balance_type": "ASSET",
      "type": "Conta corrente",
      "name": "Conta Corrente Itau",
      "number": "12345-6",
      "agency": "0001",
      "bank_product_id": "itau_cc_001",
      "internal_identification": "0001-12345-6",
      "public_identification_name": "AGENCY/ACCOUNT",
      "public_identification_value": "0001/12345-6",
      "currency": "BRL",
      "balance": { "current": 4582.37, "available": 4582.37, "blocked": 0.0, "automatically_invested": 0.0 },
      "credit_data": null
    },
    {
      "id": "33333333-3333-4333-8333-333333333333",
      "category": "SAVINGS_ACCOUNT", "balance_type": "ASSET",
      "type": "Poupanca", "name": "Poupanca Itau", "number": "12345-7", "agency": "0001",
      "bank_product_id": "itau_pp_001", "internal_identification": "0001-12345-7",
      "currency": "BRL",
      "balance": { "current": 12340.18, "available": 12340.18, "blocked": 0.0, "automatically_invested": 0.0 },
      "credit_data": null
    },
    {
      "id": "44444444-4444-4444-8444-444444444444",
      "institution": { "name": "nubank_br_retail", "type": "bank" },
      "category": "CREDIT_CARD", "balance_type": "LIABILITY",
      "type": "Cartao de credito", "name": "Nubank Mastercard",
      "number": "**** **** **** 4321", "agency": null,
      "bank_product_id": "nubank_cc_001", "internal_identification": "nubank-4321",
      "public_identification_name": "CARD_NUMBER", "public_identification_value": "**** 4321",
      "currency": "BRL",
      "balance": { "current": 1842.55, "available": 3157.45, "blocked": 0.0, "automatically_invested": 0.0 },
      "credit_data": {
        "collected_at": "2026-05-22T08:00:00Z",
        "credit_limit": 5000.0,
        "cutting_date": "2026-05-25",
        "next_payment_date": "2026-06-05",
        "minimum_payment": 184.26,
        "no_interest_payment": 1842.55,
        "interest_rate": null,
        "last_payment_date": "2026-05-05",
        "last_period_balance": 1638.4,
        "network": "MASTERCARD",
        "cards": [
          { "name": "Beatriz Martins de Souza", "last_four_digits": "4321", "network": "MASTERCARD", "type": "CREDIT" }
        ]
      }
    }
  ]
}
```

### Drift vs. Belvo spec

| # | Severity | Codex check | Drift |
|---|----------|-------------|-------|
| A-1 | **Medium** | ✅ Live MCP + Belvo docs | **`subtype` and `check_digit` omitted.** Both are part of the Belvo Account schema and absent from MCP output/outputSchema. |
| A-2 | **Medium** | ✅ Live MCP + Belvo docs | **`bank_product_id` is non-standard.** It does not appear in the Belvo Account spec; it looks dataset-specific. (`additionalProperties:true` lets it through.) |
| A-3 | **Medium** | ✅ Live MCP + Belvo docs | **Brazil-OF "not applicable / deprecated" credit fields are populated.** The spec flags `next_payment_date`, `no_interest_payment`, `interest_rate` as *Not applicable for Brazil OF*, and `last_payment_date` / `monthly_payment` as *deprecated*. MCP returns concrete values for `next_payment_date`, `no_interest_payment`, and `last_payment_date`. Treat as synthetic, not canonical Brazil-OF. |
| A-4 | **Low** | ✅ Live MCP + Belvo docs | **`credit_data` missing spec sub-fields:** `limits[]`, `network_additional_info`, `monthly_payment`. |
| A-5 | **Low** | ✅ Live MCP + Belvo docs | **`page_size` max is 500.** Belvo's real API allows larger pages (up to 1000). Lower ceiling here. |
| A-6 | **Low** | ✅ Live MCP + Belvo docs | **No `link` filter.** Belvo accepts/scopes by `link`; the MCP is hard-scoped to one synthetic link, so no `link` param exists. |
| A-7 | **Info** | Not testable: no loan accounts | `loan_data` and `overdraft` objects (spec, for `LOAN_ACCOUNT`/overdraft) are never present — the dataset has no loan accounts. Not testable. |
| ✅ | — | ✅ Live MCP + Belvo docs | Envelope, `institution{name,type}`, `balance{current,available,blocked,automatically_invested}`, `balance_type` (ASSET/LIABILITY), `category`, `currency`, `public_identification_*`, `cards[]`, `network` all match the spec. |

---

## 3. `list_transactions`

Lists transactions across the user's accounts with Belvo-style filters. Returns the paginated envelope. **Sorted by `value_date` descending** (confirmed). Filters combine with **AND**.

### Input parameters

| Param | Type | Notes |
|---|---|---|
| `account` | string(UUID)\|null | scope to one account |
| `value_date__gte` / `value_date__lte` | date\|null | `YYYY-MM-DD` |
| `accounting_date__gte` / `accounting_date__lte` | date\|null | `YYYY-MM-DD` |
| `amount__gte` / `amount__lte` / `amount__gt` / `amount__lt` | number\|null | amount comparisons |
| `type` | `INFLOW`\|`OUTFLOW`\|null | |
| `status` | `PROCESSED`\|`PENDING`\|`UNCATEGORIZED`\|null | |
| `category` | string\|null | e.g. `Food & Groceries`, `Transport`, `Bills & Utilities`, `Income`, `Transfers` |
| `currency` | string\|null | ISO-4217 |
| `description__icontains` | string\|null | case-insensitive substring |
| `page` | int ≥1 \|null | default 1 |
| `page_size` | int 1–500 \|null | default 100, max 500 |

### Captured response — OUTFLOW (checking + credit card) and INFLOW (salary)

```json
{
  "count": 350, "next": null, "previous": null,
  "results": [
    {
      "id": "5cb5e69c-5dc7-43e6-a529-64ffc74cc890",
      "internal_identification": "itau-3436297208",
      "account": {
        "id": "22222222-2222-4222-8222-222222222222",
        "link": "aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa",
        "institution": { "name": "itau_br_retail", "type": "bank" },
        "category": "CHECKING_ACCOUNT", "type": "Conta corrente",
        "name": "Conta Corrente Itau", "currency": "BRL", "number": "12345-6", "agency": "0001"
      },
      "collected_at": "2026-05-22T08:00:00Z",
      "created_at": "2026-05-22T08:00:00Z",
      "value_date": "2026-05-22",
      "accounting_date": "2026-05-22",
      "amount": 129.9,
      "balance": 4616.96,
      "currency": "BRL",
      "description": "VIVO FIBRA INTERNET",
      "observations": null,
      "merchant": { "name": "Vivo", "logo": null, "website": null },
      "category": "Bills & Utilities",
      "subcategory": "Internet",
      "reference": "270102587051",
      "type": "OUTFLOW",
      "status": "PROCESSED",
      "credit_card_data": null
    },
    {
      "id": "57eb89b1-d65e-49dd-a62d-2d06cf9b8558",
      "account": { "id": "44444444-4444-4444-8444-444444444444", "category": "CREDIT_CARD", "...": "..." },
      "value_date": "2026-05-22", "amount": 30.27, "balance": null,
      "description": "99POP VIAGEM", "merchant": { "name": "99", "logo": null, "website": null },
      "category": "Transport", "subcategory": "Rideshare",
      "type": "OUTFLOW", "status": "PROCESSED",
      "credit_card_data": { "collected_at": "2026-05-22T08:00:00Z", "bill_name": "2026-05", "bill_status": "OPEN", "card_number": "**** 4321" }
    },
    {
      "id": "8d5288f1-142c-4fe8-a0e7-a113ec1b8ca1",
      "account": { "id": "22222222-2222-4222-8222-222222222222", "category": "CHECKING_ACCOUNT", "...": "..." },
      "value_date": "2026-05-05", "amount": 8431.21, "balance": 6420.1,
      "description": "PIX RECEBIDO - EMPRESA XYZ SA - SALARIO",
      "merchant": { "name": "Empresa XYZ SA", "logo": null, "website": null },
      "category": "Income", "subcategory": "Salary",
      "type": "INFLOW", "status": "PROCESSED", "credit_card_data": null
    }
  ]
}
```

### Drift vs. Belvo spec

| # | Severity | Codex check | Drift |
|---|----------|-------------|-------|
| T-1 | **High** | ✅ Live MCP + Belvo docs | **`next` / `previous` are always `null`, even when more pages exist.** With `count=350` and `page_size=2/3`, `next` is still `null`. Page *offset itself works* (`page=1` vs `page=2` return different rows), but a client iterating via the `next` cursor (the canonical Belvo pattern) would stop after page 1 and silently miss the other ~348 rows. **Must paginate by incrementing `page` until `len(results) < page_size`, not by following `next`.** |
| T-2 | **Medium** | ✅ Live MCP + Belvo docs | **`subcategory` and `reference` are non-standard top-level fields.** Belvo expresses category granularity differently (and historically nests categorization under `category`). `additionalProperties:true` lets them through. |
| T-3 | **Low** | ✅ Live MCP + Belvo docs | **Lean embedded `account` differs from the spec's full account object.** MCP embeds a reduced reference (`id, link, institution, category, type, name, currency, number, agency`) — no `balance`, `balance_type`, `subtype`, `check_digit`, timestamps. This is a reasonable trim but not the full Belvo account shape. |
| T-4 | **Low** | ✅ Live MCP + Belvo docs | **`observations` always `null`** in the dataset (field present, never populated). |
| T-5 | **Low** | ✅ Live MCP + Belvo docs | `page_size` max 500 (vs Belvo up to 1000); no `link` filter — same as accounts (A-5/A-6). |
| ✅ | — | ✅ Live MCP + Belvo docs | `amount` is **always positive** with direction given by `type` (INFLOW/OUTFLOW) ✓ spec-correct. `merchant{name,logo,website}`, `credit_card_data{bill_name,bill_status,card_number,collected_at}`, `status` enum, `value_date`/`accounting_date` (`YYYY-MM-DD`), descending sort, and the envelope all match the spec. `balance` is `null` for credit-card transactions (expected). |

---

## 4. Pagination behaviour (verified)

| Test | Result |
|---|---|
| `list_transactions page=1 page_size=2` | rows #1–2 (VIVO, 99POP), `count=350`, `next=null` |
| `list_transactions page=2 page_size=2` | rows #3–4 (METRO, OUTBACK), `count=350`, `next=null` |
| **Conclusion** | Offset paging by `page` **works**; `next`/`previous` cursors are **never populated** (drift T-1). |

**Correct client loop:**

```python
page = 1
while True:
    env = list_transactions(page=page, page_size=500)
    yield from env["results"]
    if len(env["results"]) < 500:   # do NOT rely on env["next"]
        break
    page += 1
```

---

## 5. Error & validation behaviour

| Test | Codex check | Behaviour |
|---|-------------|---|
| `page_size=999` (over max) | ✅ Live MCP | `isError:true`, text: *"1 validation error … page_size — Input should be less than or equal to 500"* (Pydantic v2 message). |
| `category="NONEXISTENT"` | ✅ Live MCP | **No error** — returns empty envelope `{count:0, next:null, previous:null, results:[]}`. |

**Drift (E-1, Low; Codex check: ✅ Live MCP):** Errors surface as **MCP tool errors with raw Pydantic validation text**, not as Belvo's HTTP error envelope (`{detail, code, request_id}` with a 4xx status). Input validation is stricter/earlier (rejected at the tool boundary) than Belvo's API-level 400s.

---

## 6. Drift summary (prioritised)

| ID | Tool | Severity | Codex check | One-liner |
|----|------|----------|-------------|-----------|
| **T-1** | transactions | **High** | ✅ Live MCP | `next`/`previous` always null — page by incrementing `page`, not by cursor |
| **O-1** | owners | **High** | ✅ Live MCP + Belvo docs | Owners returns a bare array, not a `{count,next,previous,results}` envelope |
| O-2 | owners | Medium | ✅ Live MCP + Belvo docs | Legacy name shape (`first_name`/`last_name`), not Brazil-OFDA `display_name`/`social_name` |
| O-3 | owners | Medium | ✅ Live MCP + Belvo docs | ~14 spec owner fields omitted (birth_date, gender, financial_profile, arrays, …) |
| A-1 | accounts | Medium | ✅ Live MCP + Belvo docs | `subtype`, `check_digit` omitted |
| A-2 | accounts | Medium | ✅ Live MCP + Belvo docs | `bank_product_id` is non-standard (not in spec) |
| A-3 | accounts | Medium | ✅ Live MCP + Belvo docs | Brazil-OF N/A & deprecated credit fields populated with synthetic values |
| T-2 | transactions | Medium | ✅ Live MCP + Belvo docs | `subcategory`, `reference` non-standard top-level fields |
| A-4 | accounts | Low | ✅ Live MCP + Belvo docs | `credit_data` missing `limits[]`, `network_additional_info`, `monthly_payment` |
| T-3 | transactions | Low | ✅ Live MCP + Belvo docs | Embedded `account` is a lean subset of the full Account object |
| A-5/T-5 | accounts/tx | Low | ✅ Live MCP + Belvo docs | `page_size` capped at 500 (Belvo allows up to 1000) |
| A-6 | accounts/tx | Low | ✅ Live MCP + Belvo docs | No `link` filter (server hard-scoped to one synthetic link) |
| T-4 | transactions | Low | ✅ Live MCP + Belvo docs | `observations` always null |
| E-1 | all | Low | ✅ Live MCP | Errors are raw Pydantic text / MCP `isError`, not Belvo HTTP error envelope |
| O-5 | owners | Low | ✅ Live MCP + Belvo docs | `institution` embedded on the owner object |
| A-7/T-… | accounts | Info | Not testable: no loan accounts | `loan_data` / `overdraft` never present (no loan accounts in dataset) |

### Overall assessment
The MCP faithfully reproduces Belvo's **paginated envelope, filtering semantics (Django-style `__gte`/`__lte`/`icontains`), enums, the positive-`amount` + `type` convention, and the core nested objects** (institution, balance, merchant, credit_data, credit_card_data). The two drifts that can actually break a client are **T-1** (dead `next`/`previous` cursors) and **O-1** (owners not enveloped). The rest are field-level omissions/additions consistent with a trimmed synthetic dataset, mostly absorbed by `additionalProperties:true`.

---

## Appendix — Reproduction

```bash
# 1. initialize (capture mcp-session-id from response headers)
curl -i -X POST http://localhost:8000/mcp \
  -H "Authorization: Bearer belvo-demo-token" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"c","version":"1"}}}'

# 2. send initialized notification (reuse mcp-session-id + MCP-Protocol-Version: 2025-06-18 headers)
#    {"jsonrpc":"2.0","method":"notifications/initialized"}

# 3. call tools (same headers)
#    tools/list
#    tools/call  name=get_owners        arguments={}
#    tools/call  name=list_accounts     arguments={"page_size":5}
#    tools/call  name=list_transactions arguments={"page":1,"page_size":500}
```

Add to a Claude Code / MCP client config:

```bash
claude mcp add --transport http belvo http://localhost:8000/mcp \
  --header "Authorization: Bearer belvo-demo-token"
```


