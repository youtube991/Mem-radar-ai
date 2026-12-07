"""Mobile-first, read-only Meme Radar AI web application."""

import asyncio
import csv
import io
import logging
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from secrets import compare_digest
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import HTMLResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from meme_radar.modules.performance import PerformanceStore, RecommendationSnapshot
from meme_radar.modules.performance_postgres import PostgresPerformanceStore
from meme_radar.providers.dexscreener import fetch_token_quote
from meme_radar.scanner import scan_once

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app):
    stream_task = None
    stop_event = None
    if os.getenv("PUMPFUN_STREAM_ENABLED", "false").lower() == "true":
        from meme_radar.workers.pumpfun_stream_worker import run_collector

        stop_event = asyncio.Event()
        stream_task = asyncio.create_task(run_collector(stop_event))
        logger.info("Pump.fun WebSocket collector enabled")
    try:
        yield
    finally:
        if stop_event is not None and stream_task is not None:
            stop_event.set()
            try:
                await asyncio.wait_for(stream_task, timeout=10)
            except TimeoutError:
                stream_task.cancel()
                await asyncio.gather(stream_task, return_exceptions=True)


app = FastAPI(title="Meme Radar AI", docs_url=None, redoc_url=None, lifespan=lifespan)
_basic = HTTPBasic(auto_error=False)


def require_dashboard_password(credentials: Annotated[HTTPBasicCredentials | None, Depends(_basic)]) -> bool:
    expected = os.getenv("DASHBOARD_PASSWORD")
    production = os.getenv("APP_ENV", "development").lower() == "production"
    if not expected:
        if production:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="DASHBOARD_PASSWORD must be configured before public access",
            )
        return True  # Local development only.
    if production and len(expected) < 16:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="DASHBOARD_PASSWORD must contain at least 16 characters in production",
        )
    if credentials is None or not compare_digest(credentials.password, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Basic"},
        )
    if (
        os.getenv("APP_ENV", "development").lower() == "production"
        and not os.getenv("DATABASE_URL")
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="DATABASE_URL must be configured for durable production history",
        )
    return True


_scan_lock = Lock()
_performance_store_lock = Lock()
_performance_stores: dict[str, PerformanceStore] = {}
_cached_scan: dict | None = None
_cached_at = 0.0
CACHE_SECONDS = 60
PAGE = Path(__file__).parent / "static" / "index.html"


def _performance_store() -> PerformanceStore:
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        key = f"postgres:{database_url}"
    else:
        path = os.getenv("PERFORMANCE_DB_PATH", "data/performance.sqlite3")
        key = f"sqlite:{Path(path).resolve()}"
    with _performance_store_lock:
        store = _performance_stores.get(key)
        if store is None:
            if database_url:
                store = PostgresPerformanceStore(database_url)
            else:
                store = PerformanceStore(path)
            _performance_stores[key] = store
        return store


