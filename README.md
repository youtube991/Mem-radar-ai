# Meme Radar AI

Meme Radar AI is a mobile-first, read-only meme-token discovery and research dashboard.

## Safety boundary
- No wallet connection, private-key storage, transaction signing, order placement, buy/sell, transfer, or custody.
- No automatic trading. Users make any external decisions themselves.
- There are no guaranteed picks. The app may return fewer than five candidates or none when evidence is incomplete.

## Modules
1. Discovery and token normalization.
2. Market-data normalization and freshness checks.
3. Holder concentration and deployer-share analysis.
4. Security risk analysis with explicit unknown states.
5. Evidence-constrained AI explanation interface.
6. Transparent weighted ranking with hard exclusions.
7. Immutable recommendation and follow-up price history.
8. Read-only provider adapters and mobile web dashboard.

## Data sources and limitations
- GeckoTerminal public new-pool API: Solana, BNB Chain, Base and Ethereum adapters.
- Jupiter Token API recent-token endpoint for Solana.
- Four.meme public token-list endpoint (schema and live access still require production verification).
- Solana Token-2022 mint extension decoder: transfer fees, frozen defaults, non-transferability, permanent delegate, transfer hook, pausable configuration and unsupported/new extension flags.
- RugCheck public summary: risk score and reported LP lock percentage; not treated as independent proof of a locked pool.
- Optional GoPlus Security adapter for Solana and EVM. It is activated only when `GOPLUS_ACCESS_TOKEN` is configured; the free plan is documented by GoPlus, but no credential is configured in this repository.
- Jupiter token-to-SOL quote and unsigned sell simulation using a public top-holder address plus Solana RPC `simulateTransaction`; no user wallet, private key, signature, or broadcast. A pass is scoped to the tested address and amount.
- Pump.fun: two read-only paths are implemented. The bounded JSON-RPC polling adapter is a fallback; the optional continuous `logsSubscribe` WebSocket collector follows the Pump program and decodes both `Program data` logs and Anchor self-CPI `CreateEvent` instructions. It deduplicates transaction signatures, reconnects after transient disconnects, and stores launch events in local SQLite. Enable it with `PUMPFUN_STREAM_ENABLED=true`; optionally set `SOLANA_RPC_URL` and `SOLANA_WS_URL`. The free public RPC is shared/rate-limited and has no production SLA. The collector runs inside the web process, so it is only active while that process is alive. The SQLite file is local/ephemeral on free hosting and does not synchronize across separate services. Use durable shared storage and a dedicated stream provider for production-grade continuous coverage.

Public endpoints have rate limits and schemas can change. Provider calls are isolated; a failed source does not stop other sources. Missing security evidence is not interpreted as safety and blocks ranking.

## Run locally
```bash
python -m pip install -e ".[dev]"
meme-radar
```
The web app listens on port 8000. The dashboard calls `/api/scan`; results are cached for 60 seconds. Each qualified scan recommendation is stored as an immutable SQLite snapshot. The history is available at `/api/recommendations` and can be exported from the dashboard as CSV (`/api/recommendations/export.csv`). Later scans append the first available observation in the 1h, 24h, 7d, or 30d elapsed-time window; `/api/performance` reports latest price-only returns, sample-based win rate, average and median return, and worst observed peak-to-trough drawdown. Missed checkpoint windows are not backfilled or mislabeled. Set `PERFORMANCE_DB_PATH` to choose the SQLite file path.

Optional AI explanations use an OpenAI-compatible Chat Completions endpoint. Configure `AI_API_KEY` and `AI_MODEL` in the server environment; optionally set `AI_BASE_URL` for a compatible provider (default: `https://api.openai.com/v1`). Without both required variables, scanning works without AI explanations and the dashboard reports the AI provider as not configured. The AI explanation never changes candidate ranking and receives only allowlisted public market/security evidence. Do not paste API keys into chat or commit them to the repository.

Set `DASHBOARD_PASSWORD` in the server environment before exposing the app publicly. HTTP Basic authentication protects the dashboard and scan endpoint when this variable is configured. Do not paste this secret into chat or commit it to the repository.

To enable the in-process Pump.fun WebSocket collector, set `PUMPFUN_STREAM_ENABLED=true`. The default WebSocket endpoint is derived from `SOLANA_RPC_URL` (or the free public Solana RPC); `SOLANA_WS_URL` can override it. Launch observations are stored at `PUMPFUN_LAUNCH_DB_PATH` (default `data/pumpfun_launches.sqlite3`). This collector is tied to the web process lifecycle and is not a guaranteed always-on service on free hosting. The scanner reads stored launch events on each scan. It samples at most three Solana tokens per scan for mint-authority and holder concentration evidence to limit shared public RPC usage. Honeypot, sell simulation, and LP-lock status remain unknown unless a separate trusted source supplies evidence.

## Validation
Each module has deterministic offline tests. CI runs Ruff and pytest. A passing offline suite does not prove live provider availability or a successful production deployment.

## Production work still required
- Validate all providers against live responses and adjust rate limits.
- Add independent sellability/honeypot simulation and LP-lock evidence providers; current Solana checks cover mint/freeze authorities and sampled top-holder concentration only.
- Configure the optional server-side AI model provider and secret if AI explanations are desired.
- Connect durable production storage for recommendation snapshots and scheduled price checkpoints. SQLite on a free Render web service is ephemeral: download the CSV backup regularly; it is not a substitute for durable storage.
- Add authentication, operational monitoring and deployment.

- Scan provider health includes request latency and last-success timestamps. Duplicate market quotes are merged by the newest valid timestamp; missing or future quote timestamps are treated as stale rather than fresh.

- Optional OpenAI-compatible AI explanations use `AI_API_KEY`, `AI_MODEL`, and optional `AI_BASE_URL`. AI only explains the deterministic ranking; it cannot alter scores or issue trade instructions. No API key is committed.

- Durable performance history supports optional PostgreSQL via `DATABASE_URL` and the `postgres` extra. SQLite remains the local fallback. A zero-cost Neon Free database is one possible host; its current quotas and scale-to-zero behavior still apply.

- Optional hourly checkpoint scheduler: after deployment, set GitHub Actions secrets `MEME_RADAR_URL` and `MEME_RADAR_PASSWORD`. The workflow skips safely while these are absent and calls only the read-only `/api/scan` endpoint when configured.

- `render.yaml` defines a separate Free-tier Frankfurt web service with auto-deploy disabled. It is a blueprint only; no Render service is created or deployed. Production mode refuses public access until `DASHBOARD_PASSWORD` is set.

- Performance checkpoints continue to query old recommendations by token address through DexScreener when they are no longer in the discovery watchlist; stale watchlist prices are not recorded. Actual elapsed time and a separate performance CSV are available.

- Deterministic ranking excludes tokens whose reported sell tax exceeds 10%, even if a single provider simulation reports a route as sellable. Non-finite prices and performance metrics are rejected rather than stored.
- Token-2022 extension discriminants are aligned with the current Solana Developer Docs enum; account-only extensions encountered in mint TLV data are explicitly flagged instead of treated as reviewed.

- Production routes fail closed unless both `DASHBOARD_PASSWORD` and durable `DATABASE_URL` are configured; SQLite remains for local development only.
