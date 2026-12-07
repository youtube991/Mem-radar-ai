from datetime import UTC, datetime, timedelta

from meme_radar.modules.market_data import (
    FixtureMarketProvider,
    collect_quotes,
    normalize_quote,
)

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


def quote(**overrides):
    values = {
        "chain": "solana", "token_address": "TokenABC", "price_usd": "0.00012",
        "liquidity_usd": "24000", "volume_24h_usd": "55000",
        "market_cap_usd": "180000", "observed_at": NOW.isoformat(),
        "pool_address": "PoolABC",
    }
    values.update(overrides)
    return values


def test_normalizes_numeric_fields_and_timestamp():
    result = normalize_quote(quote(), "fixture", now=NOW)
    assert result.price_usd == 0.00012
    assert result.liquidity_usd == 24000
    assert result.observed_at == NOW


def test_rejects_stale_quote():
    stale = quote(observed_at=(NOW - timedelta(minutes=10)).isoformat())
    try:
        normalize_quote(stale, "fixture", now=NOW, max_age_seconds=60)
    except ValueError as exc:
        assert "stale" in str(exc)
    else:
        raise AssertionError("stale quote accepted")


def test_rejects_missing_timestamp_and_zero_price():
    for bad in (quote(observed_at=None), quote(price_usd=0)):
        try:
            normalize_quote(bad, "fixture", now=NOW)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid quote accepted")


def test_rejects_negative_optional_metrics():
    try:
        normalize_quote(quote(liquidity_usd=-10), "fixture", now=NOW)
    except ValueError as exc:
        assert "negative" in str(exc)
    else:
        raise AssertionError("negative liquidity accepted")


def test_uses_newest_quote_for_duplicate_token():
    older = quote(observed_at=(NOW - timedelta(seconds=30)).isoformat(), price_usd=0.1)
    newer = quote(observed_at=NOW.isoformat(), price_usd=0.2)
    result = collect_quotes(
        [FixtureMarketProvider("old", [older]), FixtureMarketProvider("new", [newer])],
        "solana", ["TokenABC"], now=NOW,
    )
    assert len(result.items) == 1
    assert result.items[0]["price_usd"] == 0.2
    assert result.items[0]["source"] == "new"


def test_provider_failure_does_not_hide_healthy_quotes():
    failed = FixtureMarketProvider("broken", [], fail=True)
    healthy = FixtureMarketProvider("healthy", [quote()])
    result = collect_quotes([failed, healthy], "solana", ["TokenABC"], now=NOW)
    assert len(result.items) == 1
    assert len(result.errors) == 1


def test_rejects_boolean_and_non_finite_quote_metrics():
    for value in (True, float("nan"), float("inf")):
        try:
            normalize_quote(quote(price_usd=value), "fixture", now=NOW)
        except (TypeError, ValueError):
            pass
        else:
            raise AssertionError("non-finite or boolean price accepted")
