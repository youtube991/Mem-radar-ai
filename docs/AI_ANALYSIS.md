# AI analysis module

**Status:** provider-neutral AI explanation interface; no model API key or production model endpoint is configured.

The module sends only allowlisted token evidence to an injected server-side model client. It validates structured output and separates positive signals, risks, and unknowns. It rejects missing token identity and never sends unknown fields such as credentials.

The AI layer does not calculate guaranteed returns, label tokens safe, or create trading instructions. Numeric ranking remains a separate deterministic module so model prose cannot silently alter candidate ordering.

Production integration requires a selected model provider, server-side secret storage, request limits, structured-output validation, timeout/retry policy, and evaluation against a reviewed test set.

No wallet, transaction signing, buy/sell, or order execution capability.
