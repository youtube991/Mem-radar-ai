"""Optional PostgreSQL backend for durable performance history.

Install the postgres extra and set DATABASE_URL. The SQLite store remains the
default for local development and offline tests.
"""
from __future__ import annotations

from typing import Any

from meme_radar.modules.performance import PerformanceStore


class _PostgresConnection:
    """Small DB-API adapter so the shared store can keep qmark placeholders."""

    def __init__(self, connection: Any):
        self.connection = connection

    def __enter__(self):
        self.connection.__enter__()
        return self

    def __exit__(self, exc_type, exc, traceback):
        return self.connection.__exit__(exc_type, exc, traceback)

    def execute(self, query: str, params: tuple | list = ()):
        return self.connection.execute(query.replace("?", "%s"), params)


class PostgresPerformanceStore(PerformanceStore):
    """Postgres-backed implementation of the append-only performance store."""

    def __init__(self, database_url: str):
        if not isinstance(database_url, str) or not database_url.startswith(
            ("postgres://", "postgresql://")
        ):
            raise ValueError("DATABASE_URL must be a PostgreSQL connection URL")
        self.database_url = database_url
        self._initialize()

    def _connect(self) -> _PostgresConnection:
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError(
                "Postgres backend requires the optional dependency: pip install '.[postgres]'"
            ) from exc
        connection = psycopg.connect(
            self.database_url,
            row_factory=dict_row,
            connect_timeout=8,
        )
        return _PostgresConnection(connection)

    def _initialize(self) -> None:
        statements = (
            """
            CREATE TABLE IF NOT EXISTS recommendations (
                recommendation_id TEXT PRIMARY KEY,
                chain TEXT NOT NULL,
                token_address TEXT NOT NULL,
                symbol TEXT NOT NULL,
                recommended_at TEXT NOT NULL,
                recommended_price_usd DOUBLE PRECISION NOT NULL,
                price_band_low_usd DOUBLE PRECISION NOT NULL,
                price_band_high_usd DOUBLE PRECISION NOT NULL,
                price_source TEXT NOT NULL,
                pool_address TEXT,
                score DOUBLE PRECISION,
                risk_level TEXT,
                analysis_snapshot_json TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS observations (
                observation_id TEXT PRIMARY KEY,
                recommendation_id TEXT NOT NULL REFERENCES recommendations(recommendation_id),
                observed_at TEXT NOT NULL,
                checkpoint TEXT NOT NULL,
                price_usd DOUBLE PRECISION NOT NULL,
                price_source TEXT NOT NULL,
                liquidity_usd DOUBLE PRECISION,
                volume_24h_usd DOUBLE PRECISION,
                market_cap_usd DOUBLE PRECISION
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_observations_rec_time
            ON observations(recommendation_id, observed_at)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_recommendations_token_time
            ON recommendations(chain, token_address, recommended_at DESC)
            """,
        )
        with self._connect() as conn:
            for statement in statements:
                conn.execute(statement)
