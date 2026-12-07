from datetime import datetime, timezone

from meme_radar.contracts import CONTRACT_VERSION, Evidence, ModuleResult, TokenCandidate


def test_contract_version_is_explicit():
    assert CONTRACT_VERSION == "1.0"


def test_candidate_requires_chain_and_address():
    candidate = TokenCandidate(chain="solana", address="ExampleAddress")
    assert candidate.chain == "solana"
    assert candidate.address == "ExampleAddress"


def test_module_result_defaults_are_safe_and_empty():
    result = ModuleResult(module="discovery", contract_version=CONTRACT_VERSION, ok=True)
    assert result.items == ()
    assert result.errors == ()


def test_evidence_records_provenance():
    observed = datetime.now(timezone.utc)
    evidence = Evidence(key="liquidity_usd", value=12000, source="fixture", observed_at=observed)
    assert evidence.source == "fixture"
    assert evidence.observed_at == observed
