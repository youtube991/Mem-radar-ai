import pytest

from meme_radar.modules.security import analyze_security


def test_missing_evidence_is_unknown_not_safe():
    result = analyze_security({})
    item = result.items[0]
    assert item["verdict"] == "insufficient_data"
    assert item["risk_score"] is None
    assert item["evidence_coverage"] == 0


def test_honeypot_is_critical_risk():
    result = analyze_security({"honeypot": True, "sell_enabled": True})
    item = result.items[0]
    assert item["verdict"] == "critical_risk"
    assert item["risk_score"] == 100


def test_unlocked_liquidity_and_concentrated_holders_raise_risk():
    result = analyze_security({
        "honeypot": False,
        "sell_enabled": True,
        "mint_authority_present": False,
        "freeze_authority_present": False,
        "lp_locked": False,
        "top_holder_pct": 32,
    })
    item = result.items[0]
    assert item["risk_score"] >= 30
    assert item["verdict"] in {"elevated_risk", "high_risk"}


def test_missing_honeypot_sellability_or_lp_lock_blocks_clear_verdict():
    base = {
        "mint_authority_present": False,
        "freeze_authority_present": False,
        "top_holder_pct": 3,
        "deployer_pct": 1,
        "sell_tax_pct": 0,
    }
    for missing_key in ("honeypot", "sell_enabled", "lp_locked"):
        evidence = {**base, "honeypot": False, "sell_enabled": True, "lp_locked": True}
        evidence.pop(missing_key)
        item = analyze_security(evidence).items[0]
        assert item["verdict"] == "insufficient_data"
        assert item["critical_security_passed"] is False
        assert missing_key in item["missing_critical_checks"]


def test_unlocked_lp_fails_critical_security_gate():
    item = analyze_security({
        "honeypot": False, "sell_enabled": True, "lp_locked": False,
        "mint_authority_present": False, "freeze_authority_present": False,
        "top_holder_pct": 3, "deployer_pct": 1, "sell_tax_pct": 0,
    }).items[0]
    assert item["critical_security_passed"] is False
    assert item["lp_lock_evidence_passed"] is False
    assert item["verdict"] == "elevated_risk"


def test_all_clear_observed_checks_are_not_called_guaranteed_safe():
    result = analyze_security({
        "honeypot": False,
        "sell_enabled": True,
        "mint_authority_present": False,
        "freeze_authority_present": False,
        "lp_locked": True,
        "top_holder_pct": 3,
        "deployer_pct": 1,
        "sell_tax_pct": 0,
    })
    item = result.items[0]
    assert item["verdict"] == "no_major_flag_detected"
    assert "not proof of safety" in item["disclaimer"]


@pytest.mark.parametrize("value", [-1, 101])
def test_invalid_percentages_are_rejected(value):
    with pytest.raises(ValueError):
        analyze_security({"top_holder_pct": value})


def test_token_2022_unreviewed_extensions_fail_critical_gate():
    item = analyze_security({
        "honeypot": False,
        "sell_enabled": True,
        "lp_locked": True,
        "mint_authority_present": False,
        "freeze_authority_present": False,
        "top_holder_pct": 2,
        "deployer_pct": 1,
        "sell_tax_pct": 0,
        "token_program": "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
        "token_2022_extensions_reviewed": False,
    }).items[0]
    assert item["critical_security_passed"] is False
    assert "token_2022_extensions_reviewed" in item["failed_critical_checks"]


def test_token_2022_review_must_be_explicit_before_gate_can_pass():
    item = analyze_security({
        "honeypot": False,
        "sell_enabled": True,
        "lp_locked": True,
        "mint_authority_present": False,
        "freeze_authority_present": False,
        "top_holder_pct": 2,
        "deployer_pct": 1,
        "sell_tax_pct": 0,
        "token_program": "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
        "token_2022_extensions_reviewed": True,
    }).items[0]
    assert item["critical_security_passed"] is True
    assert item["total_checks"] == 9


