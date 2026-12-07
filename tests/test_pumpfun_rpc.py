import base64
import struct

from meme_radar.providers.pumpfun_rpc import (
    CREATE_EVENT_DISCRIMINATOR,
    PUMP_PROGRAM_ID,
    fetch_recent_creations,
    parse_create_event,
)


def _borsh_string(value):
    raw = value.encode()
    return struct.pack("<I", len(raw)) + raw


def _pubkey(value=b"\x00" * 32):
    return value


def _create_event():
    payload = CREATE_EVENT_DISCRIMINATOR
    payload += _borsh_string("Meme Token")
    payload += _borsh_string("MEME")
    payload += _borsh_string("https://metadata.invalid/token.json")
    payload += _pubkey(b"\x01" * 32)  # mint
    payload += _pubkey(b"\x02" * 32)  # bonding curve
    payload += _pubkey(b"\x03" * 32)  # user
    payload += _pubkey(b"\x04" * 32)  # creator
    payload += struct.pack("<q", 1_796_000_000)
    payload += struct.pack("<QQQQ", 100, 200, 300, 400)
    payload += _pubkey(b"\x05" * 32)  # token program
    payload += b"\x00\x01"
    payload += _pubkey(b"\x06" * 32)  # quote mint
    payload += struct.pack("<QQ", 500, 250)
    payload += b"\x00\x01"
    return base64.b64encode(payload).decode()


def test_parse_current_pump_create_event_layout():
    event = parse_create_event(_create_event())
    assert event is not None
    assert event["name"] == "Meme Token"
    assert event["symbol"] == "MEME"
    assert event["address"]
    assert event["creator"]
    assert event["virtual_sol_reserves"] == 200
    assert event["is_cashback_enabled"] is True
    assert event["depth"] == 1


def test_parser_ignores_non_create_or_truncated_logs():
    assert parse_create_event(base64.b64encode(b"not a create event").decode()) is None
    assert parse_create_event(base64.b64encode(CREATE_EVENT_DISCRIMINATOR + b"\x00").decode()) is None


def test_rpc_adapter_extracts_create_events_without_live_network():
    encoded = _create_event()
    calls = []

    def transport(url, body, timeout):
        calls.append(body["method"])
        if body["method"] == "getSignaturesForAddress":
            assert body["params"][0] == PUMP_PROGRAM_ID
            return {"result": [{"signature": "sig1", "err": None}]}
        return {"result": {"meta": {
            "err": None,
            "logMessages": ["Program data: " + encoded],
        }}}

    result = fetch_recent_creations("https://rpc.example.invalid", transport=transport)
    assert result.ok
    assert len(result.items) == 1
    assert result.items[0]["source"] == "pumpfun_solana_rpc"
    assert calls == ["getSignaturesForAddress", "getTransaction"]


def test_rpc_adapter_uses_free_public_endpoint_when_not_configured(monkeypatch):
    monkeypatch.delenv("SOLANA_RPC_URL", raising=False)
    calls = []

    def transport(url, body, timeout):
        calls.append(url)
        if body["method"] == "getSignaturesForAddress":
            return {"result": []}
        raise AssertionError("no transaction expected for empty signature list")

    result = fetch_recent_creations(rpc_url="", transport=transport)
    assert result.ok
    assert calls == ["https://api.mainnet-beta.solana.com"]
