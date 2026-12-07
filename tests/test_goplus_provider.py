# isort: skip_file
from meme_radar.providers.goplus import (
    fetch_evm_token_security,
    fetch_solana_token_security,
)


SOL_MINT = "So11111111111111111111111111111111111111112"
EVM_ADDRESS = "0x1111111111111111111111111111111111111111"


def test_solana_security_parses_authorities_and_known_unlocked_lp_share():
    def fake(url, params=None, timeout=8.0, headers=None):
        assert url.endswith("/solana/token_security")
        assert params == {"contract_addresses": SOL_MINT}
        assert headers == {"Authorization": "Bearer test-token"}
        return {
            "code": 1,
            "result": {
                SOL_MINT: {
                    "mintable": {"status": "0"},
                    "freezable": {"status": "0"},
                    "holders": [{"percent": "0.25"}],
                    "lp_holders": [{
                        "percent": "1",
                        "is_locked": "0",
                        "tag": "",
                    }],
                }
            },
        }

    item = fetch_solana_token_security(SOL_MINT, "test-token", fake).items[0]
    assert item["security_evidence"]["mint_authority_present"] is False
    assert item["security_evidence"]["freeze_authority_present"] is False
    assert item["security_evidence"]["top_holder_pct"] == 25
    assert item["security_evidence"]["lp_locked"] is False
    assert item["goplus_lp_unlocked_pct_reported"] == 100


def test_all_locked_top_lp_sample_is_not_promoted_to_verified_true():
    def fake(*_args, **_kwargs):
        return {
            "code": "1",
            "result": {
                SOL_MINT: {
                    "lp_holders": [{
                        "percent": "1",
                        "balance": "1000",
                        "is_locked": "1",
                        "locked_detail": [{"amount": "1000", "end_time": "4102444800"}],
                    }],
                }
            },
        }

    item = fetch_solana_token_security(SOL_MINT, "token", fake).items[0]
    assert item["security_evidence"]["lp_locked"] is None
    assert item["goplus_lp_locked_pct_reported"] == 100


def test_evm_security_maps_honeypot_sell_tax_and_unlocked_lp():
    def fake(url, params=None, timeout=8.0, headers=None):
        assert url.endswith("/token_security/8453")
        assert params == {"contract_addresses": EVM_ADDRESS.lower()}
        return {
            "code": "1",
            "result": {
                EVM_ADDRESS.lower(): {
                    "is_honeypot": "0",
                    "cannot_sell_all": "0",
                    "sell_tax": "0.02",
                    "lp_holders": [{
                        "percent": "1",
                        "is_locked": "0",
                    }],
                }
            },
        }

    item = fetch_evm_token_security("base", EVM_ADDRESS, "token", fake).items[0]
    assert item["security_evidence"]["honeypot"] is False
    assert item["security_evidence"]["sell_enabled"] is True
    assert item["security_evidence"]["sell_tax_pct"] == 2
    assert item["security_evidence"]["lp_locked"] is False


def test_evm_security_exposes_contract_control_flags_without_coercing_unknowns():
    def fake(*_args, **_kwargs):
        return {
            "code": "1",
            "result": {
                EVM_ADDRESS.lower(): {
                    "hidden_owner": "1",
                    "owner_change_balance": "0",
                    "selfdestruct": "1",
                    "external_call": "0",
                    "is_blacklisted": "1",
                    "transfer_pausable": "1",
                    "cannot_buy": "0",
                    "trading_cooldown": "1",
                    "anti_whale_modifiable": "0",
                    "slippage_modifiable": "0",
                    "is_proxy": "1",
                    "is_open_source": "0",
                }
            },
        }

    item = fetch_evm_token_security("base", EVM_ADDRESS, "token", fake).items[0]
    flags = item["security_evidence"]["evm_contract_flags"]
    assert flags["hidden_owner"] is True
    assert flags["owner_change_balance"] is False
    assert flags["selfdestruct"] is True
    assert flags["is_open_source"] is False


def test_provider_requires_token_and_rejects_unknown_chain():
    try:
        fetch_solana_token_security(SOL_MINT, access_token=" ")
    except ValueError as exc:
        assert "GOPLUS_ACCESS_TOKEN" in str(exc)
    else:
        raise AssertionError("missing GoPlus token was accepted")

    try:
        fetch_evm_token_security("polygon", EVM_ADDRESS, "token", lambda *_a, **_k: {})
    except ValueError as exc:
        assert "unsupported" in str(exc)
    else:
        raise AssertionError("unsupported chain was accepted")


def test_complete_primary_pool_lock_requires_full_holder_coverage_and_active_expiry():
    def fake(*_args, **_kwargs):
        return {
            "code": "1",
            "result": {
                SOL_MINT: {
                    "is_in_dex": "1",
                    "lp_holder_count": "1",
                    "lp_holders": [{
                        "percent": "1",
                        "balance": "1000",
                        "is_locked": "1",
                        "locked_detail": [{
                            "amount": "1000",
                            "end_time": "4102444800",
                        }],
                    }],
                }
            },
        }

    item = fetch_solana_token_security(SOL_MINT, "token", fake).items[0]
    assert item["security_evidence"]["lp_locked"] is True
    assert item["goplus_lp_lock_scope"] == "largest_main_pool_all_reported_holders_locked"


def test_partial_lp_lock_does_not_pass_as_fully_locked():
    def fake(*_args, **_kwargs):
        return {
            "code": "1",
            "result": {
                SOL_MINT: {
                    "is_in_dex": "1",
                    "lp_holder_count": "1",
                    "lp_holders": [{
                        "percent": "1",
                        "balance": "1000",
                        "is_locked": "1",
                        "locked_detail": [{
                            "amount": "500",
                            "end_time": "4102444800",
                        }],
                    }],
                }
            },
        }

    item = fetch_solana_token_security(SOL_MINT, "token", fake).items[0]
    assert item["security_evidence"]["lp_locked"] is False
    assert item["goplus_lp_unlocked_pct_reported"] == 50
