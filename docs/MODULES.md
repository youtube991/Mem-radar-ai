# Module boundaries and integration gates

Each module is an independently testable package/process with a narrow input/output contract. Provider-specific payloads must be normalized at the adapter boundary and must not leak into other modules.

| Module | Owns | Must not own |
|---|---|---|
| Discovery | New-token detection, deduplication | Scoring or UI |
| Market data | Price, volume, liquidity normalization | Security verdicts |
| Wallet intelligence | Holder/deployer observations | Trading decisions |
| Security | Contract/liquidity risk evidence | Candidate ranking |
| AI analysis | Evidence-grounded explanations | Fabricating missing data |
| Ranking | Transparent scoring and hard gates | Fetching provider data |
| API/UI | Presentation and orchestration | Provider-specific parsing |

## Required gates before integration
1. Unit tests pass in isolation.
2. Contract tests validate schema/version and required fields.
3. Timeouts, rate limits, malformed payloads and provider outages are tested.
4. Missing or stale data is represented explicitly, never silently treated as safe.
5. Regression tests pass for all previously integrated modules.
6. End-to-end tests run against deterministic fixtures before live providers are enabled.

## Failure isolation
Use adapters, bounded retries, timeouts, circuit breakers and per-module health status. A failed provider must not crash the dashboard or erase results from healthy providers. Keep the last-known-good build deployable and use separate branches/PRs for changes.
