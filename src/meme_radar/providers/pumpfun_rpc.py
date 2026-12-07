"""Pump.fun launch-event reader over Solana JSON-RPC (read-only, polling adapter)."""

from __future__ import annotations

import base64
import os
import struct
from datetime import UTC, datetime
from typing import Any, Callable

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult
from meme_radar.providers.http import post_json

PUMP_PROGRAM_ID = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
CREATE_EVENT_DISCRIMINATOR = bytes([27, 114, 169, 77, 222, 235, 99, 118])
DEFAULT_RPC_URL = "https://api.mainnet-beta.solana.com"
_MAX_EVENT_BYTES = 4096


class _BorshReader:
    def __init__(self, data: bytes):
        self.data = data
        self.offset = 0

    def take(self, size: int) -> bytes:
        if size < 0 or self.offset + size > len(self.data):
            raise ValueError("truncated Pump.fun CreateEvent")
        value = self.data[self.offset : self.offset + size]
        self.offset += size
        return value

    def u32(self) -> int:
        return struct.unpack("<I", self.take(4))[0]

    def u64(self) -> int:
        return struct.unpack("<Q", self.take(8))[0]

    def i64(self) -> int:
        return struct.unpack("<q", self.take(8))[0]

    def boolean(self) -> bool:
        value = self.take(1)[0]
        if value not in (0, 1):
            raise ValueError("invalid Borsh boolean")
        return bool(value)

    def string(self) -> str:
        size = self.u32()
        if size > 1024:
            raise ValueError("oversized Pump.fun event string")
        return self.take(size).decode("utf-8")

    def pubkey(self) -> str:
        return _base58_encode(self.take(32))


def _base58_encode(data: bytes) -> str:
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    zeros = len(data) - len(data.lstrip(b"\\x00"))
    number = int.from_bytes(data, "big")
    encoded = ""
    while number:
        number, remainder = divmod(number, 58)
        encoded = alphabet[remainder] + encoded
    return "1" * zeros + encoded


def parse_create_event(encoded: str) -> dict[str, Any] | None:
    """Decode the current official Pump IDL CreateEvent from a base64 log payload."""
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > _MAX_EVENT_BYTES or not raw.startswith(CREATE_EVENT_DISCRIMINATOR):
            return None
        reader = _BorshReader(raw[8:])
        event = {
            "name": reader.string(),
            "symbol": reader.string(),
            "metadata_uri": reader.string(),
            "address": reader.pubkey(),
            "bonding_curve": reader.pubkey(),
            "user": reader.pubkey(),
            "creator": reader.pubkey(),
            "created_timestamp": reader.i64(),
            "virtual_token_reserves": reader.u64(),
            "virtual_sol_reserves": reader.u64(),
            "real_token_reserves": reader.u64(),
            "token_total_supply": reader.u64(),
            "token_program": reader.pubkey(),
            "is_mayhem_mode": reader.boolean(),
            "is_cashback_enabled": reader.boolean(),
            "quote_mint": reader.pubkey(),
            "virtual_quote_reserves": reader.u64(),
            "creator_fee_bps": reader.u64(),
            "is_holder_reward": reader.boolean(),
            "depth": reader.take(1)[0],
        }
        if reader.offset != len(reader.data):
            return None
        if not event["address"] or not event["symbol"]:
            return None
        return event
    except (ValueError, UnicodeDecodeError, struct.error):
        return None


def _rpc(
    url: str,
    method: str,
    params: list[Any],
    transport: Callable[..., object],
) -> object:
    response = transport(
        url,
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        timeout=8.0,
    )
    if not isinstance(response, dict):
        raise TypeError("Solana RPC returned an invalid response")
    if response.get("error") is not None:
        raise RuntimeError("Solana RPC request failed")
    if "result" not in response:
        raise ValueError("Solana RPC response is missing result")
    return response["result"]


def fetch_recent_creations(
    rpc_url: str | None = None,
    limit: int = 5,
    transport: Callable[..., object] = post_json,
) -> ModuleResult:
    """Fetch a small recent signature window and decode Pump CreateEvent logs.

    This is a polling fallback, not a continuous stream. A public RPC is shared
    and rate-limited; production use should prefer a dedicated WebSocket/indexer.
    """
    if not 1 <= limit <= 20:
        raise ValueError("limit must be between 1 and 20")
    endpoint = rpc_url or os.getenv("SOLANA_RPC_URL")
    if not endpoint:
        return ModuleResult(
            module="provider_pumpfun_rpc",
            contract_version=CONTRACT_VERSION,
            ok=False,
            errors=("SOLANA_RPC_URL is not configured",),
        )
    signatures = _rpc(
        endpoint,
        "getSignaturesForAddress",
        [PUMP_PROGRAM_ID, {"limit": limit, "commitment": "confirmed"}],
        transport,
    )
    if not isinstance(signatures, list):
        raise TypeError("Solana RPC returned an invalid signature list")
    candidates: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    for item in signatures[:limit]:
        if not isinstance(item, dict) or not item.get("signature") or item.get("err") is not None:
            continue
        transaction = _rpc(
            endpoint,
            "getTransaction",
            [
                item["signature"],
                {
                    "encoding": "json",
                    "commitment": "confirmed",
                    "maxSupportedTransactionVersion": 0,
                },
            ],
            transport,
        )
        if not isinstance(transaction, dict):
            continue
        meta = transaction.get("meta") or {}
        if meta.get("err") is not None:
            continue
        logs = meta.get("logMessages") or []
        for line in logs:
            if not isinstance(line, str) or not line.startswith("Program data: "):
                continue
            event = parse_create_event(line.removeprefix("Program data: ").strip())
            if event is None:
                continue
            timestamp = event["created_timestamp"]
            try:
                created_at = datetime.fromtimestamp(timestamp, UTC).isoformat()
            except (OverflowError, OSError, ValueError):
                created_at = None
            candidates[event["address"]] = {
                "chain": "solana",
                "address": event["address"],
                "symbol": event["symbol"],
                "name": event["name"],
                "source": "pumpfun_solana_rpc",
                "creator": event["creator"],
                "bonding_curve": event["bonding_curve"],
                "metadata_uri": event["metadata_uri"],
                "pool_created_at": created_at,
                "created_timestamp": timestamp,
                "virtual_token_reserves": event["virtual_token_reserves"],
                "virtual_sol_reserves": event["virtual_sol_reserves"],
                "real_token_reserves": event["real_token_reserves"],
                "token_total_supply": event["token_total_supply"],
                "quote_mint": event["quote_mint"],
                "is_mayhem_mode": event["is_mayhem_mode"],
                "observed_at": datetime.now(UTC).isoformat(),
                "transaction_signature": item["signature"],
            }
    if not candidates:
        warnings.append("No Pump.fun CreateEvent was found in the recent RPC signature window.")
    return ModuleResult(
        module="provider_pumpfun_rpc",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=tuple(candidates.values()),
        warnings=tuple(warnings),
    )
