"""
Recording routes: record the live stream, list/download/delete recordings,
and generate simulated datasets offline.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from rehabsense.api.schemas import GenerateDatasetRequest, StartRecordingRequest
from rehabsense.core.acquisition import AcquisitionConflict, AcquisitionManager
from rehabsense.sources.dataset import generate_dataset
from rehabsense.sources.scenarios import get_scenario
from rehabsense.storage.recordings import RecordingError

router = APIRouter(tags=["recordings"])


def _manager(request: Request) -> AcquisitionManager:
    return request.app.state.acquisition


@router.get("/recordings")
def list_recordings(request: Request) -> list[dict]:
    return [info.to_dict() for info in _manager(request).recordings.list()]


@router.get("/recordings/status")
def recording_status(request: Request) -> dict:
    return _manager(request).recording_status()


@router.post("/recordings/start")
def start_recording(body: StartRecordingRequest, request: Request) -> dict:
    try:
        return _manager(request).start_recording(body.label)
    except AcquisitionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/recordings/stop")
def stop_recording(request: Request) -> dict:
    try:
        return _manager(request).stop_recording()
    except AcquisitionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/recordings/generate")
async def generate(body: GenerateDatasetRequest, request: Request) -> dict:
    """Generate a simulated dataset file instantly (no real-time waiting)."""
    try:
        scenario = get_scenario(body.scenario)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    store = _manager(request).recordings
    # Runs in a worker thread so the live stream is not blocked while writing.
    info = await asyncio.to_thread(generate_dataset, store, scenario, body.seconds,
                                   body.seed, body.label)
    return info.to_dict()


@router.get("/recordings/{recording_id}")
def get_recording(recording_id: str, request: Request) -> dict:
    try:
        return _manager(request).recordings.get(recording_id).to_dict()
    except RecordingError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/recordings/{recording_id}/download")
def download_recording(recording_id: str, request: Request) -> FileResponse:
    store = _manager(request).recordings
    try:
        info = store.get(recording_id)
    except RecordingError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(store.path_for(info.id), media_type="application/x-ndjson",
                        filename=info.file_name)


@router.delete("/recordings/{recording_id}")
def delete_recording(recording_id: str, request: Request) -> dict:
    manager = _manager(request)
    if manager.is_recording_in_use(recording_id):
        raise HTTPException(status_code=409,
                            detail="recording is in use (being recorded or replayed); stop it first")
    try:
        manager.recordings.delete(recording_id)
    except RecordingError as exc:
        status = 404 if "not found" in str(exc) or "invalid" in str(exc) else 409
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    return {"deleted": recording_id}
