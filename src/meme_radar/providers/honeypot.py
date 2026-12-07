"""Read-only EVM sellability evidence adapter using Honeypot.is.

This adapter never signs, broadcasts, or creates transactions. Provider results are
third-party evidence, not a guarantee that a future sale will succeed.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from math import isfinite
from typing import Any

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult
from meme_radar.providers.http import get_json

BASE_URL = "https://api.honeypot.is/v2/IsHoneypot"
CHAIN_IDS = {"eth": "1", "ethereum": "1", "bsc": "56", "bnb": "56", "base": "8453"}


def _percent(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not isfinite(parsed) or parsed < 0 or parsed > 1:
        return None
    return parsed * 100


def fetch_honeypot_check(
    chain: str,
    address: str,
    pair: str | None = None,
    transport: Callable[..., object] = get_json,
) -> ModuleResult:
    """Fetch simulation evidence for supported EVM chains; unknowns remain null."""
    chain_id = CHAIN_IDS.get(str(chain).lower())
    if chain_id is None:
        raise ValueError("Honeypot.is supports only Ethereum, BSC and Base in this adapter")
    if not isinstance(address, str) or len(address) != 42 or not address.startswith("0x"):
        raise ValueError("token address must be a 20-byte EVM address")
    try:
        if not all(char in "0123456789abcdefABCDEF" for char in address[2:]):
            raise ValueError
    except ValueError as exc:
        raise ValueError("token address must be hexadecimal") from exc
    if pair is not None:
        if not isinstance(pair, str) or len(pair) != 42 or not pair.startswith("0x"):
            raise ValueError("pair address must be a 20-byte EVM address")
        try:
            if not all(char in "0123456789abcdefABCDEF" for char in pair[2:]):
                raise ValueError
        except ValueError as exc:
            raise ValueError("pair address must be hexadecimal") from exc

    params = {"address": address, "chainID": chain_id}
    if pair:
        params["pair"] = pair
    payload = transport(BASE_URL, params)
    if not isinstance(payload, dict):
        raise TypeError("unexpected Honeypot.is response")

    hp_result = payload.get("honeypotResult")
    hp_value = hp_result.get("isHoneypot") if isinstance(hp_result, dict) else None
    if hp_value is not None and type(hp_value) is not bool:
        raise ValueError("Honeypot.is returned an invalid honeypot flag")

    simulation_success = payload.get("simulationSuccess")
    if simulation_success is not None and type(simulation_success) is not bool:
        raise ValueError("Honeypot.is returned an invalid simulationSuccess flag")
    simulation = payload.get("simulationResult")
    sell_tax = _percent(simulation.get("sellTax")) if isinstance(simulation, dict) else None

    # A successful provider simulation plus an explicit honeypot result and
    # numeric sell-tax below 100% is required before sellability is marked true.
    sell_enabled = None
    if hp_value is True:
        sell_enabled = False
    elif simulation_success is True and hp_value is False and sell_tax is not None:
        sell_enabled = sell_tax < 100

    retrieved_at = datetime.now(UTC).isoformat()
    evidence = {
        "honeypot": hp_value,
        "sell_enabled": sell_enabled,
        "sell_tax_pct": sell_tax,
        "lp_locked": None,
    }
    sources = {
        key: {
            "provider": "honeypot.is",
            "retrieved_at": retrieved_at,
            "chain_id": chain_id,
            "pair_address": pair,
        }
        for key, value in evidence.items()
        if value is not None and key != "lp_locked"
    }
    return ModuleResult(
        module="provider_honeypot_is",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=({
            "chain": str(chain).lower(),
            "address": address,
            "security_evidence": evidence,
            "security_evidence_sources": sources,
            "honeypot_simulation_success": simulation_success,
            "honeypot_simulation_error": payload.get("simulationError"),
            "honeypot_provider_risk": (payload.get("summary") or {}).get("risk")
            if isinstance(payload.get("summary"), dict) else None,
            "honeypot_evidence_retrieved_at": retrieved_at,
            "lp_lock_evidence": None,
        },),
        warnings=() if sell_enabled is not None else (
            "Sellability was not confirmed by a complete successful provider simulation.",
        ),
    )
