# Discovery module

**Status:** isolated core implemented; live provider adapters are not connected.

## Responsibilities
- Accept raw records from provider adapters.
- Normalize chain/address identity and basic metadata.
- Skip malformed and unsupported records with explicit warnings.
- Deduplicate by chain + case-insensitive address.
- Isolate provider failures so one provider does not stop others.

## Out of scope
- Price/liquidity calculations.
- Contract safety verdicts.
- Wallet analysis, AI summaries and ranking.
- Wallet connection, transaction signing or order execution.

## Provider adapter requirements
Each adapter must use bounded timeouts, rate-limit handling, response validation and provider-specific tests. Do not add live endpoints until the relevant provider documentation, terms and rate limits have been reviewed. FixtureProvider is for deterministic tests only.
