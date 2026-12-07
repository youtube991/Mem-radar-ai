# Read-only provider adapters

## Included adapters
- GeckoTerminal: per-network new pools endpoint, with base-token identity joined from included resources.
- Jupiter: Solana Token API recent endpoint; provides recent tokens and available market/audit fields.
- Four.meme: public token search route for BNB Chain; POST transport is intentionally injected and must be configured by the backend.

## Important limitations
- These adapters have deterministic offline tests; they have not yet been validated against live endpoints in the deployed environment.
- GeckoTerminal public API is beta and rate-limited; responses are cached and provider limits may change.
- Jupiter keyless access is rate-limited; production API key must be stored server-side.
- Four.meme request/response schema should be revalidated against the current official API contract before production enablement.
- Pump.fun's currently documented Developer API is keyed and read-only but its published route families focus on profiles, social data, leaderboards, and public wallet positions; it does not document a public new-token discovery endpoint. Use GeckoTerminal pool discovery for tokens that have reached a tracked pool, and add a separate chain-event indexer for earlier bonding-curve launches rather than relying on undocumented private endpoints.

No adapter has a wallet, signer, trading or transaction method.