def test_token_2022_missing_extension_review_is_not_assumed_safe():
    item = analyze_security({
        "honeypot": False,
        "sell_enabled": True,
        "lp_locked": True,
        "mint_authority_present": False,
        "freeze_authority_present": False,
        "top_holder_pct": 2,
        "deployer_pct": 1,
        "sell_tax_pct": 0,
        "token_program": "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
    }).items[0]
    assert item["critical_security_passed"] is False
    assert "token_2022_extensions_reviewed" in item["missing_critical_checks"]


def test_successful_read_only_sell_simulation_can_satisfy_honeypot_gate():
    item = analyze_security({
        "sell_enabled": True,
        "sell_simulation_success": True,
        "mint_authority_present": False,
        "freeze_authority_present": False,
        "lp_locked": True,
        "top_holder_pct": 2,
        "deployer_pct": 1,
        "sell_tax_pct": 0,
    }).items[0]
    assert item["critical_security_passed"] is True
    assert item["sell_simulation_success"] is True


def test_simulation_success_without_confirmed_token_balance_decrease_does_not_pass():
    item = analyze_security({
        "sell_enabled": None,
        "sell_simulation_success": None,
        "mint_authority_present": False,
        "freeze_authority_present": False,
        "lp_locked": True,
        "top_holder_pct": 2,
        "deployer_pct": 1,
        "sell_tax_pct": 0,
    }).items[0]
    assert item["critical_security_passed"] is False
    assert "sell_enabled" in item["missing_critical_checks"]


def test_solana_mint_inspection_is_a_required_critical_check():
    base = {
        "chain": "solana",
        "honeypot": False,
        "sell_enabled": True,
        "mint_authority_present": False,
        "freeze_authority_present": False,
        "lp_locked": True,
        "top_holder_pct": 2,
        "deployer_pct": 1,
        "sell_tax_pct": 0,
    }
    missing = analyze_security(base).items[0]
    assert missing["critical_security_passed"] is False
    assert "solana_mint_inspection_completed" in missing["missing_critical_checks"]

    inspected = analyze_security({
        **base,
        "solana_mint_inspection_completed": True,
    }).items[0]
    assert inspected["critical_security_passed"] is True
    assert inspected["total_checks"] == 9


def test_failed_solana_mint_inspection_blocks_even_when_other_checks_pass():
    item = analyze_security({
        "chain": "solana",
        "solana_mint_inspection_completed": False,
        "honeypot": False,
        "sell_enabled": True,
        "mint_authority_present": False,
        "freeze_authority_present": False,
        "lp_locked": True,
        "top_holder_pct": 2,
        "deployer_pct": 1,
        "sell_tax_pct": 0,
    }).items[0]
    assert item["critical_security_passed"] is False
    assert "solana_mint_inspection_completed" in item["failed_critical_checks"]


def test_evm_contract_control_flags_raise_security_risk():
    base = {
        "honeypot": False,
        "sell_enabled": True,
        "mint_authority_present": False,
        "freeze_authority_present": False,
        "lp_locked": True,
        "top_holder_pct": 2,
        "deployer_pct": 1,
        "sell_tax_pct": 0,
    }
    clear = analyze_security({**base, "evm_contract_flags": {
        "hidden_owner": False,
        "owner_change_balance": False,
        "selfdestruct": False,
        "external_call": False,
        "is_blacklisted": False,
        "transfer_pausable": False,
        "cannot_buy": False,
        "trading_cooldown": False,
        "anti_whale_modifiable": False,
        "slippage_modifiable": False,
        "is_proxy": False,
        "is_open_source": True,
    }}).items[0]
    risky = analyze_security({**base, "evm_contract_flags": {
        "hidden_owner": True,
        "owner_change_balance": True,
        "selfdestruct": True,
        "is_blacklisted": True,
        "transfer_pausable": True,
        "is_open_source": False,
    }}).items[0]
    assert risky["risk_score"] > clear["risk_score"]
    assert risky["verdict"] == "high_risk"
    assert any(f["key"] == "evm_hidden_owner" and f["status"] == "risk" for f in risky["findings"])


def test_evm_contract_flag_malformed_values_are_rejected():
    with pytest.raises(ValueError, match="evm_contract_flags.hidden_owner"):
        analyze_security({"evm_contract_flags": {"hidden_owner": "yes"}})
