import base64

from meme_radar.providers.solana_token_risk import (
    TOKEN_2022_PROGRAM_ID,
    TOKEN_PROGRAM_ID,
    _account_bytes,
    inspect_solana_token,
)


def _account(data, owner=None):
    return {
        "owner": owner,
        "data": ["base64", base64.b64encode(data).decode()],
    }


def _pubkey(byte):
    return bytes([byte]) * 32


def _mint_data(mint_authority=True, freeze_authority=False, supply=1_000_000):
    return (
        (b"\x01\x00\x00\x00" + _pubkey(1) if mint_authority else b"\x00\x00\x00\x00" + b"\x00" * 32)
        + supply.to_bytes(8, "little") + b"\x06\x01"
        + (b"\x01\x00\x00\x00" + _pubkey(2) if freeze_authority else b"\x00\x00\x00\x00" + b"\x00" * 32)
    )


def _token_account(owner, amount):
    return _pubkey(9) + owner + amount.to_bytes(8, "little") + b"\x00" * 32


def test_reads_mint_authorities_and_aggregates_holders():
    calls = []

    def transport(url, body, timeout):
        method = body["method"]
        calls.append(method)
        if method == "getAccountInfo":
            return {"result": {"value": _account(_mint_data(), TOKEN_PROGRAM_ID)}}
        if method == "getTokenLargestAccounts":
            return {"result": {"value": [
                {"address": "acct1"}, {"address": "acct2"}, {"address": "acct3"},
            ]}}
        if method == "getMultipleAccounts":
            return {"result": {"value": [
                _account(_token_account(_pubkey(3), 200_000)),
                _account(_token_account(_pubkey(3), 100_000)),
                _account(_token_account(_pubkey(4), 50_000)),
            ]}}
        raise AssertionError(method)

    result = inspect_solana_token("mint-address", transport=transport)
    item = result.items[0]
    assert item["security_evidence"]["mint_authority_present"] is True
    assert item["security_evidence"]["freeze_authority_present"] is False
    assert item["top_holder_pct"] == 30.0
    assert item["top_20_holders_pct"] == 35.0
    assert item["security_evidence"]["honeypot"] is None
    assert item["token_2022_extension_report"] is None
    assert calls == ["getAccountInfo", "getTokenLargestAccounts", "getMultipleAccounts"]


def test_creator_share_is_unknown_without_creator_or_known_with_creator():
    def transport(url, body, timeout):
        method = body["method"]
        if method == "getAccountInfo":
            return {"result": {"value": _account(_mint_data(), TOKEN_PROGRAM_ID)}}
        if method == "getTokenLargestAccounts":
            return {"result": {"value": []}}
        if method == "getTokenAccountsByOwner":
            return {"result": {"value": [{
                "account": {"data": {"parsed": {"info": {
                    "tokenAmount": {"amount": "100000"},
                }}}},
            }]}}
        raise AssertionError(method)

    result = inspect_solana_token("mint-address", creator="creator", transport=transport)
    assert result.items[0]["deployer_pct"] == 10.0


def test_rejects_non_spl_mint_owner():
    def transport(url, body, timeout):
        return {"result": {"value": _account(_mint_data(), "not-token-program")}}

    try:
        inspect_solana_token("mint-address", transport=transport)
    except ValueError as exc:
        assert "SPL Token or Token-2022" in str(exc)
    else:
        raise AssertionError("non SPL mint was accepted")



def test_supports_token_2022_and_marks_undecoded_extensions_unknown():
    extension_mint = _mint_data() + b"\x00" * (165 - 82) + b"\x01" + b"\x01\x00\x6c\x00" + b"\x00" * 108
    def transport(url, body, timeout):
        method = body["method"]
        if method == "getAccountInfo":
            return {"result": {"value": _account(extension_mint, TOKEN_2022_PROGRAM_ID)}}
        if method == "getTokenLargestAccounts":
            return {"result": {"value": []}}
        raise AssertionError(method)

    result = inspect_solana_token("token-2022-mint", transport=transport)
    item = result.items[0]
    assert item["token_program"] == TOKEN_2022_PROGRAM_ID
    assert item["token_2022_extensions_present"] is True
    assert item["token_2022_extensions_reviewed"] is False
    assert item["token_2022_extension_report"]["unknown_extension_types"] == []
    assert any("Sensitive Token-2022 extensions require simulation" in warning for warning in result.warnings)


def test_supports_token_2022_mint_without_extension_tlv():
    base = _mint_data() + b"\x00" * (165 - 82) + b"\x01"
    def transport(url, body, timeout):
        method = body["method"]
        if method == "getAccountInfo":
            return {"result": {"value": _account(base, TOKEN_2022_PROGRAM_ID)}}
        if method == "getTokenLargestAccounts":
            return {"result": {"value": []}}
        raise AssertionError(method)

    item = inspect_solana_token("token-2022-mint", transport=transport).items[0]
    assert item["token_program"] == TOKEN_2022_PROGRAM_ID
    assert item["token_2022_extensions_present"] is False
    assert item["security_evidence"]["mint_authority_present"] is True


def test_malformed_rpc_account_data_returns_unknown_without_crashing():
    assert _account_bytes({"data": ["base64"]}) is None
    assert _account_bytes({"data": ["base64", None]}) is None
    assert _account_bytes({"data": ["base64", "%%%"]}) is None
