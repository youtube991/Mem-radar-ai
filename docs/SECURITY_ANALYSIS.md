# Security analysis module

**Status:** deterministic evidence analysis plus bounded read-only Solana and EVM provider adapters. It is not a contract audit.

## Inputs
The module accepts evidence for honeypot simulation, sell availability, mint/freeze authority, liquidity lock, largest-holder concentration, deployer share, sell tax, and Token-2022 extension review.

## Behavior
- Missing evidence is marked unknown, never assumed safe.
- A reported honeypot or disabled selling is a critical-risk result.
- Critical checks require an explicit negative honeypot result, explicit successful sellability evidence, and LP-lock evidence.
- Token-2022 mints additionally require extension review to be explicitly complete.
- Unknown, malformed, duplicate, or unrecognized Token-2022 TLV data fails closed.
- Risk score and evidence coverage are shown separately.
- Thresholds are explicit and configurable.

## Provider evidence
- Solana mint authority, freeze authority and sampled holder concentration are read from public RPC.
- Token-2022 mint extensions are decoded conservatively: transfer-fee schedules, default account state, non-transferability, permanent delegate, transfer hook, pausable configuration, and newer sensitive extension discriminants are surfaced.
- Jupiter Swap API v2 first provides a quote. When a public token-holder wallet is available, the app requests an unsigned sell transaction and runs Solana RPC `simulateTransaction` with `sigVerify=false` and `replaceRecentBlockhash=true`. It never signs or broadcasts the transaction. A confirmed decrease in that holder's token balance can establish sellability for that one route, holder and probe amount only; a failed or inconclusive simulation remains unknown.
- RugCheck summary contributes a normalized risk score and provider-reported LP lock percentage. That percentage is not promoted to verified `lp_locked=true`.
- Optional GoPlus security data (enabled only with `GOPLUS_ACCESS_TOKEN`) adds Solana Token-2022 risk fields, EVM honeypot/tax fields, and a top-10 LP-holder sample. A known unlocked LP share fails the LP check. A positive LP-lock result is allowed only when the provider reports all LP holders (10 or fewer), their percentages cover the whole largest pool, and each lock is active or burned; it is explicitly scoped to the largest reported pool, not every secondary pool.
- EVM Honeypot.is sell simulation is limited to Ethereum, BSC and Base.

## Limitations
A clean result means only that no major flag was detected in supplied evidence. It is not a guarantee. Transfer-hook execution, token-specific route failures, locker ownership and expiry, and provider freshness require deeper checks. A quote or third-party LP percentage cannot replace on-chain verification. Provider failures leave evidence unknown and candidates excluded.

## Safety boundary
No wallet connection, private-key storage, transaction signing, order execution, transfer, or funds access.

## Market-data integrity
- Duplicate token market quotes are selected by the newest timezone-aware provider observation timestamp, not by response completion order.
- Metadata-only responses cannot refresh the timestamp of an older price quote.
- Missing, malformed, naive, or materially future timestamps are treated as stale; stale market data is excluded from ranking.
- The dashboard exposes source-provider latency and last check time. This measures the app's request/response time, not the upstream exchange's internal update time.

## AI explanation boundary
- AI calls are disabled unless `AI_API_KEY` and `AI_MODEL` are configured; `AI_BASE_URL` optionally selects an OpenAI-compatible endpoint.
- The model receives an explicit allowlist of market and security evidence. Public holder wallet addresses, private-key-like fields, and other unapproved fields are not forwarded.
- The deterministic ranking is computed before AI explanations. AI output cannot change scores, eligibility, or ordering.
- AI responses are schema-validated and shown as explanations with a disclaimer; model errors do not hide the deterministic scan.

## Performance storage and scheduling
- Set `DATABASE_URL` to use PostgreSQL; install the optional dependency with `pip install -e ".[postgres]"`.
- Without `DATABASE_URL`, the app uses local SQLite. On ephemeral hosts, this history can be lost after restarts or deploys.
- Neon Free is an optional $0/month PostgreSQL option with published compute, storage and transfer quotas; compute scales to zero after inactivity. It is suitable for a low-cost prototype, not a production uptime/backup guarantee.
- Scheduled scans require a reachable deployed app and configured scheduler secrets. No database or Render service is provisioned by this repository change.

- Hourly GitHub Actions scheduling is optional and remains inactive until `MEME_RADAR_URL` and `MEME_RADAR_PASSWORD` secrets are configured. It invokes only the authenticated read-only scan endpoint.
- Performance observations use a fresh watchlist quote when available; otherwise, due historical recommendations are refreshed by token address via DexScreener. Missing or stale quotes are not recorded as valid observations.
- Checkpoint reports include the actual elapsed seconds so a late observation is not presented as an exact 1h/24h/7d/30d timestamp.
