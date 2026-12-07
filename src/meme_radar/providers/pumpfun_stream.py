"""Continuous, read-only Pump.fun launch stream over Solana WebSocket logsSubscribe."""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlparse

from meme_radar.providers.pumpfun_rpc import (
    CREATE_EVENT_DISCRIMINATOR,
    PUMP_PROGRAM_ID,
    _rpc,
    parse_create_event,
)

ANCHOR_CPI_EVENT_TAG = bytes([228, 69, 165, 46, 51, 81, 177, 157])
_MAX_SEEN_SIGNATURES = 20_000


def _base58_decode(value: str) -> bytes:
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    lookup = {char: index for index, char in enumerate(alphabet)}
    number = 0
    for char in value:
        if char not in lookup:
            raise ValueError("invalid base58 instruction data")
        number = number * 58 + lookup[char]
    zeros = len(value) - len(value.lstrip("1"))
    body = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    return b"\\x00" * zeros + body


def _parse_instruction_event(encoded: str) -> dict[str, Any] | None:
    try:
        raw = _base58_decode(encoded)
    except ValueError:
        return None
    if raw.startswith(ANCHOR_CPI_EVENT_TAG):
        raw = raw[len(ANCHOR_CPI_EVENT_TAG):]
    if not raw.startswith(CREATE_EVENT_DISCRIMINATOR):
        return None
    return parse_create_event(base64.b64encode(raw).decode("ascii"))


def extract_create_events(transaction: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    """Read CreateEvent from ordinary program logs and Anchor self-CPI instructions."""
    meta = transaction.get("meta") or {}
    if meta.get("err") is not None:
        return ()
    found: dict[str, dict[str, Any]] = {}
    for line in meta.get("logMessages") or []:
        if isinstance(line, str) and line.startswith("Program data: "):
            event = parse_create_event(line.removeprefix("Program data: ").strip())
            if event:
                found[event["address"]] = event
    for group in meta.get("innerInstructions") or []:
        for instruction in group.get("instructions") or []:
            if not isinstance(instruction, dict):
                continue
            event = _parse_instruction_event(instruction.get("data", ""))
            if event:
                found[event["address"]] = event
    return tuple(found.values())


async def stream_pumpfun_creations(
    websocket_url: str,
    http_rpc_url: str,
    on_event: Callable[[dict[str, Any]], Any | Awaitable[Any]],
    stop_event: asyncio.Event,
    *,
    reconnect_delay: float = 2.0,
    transaction_fetcher: Callable[..., object] | None = None,
) -> None:
    """Run until stopped; reconnect after transient failures and dedupe signatures.

    Install the optional `stream` extra to provide the websockets package.
    Use a dedicated RPC/WebSocket endpoint for sustained production traffic.
    """
    parsed = urlparse(websocket_url)
    if parsed.scheme not in {"ws", "wss"} or not parsed.netloc:
        raise ValueError("websocket_url must be a ws:// or wss:// URL")
    if reconnect_delay < 0.1 or reconnect_delay > 60:
        raise ValueError("reconnect_delay must be between 0.1 and 60 seconds")
    try:
        import websockets
    except ImportError as exc:
        raise RuntimeError("Install Meme Radar AI with the [stream] extra") from exc

    seen: set[str] = set()
    while not stop_event.is_set():
        try:
            async with websockets.connect(
                websocket_url, ping_interval=20, ping_timeout=20, max_size=2_000_000
            ) as socket:
                await socket.send(json.dumps({
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "logsSubscribe",
                    "params": [{"mentions": [PUMP_PROGRAM_ID]}, {"commitment": "confirmed"}],
                }))
                acknowledgement = json.loads(await asyncio.wait_for(socket.recv(), timeout=15))
                if acknowledgement.get("error") or not isinstance(acknowledgement.get("result"), int):
                    raise RuntimeError("Solana WebSocket subscription was rejected")

                while not stop_event.is_set():
                    try:
                        raw_message = await asyncio.wait_for(socket.recv(), timeout=1.0)
                    except TimeoutError:
                        continue
                    message = json.loads(raw_message)
                    if message.get("method") != "logsNotification":
                        continue
                    value = (((message.get("params") or {}).get("result") or {}).get("value") or {})
                    signature = value.get("signature")
                    if not signature or value.get("err") is not None or signature in seen:
                        continue
                    seen.add(signature)
                    if len(seen) > _MAX_SEEN_SIGNATURES:
                        # Bounded memory; duplicate notifications after eviction are harmless.
                        seen = set(list(seen)[-_MAX_SEEN_SIGNATURES // 2:])

                    transaction_params = [signature, {
                        "encoding": "json",
                        "commitment": "confirmed",
                        "maxSupportedTransactionVersion": 0,
                    }]
                    if transaction_fetcher is None:
                        from meme_radar.providers.http import post_json

                        transaction = await asyncio.to_thread(
                            _rpc, http_rpc_url, "getTransaction", transaction_params, post_json
                        )
                    else:
                        transaction = await asyncio.to_thread(
                            transaction_fetcher, http_rpc_url, "getTransaction", transaction_params
                        )
                    if not isinstance(transaction, dict):
                        continue
                    for event in extract_create_events(transaction):
                        event["chain"] = "solana"
                        event["source"] = "pumpfun_solana_websocket"
                        event["transaction_signature"] = signature
                        outcome = on_event(event)
                        if asyncio.iscoroutine(outcome):
                            await outcome
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - reconnect loop intentionally isolates transient RPC errors
            if stop_event.is_set():
                break
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=reconnect_delay)
            except TimeoutError:
                pass
