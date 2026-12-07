"""Mobile-first, read-only Meme Radar AI web application."""

from pathlib import Path
from threading import Lock
from time import monotonic

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from meme_radar.scanner import scan_once

app = FastAPI(title="Meme Radar AI", docs_url=None, redoc_url=None)
_scan_lock = Lock()
_cached_scan: dict | None = None
_cached_at = 0.0
CACHE_SECONDS = 60
PAGE = Path(__file__).parent / "static" / "index.html"


@app.get("/", response_class=HTMLResponse)
def home() -> str:
    return PAGE.read_text(encoding="utf-8")


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "mode": "read_only", "trading_enabled": False}


@app.get("/api/scan")
def scan() -> dict:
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
        _cached_at = monotonic()
        return _cached_scan
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Market scan failed; try again later") from exc
    finally:
        _scan_lock.release()


def run() -> None:
    import uvicorn

    uvicorn.run("meme_radar.web:app", host="0.0.0.0", port=8000)
