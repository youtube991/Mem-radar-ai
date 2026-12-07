# Security analysis module

**Status:** isolated deterministic analysis core; no live chain scanners or contract simulators connected.

## Inputs
The module accepts externally collected evidence for honeypot simulation, sell availability, mint/freeze authority, liquidity lock, largest-holder concentration, deployer share, and sell tax.

## Behavior
- Missing evidence is marked `unknown`, never assumed safe.
- A reported honeypot or disabled selling is a critical-risk result.
- Risk score and evidence coverage are shown separately.
- Thresholds are explicit and configurable.
- The module returns evidence findings, not a buy/sell recommendation.

## Limitations
A clean result means only that no major flag was detected in the supplied evidence. It is not a security audit or guarantee. Chain-specific scanners, reliable data provenance, simulation, and provider failure handling are required before production use.

## Safety boundary
No wallet connection, transaction signing, order execution, or funds access.
