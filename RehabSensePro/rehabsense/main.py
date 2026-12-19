"""
RehabSense Pro - FastAPI application entry point.

Run from the project root:
    run_server.bat
or manually (virtual environment active):
    python -m uvicorn rehabsense.main:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from rehabsense.api.routes_acquisition import router as acquisition_router
from rehabsense.api.routes_analysis import router as analysis_router
from rehabsense.api.routes_hardware import router as hardware_router
from rehabsense.api.routes_recordings import router as recordings_router
from rehabsense.api.routes_sessions import router as sessions_router
from rehabsense.api.routes_system import router as system_router
from rehabsense.api.websocket import router as websocket_router
from rehabsense.config import (
    APP_NAME,
    APP_VERSION,
    CONFIG,
    DATA_DIR,
    DATABASE_PATH,
    FRONTEND_DIR,
    LOGS_DIR,
    RECORDINGS_DIR,
)
from rehabsense.core.acquisition import AcquisitionManager
from rehabsense.core.broadcaster import Broadcaster
from rehabsense.core.sessions import SessionManager
from rehabsense.logging_setup import setup_logging
from rehabsense.storage.database import Database
from rehabsense.storage.recordings import RecordingStore

logger = logging.getLogger("rehabsense")


def _ensure_data_dirs() -> None:
    for directory in (DATA_DIR, RECORDINGS_DIR, LOGS_DIR):
        directory.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Runs once at server start-up (before yield) and shutdown (after yield)."""
    _ensure_data_dirs()
    setup_logging()
    logger.info("%s %s starting", APP_NAME, APP_VERSION)
    broadcaster = Broadcaster()
    store = RecordingStore(RECORDINGS_DIR)
    acquisition = AcquisitionManager(broadcaster, store)
    database = Database(DATABASE_PATH)
    sessions = SessionManager(database, acquisition, store)
    app.state.broadcaster = broadcaster
    app.state.acquisition = acquisition
    app.state.database = database
    app.state.sessions = sessions
    broadcaster.start_heartbeat()

    if CONFIG.simulation.auto_start:
        await acquisition.start_simulation(CONFIG.simulation.default_scenario)
        logger.info("Simulation mode started automatically (%s)", CONFIG.simulation.default_scenario)

    yield

    if sessions.active is not None:
        await sessions.stop()      # finalise a running session (analysis + database)
    await acquisition.stop()   # also closes an active recording properly
    await broadcaster.close_all()
    logger.info("%s stopped", APP_NAME)


def create_app() -> FastAPI:
    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        description="Wearable hand and wrist rehabilitation monitoring platform "
                    "(engineering assessment tool, not a medical device).",
        lifespan=lifespan,
    )

    # API and WebSocket routes are registered BEFORE the static mount so they take priority.
    app.include_router(system_router, prefix="/api")
    app.include_router(acquisition_router, prefix="/api")
    app.include_router(recordings_router, prefix="/api")
    app.include_router(analysis_router, prefix="/api")
    app.include_router(sessions_router, prefix="/api")
    app.include_router(hardware_router, prefix="/api")
    app.include_router(websocket_router)

    # The dashboard (frontend/) is served from the root URL.
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
    return app


app = create_app()
