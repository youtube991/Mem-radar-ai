from meme_radar.contracts import CONTRACT_VERSION, ModuleResult
from meme_radar.scanner import _security_snapshot, scan_once


def result(*items):
    return ModuleResult("fixture", CONTRACT_VERSION, True, items=tuple(items))


def test_scan_merges_sources_and_does_not_rank_incomplete_security_evidence():
    providers = {
        "pool": lambda: result({
            "chain": "solana",
            "address": "Mint1",
            "symbol": "MEME",
            "price_usd": "0.001",
            "liquidity_usd": "25000",
            "volume_24h_usd": "50000",
            "transactions_1h": {"buys": 90, "sells": 10},
            "pool_created_at": "2026-12-07T11:00:00+00:00",
            "observed_at": "2026-12-07T11:59:59+00:00",
            "source": "gecko",
        }),
        "token": lambda: result({
            "chain": "solana",
            "address": "mint1",
            "audit": {"mintAuthorityDisabled": True, "freezeAuthorityDisabled": True, "topHoldersPercentage": 10},
            "source": "jupiter",
        }),
    }
    data = scan_once(providers)
    assert data["discovered_count"] == 1
    assert data["watchlist"][0]["sources"] == ["gecko", "jupiter"]
    assert data["qualified_count"] == 0
    assert data["trading_enabled"] is False


def test_provider_failure_is_isolated():
    def broken():
        raise RuntimeError("offline")
    data = scan_once({"bad": broken, "good": lambda: result({"chain": "base", "address": "0x1"})})
    assert data["providers"]["bad"]["ok"] is False
    assert data["discovered_count"] == 1


def test_scan_rejects_unreasonable_limit():
    try:
        scan_once({}, limit_per_provider=0)
    except ValueError as exc:
        assert "limit_per_provider" in str(exc)
    else:
        raise AssertionError("invalid limit should fail")



def test_scanner_passes_token_2022_extension_review_into_security_analysis():
    evidence = _security_snapshot({
        "token_program": "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
        "token_2022_extensions_reviewed": False,
    })
    assert evidence["token_program"] == "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
    assert evidence["token_2022_extensions_reviewed"] is False


def test_scanner_passes_sell_simulation_success_into_security_analysis():
    evidence = _security_snapshot({
        "security_evidence": {
            "sell_enabled": True,
            "sell_simulation_success": True,
        }
    })
    assert evidence["sell_enabled"] is True
    assert evidence["sell_simulation_success"] is True


def test_missing_or_future_market_timestamp_is_not_treated_as_fresh():
    data = scan_once({
        "pool": lambda: result({
            "chain": "base",
            "address": "0xabc",
            "price_usd": 0.01,
            "liquidity_usd": 20000,
            "volume_24h_usd": 50000,
            "pool_created_at": "2099-01-01T00:00:00+00:00",
        })
    })
    candidate = data["watchlist"][0]
    assert candidate["quote_age_seconds"] > 300
    assert candidate["age_minutes"] is None


def test_provider_status_reports_latency_and_check_time():
    data = scan_once({"healthy": lambda: result({"chain": "base", "address": "0x123"})})
    status = data["providers"]["healthy"]
    assert status["status"] == "ok"
    assert status["latency_ms"] >= 0
    assert status["checked_at"]
    assert status["last_success_at"] == status["checked_at"]
