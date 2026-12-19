"""
Acquisition routes: start/stop streaming (simulation, replay, hardware), status, scenarios.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from rehabsense.api.schemas import StartAcquisitionRequest
from rehabsense.core.acquisition import AcquisitionManager
from rehabsense.sources.scenarios import CUSTOMISABLE_MOTION_FIELDS, list_scenarios
from rehabsense.storage.recordings import RecordingError

router = APIRouter(tags=["acquisition"])


def _manager(request: Request) -> AcquisitionManager:
    return request.app.state.acquisition


@router.get("/simulation/scenarios")
def scenarios() -> list[dict]:
    """Available repeatable simulation scenarios."""
    return list_scenarios()


@router.get("/simulation/parameters")
def simulation_parameters() -> dict:
    """Motion parameters that can be customised, with their allowed ranges."""
    return {key: {"min": low, "max": high} for key, (low, high) in CUSTOMISABLE_MOTION_FIELDS.items()}


@router.get("/acquisition/status")
def acquisition_status(request: Request) -> dict:
    return _manager(request).status()


@router.post("/acquisition/start")
async def start_acquisition(body: StartAcquisitionRequest, request: Request) -> dict:
    manager = _manager(request)

    if body.mode == "hardware" and body.transport == "wifi":
        try:
            return await manager.start_wifi(body.wifi_mode, body.host, body.tcp_port)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    if body.mode == "hardware":
        try:
            return await manager.start_hardware(port=body.port, baud_rate=body.baud_rate,
                                                reset_on_connect=body.reset_on_connect)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    if body.mode == "replay":
        if not body.recording_id:
            raise HTTPException(status_code=400, detail="recording_id is required for replay")
        try:
            return await manager.start_replay(body.recording_id, speed=body.replay_speed,
                                              loop=body.loop)
        except RecordingError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        return await manager.start_simulation(body.scenario, seed=body.seed,
                                              **body.simulation_overrides())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/acquisition/stop")
async def stop_acquisition(request: Request) -> dict:
    return await _manager(request).stop()
