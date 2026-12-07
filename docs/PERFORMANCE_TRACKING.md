# Recommendation performance tracking

**Status:** isolated tracking module and SQLite test store implemented; not integrated with live market feeds or the dashboard.

## What is recorded at recommendation time
- Immutable recommendation ID, chain, token contract address and symbol.
- Exact UTC recommendation timestamp.
- Reference price and the price band shown to the user.
- Price source and pool address used for the quote.
- Score, risk level and a complete JSON snapshot of the analysis evidence available at that moment.

The recommendation row is append-only. Later price checks are separate observation rows; they never rewrite the original recommendation.

## Follow-up observations
Default evaluation checkpoints: 1 hour, 24 hours, 7 days and 30 days. Also support manual refreshes. Each observation records UTC time, price, source, checkpoint, and when available liquidity, 24-hour volume and market capitalization.

Performance is calculated against the exact recommendation-time reference price:
return_pct = ((observed_price / recommended_price) - 1) * 100.

The report must show the original price band beside later prices, percentage change, elapsed time and data source. Missing observations are labelled missing, not interpreted as a loss or a win.

## Fair evaluation
- Keep every recommendation, including failed and delisted tokens; never silently remove losers.
- Distinguish price return from executable return. Fees, slippage, liquidity and inability to sell can materially change outcomes.
- Record stale/missing price data and pool migrations explicitly.
- Report win rate, median return, average return, worst drawdown and sample size by horizon; do not judge the model from a handful of picks.
- Use the same observation methodology for every recommendation and retain historical score/risk evidence.

## Storage and deployment gate
SQLite is used for isolated development and tests only. A deployed app must use durable managed storage or a correctly configured persistent disk before live recommendations are recorded. Do not rely on an ephemeral web-service filesystem for permanent history.

## No execution
This feature is an audit and evaluation ledger only. It never connects a wallet, signs transactions, or places orders.
