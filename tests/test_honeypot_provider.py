# isort: skip_file
import pytest

from meme_radar.providers.honeypot import fetch_honeypot_check


TOKEN = "0x" + "1" * 40
PAIR = "0x" + "2" * 40


def test_honeypot_adapter_maps_successful_sell_simulation_to_evidence():
    def fake(url, params=None):
        assert url.endswith("/v2/IsHoneypot")
        assert params == {"address": TOKEN, "chainID": "8453", "pair": PAIR}
        return {
            "simulationSuccess": True,
            "honeypotResult": {"isHoneypot": False},
            "simulationResult": {"sellTax": 0.025},
            "summary": {"risk": "low"},
        }

    item = fetch_honeypot_check("base", TOKEN, PAIR, fake).items[0]
    assert item["security_evidence"]["honeypot"] is False
    assert item["security_evidence"]["sell_enabled"] is True
    assert item["security_evidence"]["sell_tax_pct"] == 2.5
    assert item["security_evidence"]["lp_locked"] is None
    assert item["security_evidence_sources"]["sell_enabled"]["provider"] == "honeypot.is"


def test_honeypot_result_blocks_sellability():
    def fake(*_args, **_kwargs):
        return {
            "simulationSuccess": False,
            "honeypotResult": {"isHoneypot": True},
        }

    item = fetch_honeypot_check("bsc", TOKEN, transport=fake).items[0]
    assert item["security_evidence"]["honeypot"] is True
    assert item["security_evidence"]["sell_enabled"] is False


def test_failed_or_incomplete_simulation_keeps_sellability_unknown():
    def fake(*_args, **_kwargs):
        return {
            "simulationSuccess": False,
            "honeypotResult": {"isHoneypot": False},
            "simulationError": "simulation unavailable",
        }

    item = fetch_honeypot_check("eth", TOKEN, transport=fake).items[0]
    assert item["security_evidence"]["honeypot"] is False
    assert item["security_evidence"]["sell_enabled"] is None


@pytest.mark.parametrize("chain", ["solana", "polygon", "arbitrum"])
def test_unsupported_chain_is_rejected_without_network(chain):
    with pytest.raises(ValueError, match="supports only"):
        fetch_honeypot_check(chain, TOKEN, transport=lambda *_args, **_kwargs: None)


def test_invalid_address_is_rejected_without_network():
    with pytest.raises(ValueError, match="20-byte EVM"):
        fetch_honeypot_check("base", "not-an-address", transport=lambda *_args, **_kwargs: None)


def test_full_sell_tax_is_explicitly_not_sellable():
    def fake(*_args, **_kwargs):
        return {
            "simulationSuccess": True,
            "honeypotResult": {"isHoneypot": False},
            "simulationResult": {"sellTax": 1},
        }

    item = fetch_honeypot_check("eth", TOKEN, transport=fake).items[0]
    assert item["security_evidence"]["sell_tax_pct"] == 100
    assert item["security_evidence"]["sell_enabled"] is False
