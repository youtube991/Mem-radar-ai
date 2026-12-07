# Meme Radar AI release runbook

This project is still a draft. Applying the Render Blueprint and configuring secrets are operator actions; neither is performed by this repository change.

## 1. Free web service

1. Open the repository in Render and apply `render.yaml`.
2. Keep the service on the Free plan and auto-deploy disabled until the first validation is complete.
3. Set a `DASHBOARD_PASSWORD` of at least 16 characters and configure `DATABASE_URL` before exposing the app. `APP_ENV=production` deliberately returns HTTP 503 for protected routes until both authentication and durable Postgres storage are configured.
4. The Blueprint defaults `PUMPFUN_STREAM_ENABLED=false`. Enable it only after a reliable Solana RPC/WebSocket endpoint is configured.

Render Free web services sleep after 15 minutes without inbound traffic and their local filesystem is ephemeral. Do not rely on local SQLite for durable performance history on this host.

## 2. Durable database without a monthly server

Use a PostgreSQL provider with a free tier, such as Neon Free, and place its connection URL in Render as `DATABASE_URL`. The app selects PostgreSQL automatically when this variable is present; otherwise it falls back to local SQLite for development. Production dashboard and scan routes refuse to operate without `DATABASE_URL` so recommendation history is not silently stored on an ephemeral filesystem.

Install the optional driver with the Blueprint build command:

```bash
pip install -e ".[postgres]"
```

Free database tiers have quotas and scale-to-zero behavior. They are suitable for a low-cost prototype, not an uptime or backup guarantee. Export CSV backups periodically.

## 3. Optional provider credentials

Set these as Render environment variables, never in source code or chat:

| Variable | Purpose |
|---|---|
| `GOPLUS_ACCESS_TOKEN` | Optional GoPlus security evidence for Solana and supported EVM chains |
| `AI_API_KEY` | Optional OpenAI-compatible model API key |
| `AI_MODEL` | Model name used for explanations |
| `AI_BASE_URL` | Optional OpenAI-compatible API base URL |
| `SOLANA_RPC_URL` | Preferred Solana JSON-RPC endpoint |
| `SOLANA_WS_URL` | Optional Solana WebSocket endpoint |

Without GoPlus credentials, its provider is shown as disabled and its evidence remains unknown. Without AI credentials, deterministic ranking still works, but AI explanations remain disabled. AI does not control scores or candidate eligibility.

## 4. Hourly scans

After the app is deployed and protected by `DASHBOARD_PASSWORD`, add these GitHub Actions repository secrets:

- `MEME_RADAR_URL`: the deployed app base URL, without a trailing slash.
- `MEME_RADAR_PASSWORD`: the same value as Render's `DASHBOARD_PASSWORD`.

The hourly workflow skips safely while either secret is absent. Once configured, it calls only the authenticated read-only `/api/scan` endpoint.

## 5. Live release checks

1. Confirm `/api/health` returns `ready=true`, `status=ok`, `trading_enabled=false`, and the expected capability flags.
2. Open the dashboard and run one scan.
3. Review provider status, request latency, last-check time, and warnings.
4. Confirm missing security evidence leaves candidates unranked; do not relax the critical gate just to fill five slots.
5. Verify Jupiter sale simulation says `passed` only when a public holder's token balance decreases in RPC simulation.
6. Confirm the dashboard labels GoPlus LP status as provider-reported evidence for the largest reported pool only; it is not independent on-chain proof and does not cover secondary pools.
7. Confirm recommendation and performance CSV exports work.
8. Confirm an hourly scheduled run records due checkpoints in PostgreSQL.

No wallet, private key, transaction signing, order execution, or transfer is part of this application.
