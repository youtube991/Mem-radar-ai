import asyncio
import base64
import struct

from meme_radar.providers.pumpfun_rpc import CREATE_EVENT_DISCRIMINATOR
from meme_radar.providers.pumpfun_stream import (
    ANCHOR_CPI_EVENT_TAG,
    _base58_decode,
    extract_create_events,
)


def _b58(data):
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    zeros = len(data) - len(data.lstrip(b"\\x00"))
    number = int.from_bytes(data, "big")
    result = ""
    while number:
        number, rem = divmod(number, 58)
        result = alphabet[rem] + result
    return "1" * zeros + result


def _event_data():
    def string(value):
        raw = value.encode()
        return struct.pack("<I", len(raw)) + raw

    key = lambda byte: bytes([byte]) * 32
    return (
        CREATE_EVENT_DISCRIMINATOR
        + string("Stream token") + string("LIVE") + string("https://example.invalid/m.json")
        + key(1) + key(2) + key(3) + key(4)
        + struct.pack("<qQQQQ", 1_796_000_000, 100, 200, 300, 400)
        + key(5) + b"\\x00\\x00" + key(6) + struct.pack("<QQ", 500, 250) + b"\\x00\\x01"
    )


def test_base58_decode_round_trip():
    raw = b"\\x00\\x00hello world"
    assert _base58_decode(_b58(raw)) == raw


def test_extract_create_event_from_anchor_self_cpi():
    payload = ANCHOR_CPI_EVENT_TAG + _event_data()
    tx = {"meta": {
        "err": None,
        "logMessages": [],
        "innerInstructions": [{
            "index": 0,
            "instructions": [{"programId": "pump", "data": _b58(payload)}],
        }],
    }}
    events = extract_create_events(tx)
    assert len(events) == 1
    assert events[0]["symbol"] == "LIVE"


def test_extract_create_event_from_program_data_log():
    tx = {"meta": {
        "err": None,
        "logMessages": ["Program data: " + base64.b64encode(_event_data()).decode()],
        "innerInstructions": [],
    }}
    events = extract_create_events(tx)
    assert len(events) == 1
    assert events[0]["name"] == "Stream token"


def test_failed_transactions_are_ignored():
    assert extract_create_events({"meta": {"err": {"InstructionError": [0, "failed"]}}}) == ()


def test_stream_requires_websocket_url():
    from meme_radar.providers.pumpfun_stream import stream_pumpfun_creations

    async def run():
        try:
            await stream_pumpfun_creations("https://not-ws.example", "https://rpc.example", lambda _: None, asyncio.Event())
        except ValueError as exc:
            assert "ws://" in str(exc)
        else:
            raise AssertionError("invalid WebSocket URL was accepted")

    asyncio.run(run())
