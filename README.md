# Meme Radar AI

A mobile-first, read-only meme-token discovery and risk-analysis platform.

## Core principles
- Independent programs/modules with explicit contracts.
- No automatic trading, wallet connection, or order execution.
- Evidence-backed scoring; never describe candidates as guaranteed.
- Show fewer than five candidates when the data does not meet quality gates.
- Preserve a known-good release; changes are developed and tested separately.

## Architecture
1. **Discovery** — finds newly launched tokens across supported chains and launchpads.
2. **Market data** — normalizes price, liquidity, volume, market cap and trade-flow data.
3. **Wallet intelligence** — analyzes holder concentration, deployer and large-wallet behavior.
4. **Security** — checks contract and liquidity risks using chain-specific evidence.
5. **AI analysis** — explains evidence and uncertainty; does not invent missing facts.
6. **Ranking** — applies transparent scoring and hard risk gates.
7. **API / UI** — presents results in a responsive dashboard.

Modules communicate through versioned schemas. Each module has its own tests and can be replaced independently.

## Development sequence
Build and test each module in isolation with fixtures first. Add provider integrations only after the contracts and failure behavior are tested. Integrate modules behind adapters, then run contract, regression, and end-to-end tests.

## Safety
This application is informational only. It does not buy, sell, sign transactions, or custody assets. Token markets are highly speculative. Scores are not investment guarantees.

## Status
Initial repository scaffold. No live data providers are connected yet.