def _record_scan_recommendations(result: dict) -> None:
    store = _performance_store()
    for item in result.get("top_candidates", []):
        price = item.get("price_usd")
        address = item.get("address")
        chain = item.get("chain")
        symbol = item.get("symbol") or item.get("name") or "UNKNOWN"
        quote_age = item.get("quote_age_seconds")
        if (
            not isinstance(price, (int, float))
            or isinstance(price, bool)
            or price <= 0
            or not chain
            or not address
            or not isinstance(quote_age, (int, float))
            or quote_age > 300
        ):
            continue
        sources = (
            [item["market_data_source"]]
            if item.get("market_data_source")
            else item.get("sources") or [item.get("source") or "unknown"]
        )
        store.record_recommendation_if_new(RecommendationSnapshot(
            chain=str(chain), token_address=str(address), symbol=str(symbol),
            recommended_price_usd=float(price), price_band_low_usd=float(price),
            price_band_high_usd=float(price), price_source=", ".join(map(str, sources)),
            pool_address=item.get("pool_address"), score=item.get("score"),
            risk_level=item.get("risk_level") or item.get("security_verdict"),
            analysis_snapshot={key: item.get(key) for key in (
                "name", "liquidity_usd", "volume_24h_usd", "age_minutes",
                "security_verdict", "security_evidence_coverage", "sources",
                "market_data_source", "market_data_observed_at",
            )},
        ))

    # Record current fresh watchlist prices first.
    observed_keys: set[tuple[str, str]] = set()
    for item in result.get("watchlist", []):
        price = item.get("price_usd")
        chain, address = item.get("chain"), item.get("address")
        quote_age = item.get("quote_age_seconds")
        if (
            not isinstance(price, (int, float))
            or isinstance(price, bool)
            or price <= 0
            or not chain
            or not address
            or not isinstance(quote_age, (int, float))
            or quote_age > 300
        ):
            continue
        sources = (
            [item["market_data_source"]]
            if item.get("market_data_source")
            else item.get("sources") or [item.get("source") or "unknown"]
        )
        observed_at = None
        observed_value = item.get("market_data_observed_at")
        if isinstance(observed_value, str):
            try:
                observed_at = datetime.fromisoformat(observed_value)
            except ValueError:
                observed_at = None
        store.record_due_observation(
            chain=str(chain),
            token_address=str(address),
            price_usd=float(price),
            price_source=", ".join(map(str, sources)),
            observed_at=observed_at,
            liquidity_usd=item.get("liquidity_usd"),
            volume_24h_usd=item.get("volume_24h_usd"),
            market_cap_usd=item.get("market_cap_usd"),
        )
        observed_keys.add((str(chain).lower(), str(address).lower()))

    # If a recommendation disappears from the new-token watchlist, query its
    # current token pools by address so its checkpoints can still be recorded.
    due = store.list_due_recommendations(limit=50)
    missing = [
        item for item in due
        if (str(item["chain"]).lower(), str(item["token_address"]).lower()) not in observed_keys
    ]
    if not missing:
        return

    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {
            pool.submit(fetch_token_quote, item["chain"], item["token_address"]): item
            for item in missing
        }
        for future in as_completed(futures):
            recommendation = futures[future]
            try:
                quote_result = future.result()
                if not quote_result.ok or not quote_result.items:
                    continue
                quote = quote_result.items[0]
                price = quote.get("price_usd")
                if not isinstance(price, (int, float)) or isinstance(price, bool) or price <= 0:
                    continue
                observed_value = quote.get("observed_at")
                if not isinstance(observed_value, str):
                    continue
                try:
                    observed_at = datetime.fromisoformat(observed_value)
                except ValueError:
                    continue
                if observed_at.tzinfo is None:
                    continue
                quote_age = (datetime.now(UTC) - observed_at.astimezone(UTC)).total_seconds()
                if quote_age < -30 or quote_age > 300:
                    continue
                store.record_due_observation(
                    chain=str(recommendation["chain"]),
                    token_address=str(recommendation["token_address"]),
                    price_usd=float(price),
                    price_source="dexscreener",
                    observed_at=observed_at,
                    liquidity_usd=quote.get("liquidity_usd"),
                    volume_24h_usd=quote.get("volume_24h_usd"),
                    market_cap_usd=quote.get("market_cap_usd"),
                )
            except Exception:  # noqa: BLE001 - checkpoint refresh must not fail the scan
                logger.warning("Performance checkpoint refresh failed for a recommendation")


@app.get("/", response_class=HTMLResponse)
def home(_authenticated: bool = Depends(require_dashboard_password)) -> str:
    return PAGE.read_text(encoding="utf-8")


@app.get("/api/health")
def health() -> dict:
    production = os.getenv("APP_ENV", "development").lower() == "production"
    password = os.getenv("DASHBOARD_PASSWORD") or ""
    database_configured = bool(os.getenv("DATABASE_URL"))
    readiness_warnings = []
    if production and len(password) < 16:
        readiness_warnings.append("A dashboard password of at least 16 characters is required")
    if production and not database_configured:
        readiness_warnings.append("DATABASE_URL is required for durable production history")
    production_ready = not production or not readiness_warnings
    return {
        "status": "ok" if production_ready else "degraded",
        "ready": production_ready,
        "readiness_warnings": readiness_warnings,
        "mode": "read_only",
        "trading_enabled": False,
        "pumpfun_stream_enabled": os.getenv("PUMPFUN_STREAM_ENABLED", "false").lower() == "true",
        "capabilities": {
            "pumpfun_stream_enabled": os.getenv("PUMPFUN_STREAM_ENABLED", "false").lower() == "true",
            "goplus_configured": bool(os.getenv("GOPLUS_ACCESS_TOKEN")),
            "ai_configured": bool(os.getenv("AI_API_KEY") and os.getenv("AI_MODEL")),
            "dashboard_auth_configured": len(password) >= 16 if production else bool(password),
            "database_configured": database_configured,
        },
        "storage": "postgres" if database_configured else "local_sqlite; durability depends on host filesystem",
        "scan_cache_seconds": CACHE_SECONDS,
    }


