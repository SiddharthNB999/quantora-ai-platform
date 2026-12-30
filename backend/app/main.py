"""QUANTORA AI FastAPI application entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router as api_router
from app.core.config import get_settings
from app.core.security import SlidingWindowRateLimiter
from app.db.session import SessionLocal, init_db
from app.services.dual_storage import get_dual_storage_summary
from app.workers.scheduler import start_scheduler, stop_scheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
logger = logging.getLogger("quantora.app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing QUANTORA AI database and reference metadata...")
    init_db()
    start_scheduler()
    yield
    stop_scheduler()


settings = get_settings()
app = FastAPI(
    title="QUANTORA AI API",
    description="Understand Markets. Analyse Evidence. Forecast Possibilities.",
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

_rate_limiter = SlidingWindowRateLimiter(max_requests=settings.api_rate_limit_per_minute, window_seconds=60)


@app.middleware("http")
async def security_and_rate_limit_middleware(request: Request, call_next):
    # Rate limit per client IP on API endpoints
    if request.url.path.startswith("/api/"):
        ip = request.client.host if request.client else "unknown"
        allowed, retry_after = _rate_limiter.allow(ip)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": f"Rate limit exceeded. Retry in {retry_after}s."},
                headers={"Retry-After": str(retry_after)},
            )
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


app.include_router(api_router)


@app.get("/")
def root():
    return {
        "name": "QUANTORA AI",
        "tagline": "Understand Markets. Analyse Evidence. Forecast Possibilities.",
        "docs": "/docs",
        "health": "/api/health",
    }


@app.websocket("/ws/live")
async def websocket_live_status(websocket: WebSocket):
    """WebSocket stream publishing real Dataset A/B storage metrics (never fake ticks)."""
    await websocket.accept()
    try:
        with SessionLocal() as db:
            summary = get_dual_storage_summary(db)
        await websocket.send_json({"type": "storage_snapshot", "data": summary})
        while True:
            msg = await websocket.receive_text()
            if msg.strip().lower() == "ping":
                with SessionLocal() as db:
                    summary = get_dual_storage_summary(db)
                await websocket.send_json({"type": "storage_snapshot", "data": summary})
    except WebSocketDisconnect:
        return
