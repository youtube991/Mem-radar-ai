"""Optional in-process Pump.fun WebSocket collector for the FastAPI service."""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import UTC, datetime
from urllib.parse import urlparse, urlunparse

from meme_radar.providers.pumpfun_stream import stream_pumpfun_creations
from meme_radar.storage.pumpfun_launch_store import PumpfunLaunchStore

logger = logging.getLogger(__name__)


def _websocket_url() -> str:
    configured = os.getenv("SOLANA_WS_URL")
    if configured:
        return configured
    http_url = os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")
    parsed = urlparse(http_url)
    scheme = "wss" if parsed.scheme == "https" else "ws"
    return urlunparse(parsed._replace(scheme=scheme))


async def run_collector(stop_event: asyncio.Event) -> None:
    """Collect new launch events while the app process is alive."""
    store = PumpfunLaunchStore()
    rpc_url = os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")

    def save_event(event: dict) -> None:
        event["observed_at"] = datetime.now(UTC).isoformat()
        timestamp = event.get("created_timestamp")
        if isinstance(timestamp, int):
            try:
                event["pool_created_at"] = datetime.fromtimestamp(timestamp, UTC).isoformat()
            except (OverflowError, OSError, ValueError):
                event["pool_created_at"] = None
        if store.record(event):
            logger.info("Observed Pump.fun launch %s (%s)", event.get("symbol"), event.get("address"))

    await stream_pumpfun_creations(
        _websocket_url(), rpc_url, save_event, stop_event,
        reconnect_delay=float(os.getenv("PUMPFUN_RECONNECT_SECONDS", "2")),
    )
