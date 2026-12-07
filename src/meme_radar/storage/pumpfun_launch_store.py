"""Append-only local store for observed Pump.fun launch events."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class PumpfunLaunchStore:
    def __init__(self, path: str | None = None):
        self.path = path or os.getenv("PUMPFUN_LAUNCH_DB_PATH", "data/pumpfun_launches.sqlite3")
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS pumpfun_launches (
                    address TEXT PRIMARY KEY,
                    chain TEXT NOT NULL,
                    symbol TEXT,
                    name TEXT,
                    creator TEXT,
                    bonding_curve TEXT,
                    metadata_uri TEXT,
                    created_timestamp INTEGER,
                    transaction_signature TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
            """)
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_pumpfun_launches_observed "
                "ON pumpfun_launches(observed_at DESC)"
            )

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def record(self, event: dict[str, Any]) -> bool:
        address = event.get("address")
        signature = event.get("transaction_signature")
        if not isinstance(address, str) or not address or not isinstance(signature, str) or not signature:
            raise ValueError("launch event requires address and transaction signature")
        observed_at = event.get("observed_at") or datetime.now(UTC).isoformat()
        stored_event = {**event, "observed_at": observed_at}
        payload = json.dumps(stored_event, ensure_ascii=False, sort_keys=True)
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute("""
                INSERT OR IGNORE INTO pumpfun_launches (
                    address, chain, symbol, name, creator, bonding_curve, metadata_uri,
                    created_timestamp, transaction_signature, observed_at, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                address, str(event.get("chain") or "solana"), event.get("symbol"),
                event.get("name"), event.get("creator"), event.get("bonding_curve"),
                event.get("metadata_uri"), event.get("created_timestamp"),
                signature, observed_at, payload,
            ))
            return cursor.rowcount == 1

    def latest(self, limit: int = 500) -> tuple[dict[str, Any], ...]:
        if not 1 <= limit <= 5000:
            raise ValueError("limit must be between 1 and 5000")
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT payload_json FROM pumpfun_launches ORDER BY observed_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return tuple(json.loads(row["payload_json"]) for row in rows)
