"""Immutable recommendation snapshots and later performance observations.

This module never submits trades. It records what the system recommended,
what evidence it had at that moment, and later market observations.
"""
from __future__ import annotations

import json
import sqlite3
from math import isfinite
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _utc_iso(value: datetime | None = None) -> str:
    value = value or datetime.now(UTC)
    if value.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    return value.astimezone(UTC).isoformat()


@dataclass(frozen=True, slots=True)
class RecommendationSnapshot:
    chain: str
    token_address: str
    symbol: str
    recommended_price_usd: float
    price_band_low_usd: float
    price_band_high_usd: float
    price_source: str
    pool_address: str | None = None
    score: float | None = None
    risk_level: str | None = None
    analysis_snapshot: dict[str, Any] = field(default_factory=dict)
    recommendation_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    recommended_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def validate(self) -> None:
        if not self.chain.strip() or not self.token_address.strip() or not self.symbol.strip():
            raise ValueError("chain, token_address and symbol are required")
        numeric_fields = {
            "recommended_price_usd": self.recommended_price_usd,
            "price_band_low_usd": self.price_band_low_usd,
            "price_band_high_usd": self.price_band_high_usd,
        }
        if self.score is not None:
            numeric_fields["score"] = self.score
        for name, value in numeric_fields.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
                raise ValueError(f"{name} must be a finite number")
        if self.recommended_price_usd <= 0:
            raise ValueError("recommended price must be positive")
        if self.price_band_low_usd <= 0 or self.price_band_high_usd <= 0:
            raise ValueError("price band bounds must be positive")
        if not self.price_band_low_usd <= self.recommended_price_usd <= self.price_band_high_usd:
            raise ValueError("recommended price must fall inside the recorded price band")
        if not self.price_source.strip():
            raise ValueError("price_source is required")
        _utc_iso(self.recommended_at)


@dataclass(frozen=True, slots=True)
class PriceObservation:
    recommendation_id: str
    price_usd: float
    price_source: str
    observed_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    checkpoint: str = "manual"
    liquidity_usd: float | None = None
    volume_24h_usd: float | None = None
    market_cap_usd: float | None = None

    def validate(self) -> None:
        if not self.recommendation_id.strip():
            raise ValueError("recommendation_id is required")
        if (
            isinstance(self.price_usd, bool)
            or not isinstance(self.price_usd, (int, float))
            or not isfinite(self.price_usd)
            or self.price_usd <= 0
        ):
            raise ValueError("observed price must be a finite positive number")
        for name, value in (
            ("liquidity_usd", self.liquidity_usd),
            ("volume_24h_usd", self.volume_24h_usd),
            ("market_cap_usd", self.market_cap_usd),
        ):
            if value is not None and (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not isfinite(value)
                or value < 0
            ):
                raise ValueError(f"{name} must be a finite non-negative number")
        if not self.price_source.strip() or not self.checkpoint.strip():
            raise ValueError("price_source and checkpoint are required")
        _utc_iso(self.observed_at)


