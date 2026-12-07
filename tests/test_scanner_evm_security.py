from datetime import UTC, datetime

from meme_radar import scanner
from meme_radar.contracts import CONTRACT_VERSION, ModuleResult


def test_evm_scan_enriches_sellability_but_does_not_invent_lp_lock(monkeypatch):
    address = "0x" + "a" * 40

    def fake_honeypot(chain, token_address, pair=None):
        assert chain == "base"
        assert token_address == address
        return ModuleResult(
            "provider_honeypot_is",
            CONTRACT_VERSION,
            True,
            items=({
                "security_evidence": {
                    "honeypot": False,
                    "sell_enabled": True,
                    "sell_tax_pct": 1.0,
                    "lp_locked": None,
                },
                "security_evidence_sources": {
                    "sell_enabled": {"provider": "honeypot.is", "retrieved_at": datetime.now(UTC).isoformat()}
                },
                "honeypot_simulation_success": True,
            },),
        )

    monkeypatch.setattr(scanner, "fetch_honeypot_check", fake_honeypot)
    record = {
        "chain": "base",
        "address": address,
        "pool_address": "0x" + "b" * 40,
        "symbol": "TEST",
        "price_usd": 0.001,
        "liquidity_usd": 30000,
        "volume_24h_usd": 40000,
        "transactions_1h": {"buys": 80, "sells": 20},
        "pool_created_at": datetime.now(UTC).isoformat(),
        "observed_at": datetime.now(UTC).isoformat(),
        "security_evidence": {"evm_contract_flags": {"hidden_owner": True}},
    }
    data = scanner.scan_once({
        "fixture": lambda: ModuleResult(
            "fixture", CONTRACT_VERSION, True, items=(record,)
        )
    })
    candidate = data["watchlist"][0]
    assert candidate["security_evidence"]["sell_enabled"] is True
    assert candidate["security_evidence"]["lp_locked"] is None
    assert candidate["security_risk_score"] >= 25
    assert candidate["critical_security_passed"] is False
    assert data["qualified_count"] == 0
    assert data["providers"]["evm_honeypot"]["count"] == 1
