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
- Pump.fun: an optional read-only Solana JSON-RPC adapter scans a small recent transaction window and decodes the official on-chain `CreateEvent` using the current public IDL. Configure `SOLANA_RPC_URL` server-side. The default public RPC is shared/rate-limited; this polling adapter is not a continuous launch stream and may miss launches between scans. A dedicated WebSocket/indexer is still needed for reliable near-real-time coverage. Pump.fun's official Developer API is free for approved organisations but currently documents social/profile/feed/leaderboard/position data rather than a token-launch stream.

Public endpoints have rate limits and schemas can change. Provider calls are isolated; a failed source does not stop other sources. Missing security evidence is not interpreted as safety and blocks ranking.

## Run locally
```bash
python -m pip install -e ".[dev]"
meme-radar
```
The web app listens on port 8000. The dashboard calls `/api/scan`; results are cached for 60 seconds. Each qualified scan recommendation is stored as an immutable SQLite snapshot. The history is available at `/api/recommendations` and can be exported from the dashboard as CSV (`/api/recommendations/export.csv`). Later scans append the first available observation in the 1h, 24h, 7d, or 30d elapsed-time window; `/api/performance` reports latest price-only returns, sample-based win rate, average and median return, and worst observed peak-to-trough drawdown. Missed checkpoint windows are not backfilled or mislabeled. Set `PERFORMANCE_DB_PATH` to choose the SQLite file path.

Optional AI explanations use an OpenAI-compatible Chat Completions endpoint. Configure `AI_API_KEY` and `AI_MODEL` in the server environment; optionally set `AI_BASE_URL` for a compatible provider (default: `https://api.openai.com/v1`). Without both required variables, scanning works without AI explanations and the dashboard reports the AI provider as not configured. The AI explanation never changes candidate ranking and receives only allowlisted public market/security evidence. Do not paste API keys into chat or commit them to the repository.

Set `DASHBOARD_PASSWORD` in the server environment before exposing the app publicly. HTTP Basic authentication protects the dashboard and scan endpoint when this variable is configured. Do not paste this secret into chat or commit it to the repository.

## Validation
Each module has deterministic offline tests. CI runs Ruff and pytest. A passing offline suite does not prove live provider availability or a successful production deployment.

## Production work still required
- Validate all providers against live responses and adjust rate limits.
- Add chain-specific contract simulation, honeypot and LP-lock evidence.
- Configure the optional server-side AI model provider and secret if AI explanations are desired.
- Connect durable production storage for recommendation snapshots and scheduled price checkpoints. SQLite on a free Render web service is ephemeral: download the CSV backup regularly; it is not a substitute for durable storage.
- Add authentication, operational monitoring and deployment.