class PerformanceStore:
    """Append-only SQLite store; suitable for isolated tests/local development.

    Production deployment must use durable persistent storage (managed database
    or persistent disk) before enabling live recommendations.
    """

    def __init__(self, database_path: str | Path):
        self.database_path = str(database_path)
        if self.database_path != ":memory:":
            Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _initialize(self) -> None:
        with self._connect() as conn:
            conn.executescript("""
                PRAGMA foreign_keys = ON;
                CREATE TABLE IF NOT EXISTS recommendations (
                    recommendation_id TEXT PRIMARY KEY,
                    chain TEXT NOT NULL,
                    token_address TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    recommended_at TEXT NOT NULL,
                    recommended_price_usd REAL NOT NULL,
                    price_band_low_usd REAL NOT NULL,
                    price_band_high_usd REAL NOT NULL,
                    price_source TEXT NOT NULL,
                    pool_address TEXT,
                    score REAL,
                    risk_level TEXT,
                    analysis_snapshot_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS observations (
                    observation_id TEXT PRIMARY KEY,
                    recommendation_id TEXT NOT NULL REFERENCES recommendations(recommendation_id),
                    observed_at TEXT NOT NULL,
                    checkpoint TEXT NOT NULL,
                    price_usd REAL NOT NULL,
                    price_source TEXT NOT NULL,
                    liquidity_usd REAL,
                    volume_24h_usd REAL,
                    market_cap_usd REAL
                );
                CREATE INDEX IF NOT EXISTS idx_observations_rec_time
                    ON observations(recommendation_id, observed_at);
            """)

    def record_recommendation(self, snapshot: RecommendationSnapshot) -> str:
        snapshot.validate()
        with self._connect() as conn:
            conn.execute("""
                INSERT INTO recommendations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                snapshot.recommendation_id, snapshot.chain.lower(), snapshot.token_address,
                snapshot.symbol, _utc_iso(snapshot.recommended_at), snapshot.recommended_price_usd,
                snapshot.price_band_low_usd, snapshot.price_band_high_usd, snapshot.price_source,
                snapshot.pool_address, snapshot.score, snapshot.risk_level,
                json.dumps(snapshot.analysis_snapshot, ensure_ascii=False, sort_keys=True),
            ))
        return snapshot.recommendation_id

    def record_observation(self, observation: PriceObservation) -> str:
        observation.validate()
        observation_id = str(uuid.uuid4())
        with self._connect() as conn:
            conn.execute("""
                INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                observation_id, observation.recommendation_id, _utc_iso(observation.observed_at),
                observation.checkpoint, observation.price_usd, observation.price_source,
                observation.liquidity_usd, observation.volume_24h_usd, observation.market_cap_usd,
            ))
        return observation_id

    def report(self, recommendation_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            recommendation = conn.execute(
                "SELECT * FROM recommendations WHERE recommendation_id = ?",
                (recommendation_id,),
            ).fetchone()
            if recommendation is None:
                return None
            observations = conn.execute("""
                SELECT * FROM observations
                WHERE recommendation_id = ?
                ORDER BY observed_at ASC, observation_id ASC
            """, (recommendation_id,)).fetchall()

        base = float(recommendation["recommended_price_usd"])
        history = []
        recommended_at = datetime.fromisoformat(recommendation["recommended_at"]).astimezone(UTC)
        for row in observations:
            price = float(row["price_usd"])
            observed_at = datetime.fromisoformat(row["observed_at"]).astimezone(UTC)
            history.append({
                "observation_id": row["observation_id"],
                "observed_at": row["observed_at"],
                "elapsed_seconds": max(0.0, (observed_at - recommended_at).total_seconds()),
                "checkpoint": row["checkpoint"],
                "price_usd": price,
                "price_source": row["price_source"],
                "change_pct": ((price / base) - 1.0) * 100.0,
                "liquidity_usd": row["liquidity_usd"],
                "volume_24h_usd": row["volume_24h_usd"],
                "market_cap_usd": row["market_cap_usd"],
            })
        return {
            "recommendation": dict(recommendation),
            "analysis_snapshot": json.loads(recommendation["analysis_snapshot_json"]),
            "observations": history,
        }

    def list_recommendations(self, limit: int = 100) -> list[dict[str, Any]]:
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        with self._connect() as conn:
            rows = conn.execute("""
                SELECT recommendation_id, chain, token_address, symbol, recommended_at,
                       recommended_price_usd, price_band_low_usd, price_band_high_usd,
                       price_source, score, risk_level
                FROM recommendations ORDER BY recommended_at DESC LIMIT ?
            """, (limit,)).fetchall()
        return [dict(row) for row in rows]


    def list_due_recommendations(
        self,
        *,
        now: datetime | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """List latest token recommendations whose next checkpoint is due."""
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        now = now or datetime.now(UTC)
        now_iso = _utc_iso(now)
        checkpoints = ((1, "1h"), (24, "24h"), (168, "7d"), (720, "30d"))
        due: list[dict[str, Any]] = []
        with self._connect() as conn:
            rows = conn.execute("""
                SELECT r.* FROM recommendations r
                WHERE r.recommendation_id = (
                    SELECT r2.recommendation_id FROM recommendations r2
                    WHERE lower(r2.chain) = lower(r.chain)
                      AND lower(r2.token_address) = lower(r.token_address)
                    ORDER BY r2.recommended_at DESC LIMIT 1
                )
                ORDER BY r.recommended_at ASC
                LIMIT 10000
            """).fetchall()
            for row in rows:
                recommended_at = datetime.fromisoformat(row["recommended_at"])
                elapsed_seconds = (
                    datetime.fromisoformat(now_iso).astimezone(UTC)
                    - recommended_at.astimezone(UTC)
                ).total_seconds()
                if elapsed_seconds < 0:
                    continue
                elapsed_hours = elapsed_seconds / 3600
                checkpoint = None
                for index, (hours, name) in enumerate(checkpoints):
                    upper = checkpoints[index + 1][0] if index + 1 < len(checkpoints) else float("inf")
                    if hours <= elapsed_hours < upper:
                        checkpoint = name
                        break
                if checkpoint is None:
                    continue
                existing = {
                    item["checkpoint"] for item in conn.execute(
                        "SELECT checkpoint FROM observations WHERE recommendation_id = ?",
                        (row["recommendation_id"],),
                    ).fetchall()
                }
                if checkpoint in existing:
                    continue
                due.append({
                    "recommendation_id": row["recommendation_id"],
                    "chain": row["chain"],
                    "token_address": row["token_address"],
                    "symbol": row["symbol"],
                    "recommended_at": row["recommended_at"],
                    "recommended_price_usd": row["recommended_price_usd"],
                    "checkpoint": checkpoint,
                    "elapsed_seconds": elapsed_seconds,
                })
                if len(due) >= limit:
                    break
        return due


    def record_due_observation(
        self,
        *,
        chain: str,
        token_address: str,
        price_usd: float,
        price_source: str,
        observed_at: datetime | None = None,
        liquidity_usd: float | None = None,
        volume_24h_usd: float | None = None,
        market_cap_usd: float | None = None,
    ) -> dict[str, Any] | None:
        """Record the first observation after each 1h/24h/7d/30d checkpoint.

        The recommendation snapshot is never modified. Each checkpoint is
        inserted at most once for a recommendation.
        """
        observed_at = observed_at or datetime.now(UTC)
        observed_iso = _utc_iso(observed_at)
        if price_usd <= 0 or not price_source.strip():
            return None
        checkpoints = ((1, "1h"), (24, "24h"), (168, "7d"), (720, "30d"))
        with self._connect() as conn:
            row = conn.execute("""
                SELECT * FROM recommendations
                WHERE lower(chain) = lower(?) AND lower(token_address) = lower(?)
                ORDER BY recommended_at DESC LIMIT 1
            """, (chain, token_address)).fetchone()
            if row is None:
                return None
            recommended_at = datetime.fromisoformat(row["recommended_at"])
            elapsed_hours = (observed_at.astimezone(UTC) - recommended_at.astimezone(UTC)).total_seconds() / 3600
            if elapsed_hours < 0:
                return None
            due_checkpoint = None
            for index, (hours, name) in enumerate(checkpoints):
                upper = checkpoints[index + 1][0] if index + 1 < len(checkpoints) else float("inf")
                if hours <= elapsed_hours < upper:
                    due_checkpoint = name
                    break
            if due_checkpoint is None:
                return None
            existing = {
                item["checkpoint"] for item in conn.execute(
                    "SELECT checkpoint FROM observations WHERE recommendation_id = ?",
                    (row["recommendation_id"],),
                ).fetchall()
            }
            checkpoint = due_checkpoint
            if checkpoint in existing:
                return None
            observation_id = str(uuid.uuid4())
            conn.execute("""
                INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                observation_id, row["recommendation_id"], observed_iso, checkpoint,
                price_usd, price_source, liquidity_usd, volume_24h_usd, market_cap_usd,
            ))
            return {
                "recommendation_id": row["recommendation_id"],
                "observation_id": observation_id,
                "checkpoint": checkpoint,
            }

    def list_performance(self, limit: int = 250) -> list[dict[str, Any]]:
        """List recommendation snapshots with their latest recorded return."""
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        with self._connect() as conn:
            rows = conn.execute("""
                SELECT r.recommendation_id, r.chain, r.token_address, r.symbol,
                       r.recommended_at, r.recommended_price_usd, r.price_source,
                       r.score, r.risk_level, o.observed_at, o.checkpoint,
                       o.price_usd AS latest_price_usd, o.price_source AS latest_price_source
                FROM recommendations r
                LEFT JOIN observations o ON o.observation_id = (
                    SELECT o2.observation_id FROM observations o2
                    WHERE o2.recommendation_id = r.recommendation_id
                    ORDER BY o2.observed_at DESC, o2.observation_id DESC LIMIT 1
                )
                ORDER BY r.recommended_at DESC LIMIT ?
            """, (limit,)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            if item["latest_price_usd"] is not None:
                item["change_pct"] = (
                    float(item["latest_price_usd"]) / float(item["recommended_price_usd"]) - 1
                ) * 100
                recommended_at = datetime.fromisoformat(item["recommended_at"]).astimezone(UTC)
                observed_at = datetime.fromisoformat(item["observed_at"]).astimezone(UTC)
                item["elapsed_seconds"] = max(0.0, (observed_at - recommended_at).total_seconds())
            else:
                item["change_pct"] = None
                item["elapsed_seconds"] = None
            result.append(item)
        return result


    def record_recommendation_if_new(
        self, snapshot: RecommendationSnapshot, cooldown_days: int = 30
    ) -> tuple[str, bool]:
        """Avoid duplicate recommendation rows for the same token during cooldown."""
        snapshot.validate()
        cutoff = snapshot.recommended_at.astimezone(UTC).timestamp() - cooldown_days * 86400
        with self._connect() as conn:
            rows = conn.execute("""
                SELECT recommendation_id, recommended_at FROM recommendations
                WHERE lower(chain) = lower(?) AND lower(token_address) = lower(?)
                ORDER BY recommended_at DESC LIMIT 1
            """, (snapshot.chain, snapshot.token_address)).fetchone()
            if rows is not None:
                previous = datetime.fromisoformat(rows["recommended_at"]).astimezone(UTC).timestamp()
                if previous >= cutoff:
                    return rows["recommendation_id"], False
        return self.record_recommendation(snapshot), True


    def performance_summary(self) -> dict[str, Any]:
        """Aggregate observed price returns and worst peak-to-trough drawdown."""
        with self._connect() as conn:
            recommendations = conn.execute("""
                SELECT recommendation_id, recommended_price_usd
                FROM recommendations
            """).fetchall()
            observations = conn.execute("""
                SELECT recommendation_id, observed_at, price_usd
                FROM observations
                ORDER BY recommendation_id, observed_at, observation_id
            """).fetchall()
        grouped: dict[str, list[float]] = {}
        for row in observations:
            grouped.setdefault(row["recommendation_id"], []).append(float(row["price_usd"]))
        returns: list[float] = []
        worst_drawdown_pct = 0.0
        for recommendation in recommendations:
            prices = grouped.get(recommendation["recommendation_id"], [])
            if not prices:
                continue
            base = float(recommendation["recommended_price_usd"])
            returns.append((prices[-1] / base - 1) * 100)
            peak = base
            for price in prices:
                peak = max(peak, price)
                drawdown = (price / peak - 1) * 100
                worst_drawdown_pct = min(worst_drawdown_pct, drawdown)
        ordered = sorted(returns)
        median = None
        if ordered:
            middle = len(ordered) // 2
            median = ordered[middle] if len(ordered) % 2 else (
                ordered[middle - 1] + ordered[middle]
            ) / 2
        return {
            "sample_size": len(returns),
            "win_rate_pct": (
                sum(value > 0 for value in returns) / len(returns) * 100
                if returns else None
            ),
            "average_change_pct": sum(returns) / len(returns) if returns else None,
            "median_change_pct": median,
            "worst_drawdown_pct": worst_drawdown_pct if returns else None,
            "returns_are_price_only": True,
        }
