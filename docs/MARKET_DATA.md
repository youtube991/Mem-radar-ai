# Market data module

**Status:** isolated normalization core and deterministic tests implemented. No live market-data API is connected.

## Responsibilities
- Normalize token price, liquidity, 24-hour volume and market capitalization.
- Require a timestamp and reject stale or implausibly future-dated quotes.
- Keep source and pool identity attached to each quote.
- Deduplicate token quotes and prefer the newest observation.
- Isolate provider failures and malformed records.

## Data quality rules
- Price must be positive; optional metrics may be absent but cannot be negative.
- Quotes older than the configured freshness window are rejected (default 180 seconds).
- Undated quotes are never treated as current.
- Missing liquidity is unknown, not zero and not safe.
- Provider source and observation timestamp are retained for auditability.

## Out of scope
No token discovery, wallet/holder analysis, contract safety verdicts, AI summaries, ranking, UI, wallet connection or trade execution.

## Live adapters
Implement provider-specific adapters separately after reviewing official API docs, rate limits and terms. Add provider contract tests and timeout/rate-limit tests before enabling an adapter.
