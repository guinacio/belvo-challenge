# Recurring-expense detection notes

Detail behind the `recurring_expenses` aggregation and how to read its output.

## How grouping works

- Only `OUTFLOW` transactions are considered (income/transfers excluded).
- The grouping key is the **merchant name** when present, otherwise a normalized
  description (lowercased, trimmed, with digits removed so per-charge invoice
  numbers do not split a group).
- A group qualifies as recurring only if it has charges in **>= 3 distinct
  calendar months** (`(year, month)` pairs). This filters out one-offs and
  short streaks.

## Output fields per group

| Field | Meaning |
|---|---|
| `description` | Human label (merchant name, else sample description) |
| `count` | Number of matching transactions |
| `months` | Distinct calendar months the charge appeared in |
| `avg_amount` | Mean charge amount (the "monthly cost" to report) |
| `total_amount` | Sum across all matching charges |
| `last_date` | Most recent charge date (`YYYY-MM-DD`) |

Results are sorted by `avg_amount` descending.

## Edge cases & interpretation tips

- **Variable bills** (e.g. utilities, telecom) recur monthly but with a swinging
  `avg_amount`; still report them, noting the amount varies.
- **High `count`, low `months`** usually means clustered discretionary spending
  (groceries, rideshare), not a subscription -- don't label it a subscription.
- **Merchant missing:** description-based keys can occasionally merge or split
  unexpectedly; mention this as a caveat if a group looks odd.
- The 3-month threshold means a brand-new subscription (1-2 months old) won't
  appear yet -- note this if the user expects something recent.

## Answer shape

- Put the top few recurring items in `figures` (label = merchant, value =
  `avg_amount`, currency BRL).
- Add a `caveat`: detection is cadence-based heuristic, not an authoritative list
  of contracts, and may miss brand-new subscriptions (< 3 months old).
