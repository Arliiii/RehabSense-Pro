"""
System routes: health check, application info and protocol description.
"""

from __future__ import annotations

import dataclasses
import platform
from datetime import datetime, timezone

import numpy
import scipy
import serial  # pyserial
from fastapi import APIRouter, Request

from rehabsense.config import (
    APP_NAME,
    APP_PHASE,
    APP_VERSION,
    CONFIG,
    DATA_DIR,
    LOG_FILE,
    DEFAULT_MODE,
    OPERATING_MODES,
)
from rehabsense.api.websocket import connection_summary
from rehabsense.protocol.schema import PROTOCOL_VERSION, describe_protocol

router = APIRouter(tags=["system"])


@router.get("/health")
def health() -> dict:
    """Lightweight liveness check used by the dashboard and by tests."""
    return {
        "status": "ok",
        "app": APP_NAME,
        "version": APP_VERSION,
        "server_time": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/info")
def info() -> dict:
    """Application configuration and library versions (verifies the installation)."""
    return {
        "app": APP_NAME,
        "version": APP_VERSION,
        "phase": APP_PHASE,
        "operating_modes": list(OPERATING_MODES),
        "default_mode": DEFAULT_MODE,
        "protocol_version": PROTOCOL_VERSION,
        "sample_rate_hz": CONFIG.sampling.sample_rate_hz,
        "serial_baud_rate": CONFIG.serial.baud_rate,
        "simulation_auto_start": CONFIG.simulation.auto_start,
        "default_scenario": CONFIG.simulation.default_scenario,
        "runtime": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "numpy": numpy.__version__,
            "scipy": scipy.__version__,
            "pyserial": serial.__version__,
        },
    }


@router.get("/protocol")
def protocol() -> dict:
    """Machine-readable ESP32 protocol description (see docs/PROTOCOL.md)."""
    return describe_protocol()


@router.get("/config")
def configuration() -> dict:
    """All configuration values (read-only) and data locations."""
    return {
        "config": dataclasses.asdict(CONFIG),
        "paths": {"data": str(DATA_DIR), "log_file": str(LOG_FILE)},
    }


@router.get("/connections")
def connections(request: Request) -> dict:
    """Connected WebSocket clients with their rate, channels and traffic statistics."""
    return connection_summary(request.app.state.broadcaster)