@app.get("/api/scan")
def scan(_authenticated: bool = Depends(require_dashboard_password)) -> dict:
    global _cached_scan, _cached_at
    now = monotonic()
    if _cached_scan is not None and now - _cached_at < CACHE_SECONDS:
        return _cached_scan
    if not _scan_lock.acquire(blocking=False):
        raise HTTPException(status_code=503, detail="Scan is already running; retry shortly")
    try:
        now = monotonic()
        if _cached_scan is not None and now - _cached_at < CACHE_SECONDS:
            return _cached_scan
        _cached_scan = scan_once()
        try:
            _record_scan_recommendations(_cached_scan)
        except Exception:  # noqa: BLE001 - history storage must not hide market scan results
            _cached_scan.setdefault("warnings", []).append(
                "Recommendation history could not be saved; export/restore storage status must be checked"
            )
        _cached_at = monotonic()
        return _cached_scan
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Market scan failed; try again later") from exc
    finally:
        _scan_lock.release()


def run() -> None:
    import uvicorn

    uvicorn.run("meme_radar.web:app", host="0.0.0.0", port=8000)


@app.get("/api/recommendations")
def recommendations(_authenticated: bool = Depends(require_dashboard_password)) -> dict:
    """Return immutable scan recommendation snapshots newest first."""
    items = _performance_store().list_recommendations(limit=250)
    return {
        "count": len(items),
        "items": items,
        "storage": "postgres" if os.getenv("DATABASE_URL") else "local_sqlite_exportable",
    }


@app.get("/api/recommendations/export.csv")
def export_recommendations(_authenticated: bool = Depends(require_dashboard_password)) -> Response:
    """Download a portable CSV backup before a free instance is restarted."""
    items = _performance_store().list_recommendations(limit=1000)
    output = io.StringIO(newline="")
    fields = ["recommendation_id", "chain", "token_address", "symbol", "recommended_at",
              "recommended_price_usd", "price_band_low_usd", "price_band_high_usd",
              "price_source", "score", "risk_level"]
    writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(items)
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="meme-radar-recommendations.csv"'},
    )



@app.get("/api/performance/export.csv")
def export_performance(_authenticated: bool = Depends(require_dashboard_password)) -> Response:
    """Download recommendation performance including actual elapsed checkpoints."""
    items = _performance_store().list_performance(limit=1000)
    output = io.StringIO(newline="")
    fields = [
        "recommendation_id", "chain", "token_address", "symbol",
        "recommended_at", "recommended_price_usd", "price_source",
        "observed_at", "checkpoint", "elapsed_seconds",
        "latest_price_usd", "latest_price_source", "change_pct",
    ]
    writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(items)
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="meme-radar-performance.csv"'},
    )


@app.get("/api/performance")
def performance(_authenticated: bool = Depends(require_dashboard_password)) -> dict:
    """Return recommendation performance against recorded elapsed checkpoints."""
    store = _performance_store()
    items = store.list_performance(limit=250)
    summary = store.performance_summary()
    observed = [item for item in items if item["change_pct"] is not None]
    winners = [item for item in observed if item["change_pct"] > 0]
    losers = [item for item in observed if item["change_pct"] < 0]
    return {
        **summary,
        "count": len(items),
        "observed_count": summary["sample_size"],
        "winner_count": len(winners),
        "loser_count": len(losers),
        "items": items,
        "storage": "postgres" if os.getenv("DATABASE_URL") else "local_sqlite_exportable",
        "note": "Returns exclude fees, slippage, liquidity and sellability. Drawdown uses recorded price observations only.",
    }
