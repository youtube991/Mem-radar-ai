"""Expose previously observed Pump.fun launches as read-only discovery candidates."""

from __future__ import annotations

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult
from meme_radar.storage.pumpfun_launch_store import PumpfunLaunchStore


def fetch_stored_launches(limit: int = 500) -> ModuleResult:
    try:
        items = PumpfunLaunchStore().latest(limit)
    except (OSError, ValueError):
        return ModuleResult(
            module="provider_pumpfun_stream_store",
            contract_version=CONTRACT_VERSION,
            ok=False,
            errors=("Pump.fun launch history is unavailable",),
        )
    return ModuleResult(
        module="provider_pumpfun_stream_store",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=items,
    )
