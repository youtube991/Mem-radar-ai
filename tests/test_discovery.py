from meme_radar.modules.discovery import (\n    DiscoveryConfig,\n    FixtureProvider,\n    discover,\n    normalize_record,\n)


def test_normalize_accepts_common_address_field_names():
    candidate = normalize_record({"chain": "Solana", "token_address": "AbC", "symbol": "DOG"}, "fixture")
    assert candidate.chain == "solana"
    assert candidate.address == "AbC"
    assert candidate.source == "fixture"


def test_normalize_rejects_missing_identity():
    try:
        normalize_record({"symbol": "DOG"}, "fixture")
    except ValueError as exc:
        assert "chain and address" in str(exc)
    else:
        raise AssertionError("invalid record was accepted")


def test_discovery_deduplicates_case_insensitive_addresses():
    provider = FixtureProvider("p1", [
        {"chain": "solana", "address": "AbC", "symbol": "DOG"},
        {"chain": "solana", "address": "abc", "symbol": "DOG2"},
    ])
    result = discover([provider])
    assert result.ok is True
    assert len(result.items) == 1


def test_failed_provider_does_not_block_healthy_provider():
    broken = FixtureProvider("broken", [], fail=True)
    healthy = FixtureProvider("healthy", [{"chain": "base", "address": "0x123"}])
    result = discover([broken, healthy])
    assert len(result.items) == 1
    assert len(result.errors) == 1


def test_unsupported_chains_are_skipped():
    provider = FixtureProvider("fixture", [{"chain": "unknown", "address": "x"}])
    result = discover([provider], DiscoveryConfig(allowed_chains=frozenset({"solana"})))
    assert result.items == ()
    assert any("unsupported chain" in warning for warning in result.warnings)
