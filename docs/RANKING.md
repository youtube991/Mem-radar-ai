# Ranking module

**Status:** isolated deterministic scoring core; no live data ingestion is connected.

## Score factors
- Liquidity depth: 20%
- 24-hour volume relative to liquidity: 20%
- One-hour buy pressure: 15%
- Early-stage age: 10%
- Security risk: 25%
- Market-data freshness: 10%

## Hard exclusions
- Liquidity below USD 5,000.
- Market quote older than five minutes.
- Security risk score of 70 or higher.
- Critical/high security verdict.

Candidates with missing required inputs are marked insufficient-data. The ranker returns at most five candidates and never pads the list with weak candidates. Scores are heuristic prioritization signals, not forecasts or guarantees.

## Safety
This module only ranks supplied data. It has no wallet, exchange order, buy, sell, or transaction capability.
