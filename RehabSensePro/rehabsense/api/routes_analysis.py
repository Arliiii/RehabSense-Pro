"""
Analysis and calibration routes (Phases 5-8).

GET  /api/analysis                 latest live analysis (ROM, repetitions, spectrum, correlation, stability)
POST /api/analysis/reset           reset live counters (repetitions, ROM)
GET  /api/calibration              current calibration and progress
POST /api/calibration/start        {"kind": "rest" | "max_grip"}
POST /api/calibration/cancel
POST /api/calibration/reset
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from rehabsense.api.schemas import CalibrationRequest
from rehabsense.config import CONFIG
from rehabsense.core.acquisition import AcquisitionConflict, AcquisitionManager

router = APIRouter(tags=["analysis"])


def _manager(request: Request) -> AcquisitionManager:
    return request.app.state.acquisition


@router.get("/analysis")
async def analysis(request: Request) -> dict:
    manager = _manager(request)
    if manager.last_analysis is None:
        return await manager.publish_analysis()
    return manager.last_analysis


@router.post("/analysis/reset")
async def reset_analysis(request: Request) -> dict:
    manager = _manager(request)
    if request.app.state.sessions.active:
        raise HTTPException(status_code=409, detail="counters cannot be reset during a session")
    manager.reset_analysis()
    return await manager.publish_analysis()


@router.get("/analysis/settings")
def analysis_settings() -> dict:
    """Detection and analysis parameters (engineering values, not clinical thresholds)."""
    import dataclasses
    return {"analysis": dataclasses.asdict(CONFIG.analysis),
            "calibration": dataclasses.asdict(CONFIG.calibration),
            "mounting": dataclasses.asdict(CONFIG.mounting)}


@router.get("/calibration")
def calibration(request: Request) -> dict:
    return _manager(request).calibration_status()


@router.post("/calibration/start")
def start_calibration(body: CalibrationRequest, request: Request) -> dict:
    try:
        return _manager(request).start_calibration(body.kind, body.duration_s)
    except AcquisitionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/calibration/cancel")
def cancel_calibration(request: Request) -> dict:
    return _manager(request).cancel_calibration()


@router.post("/calibration/reset")
def reset_calibration(request: Request) -> dict:
    return _manager(request).reset_calibration()
