"""
Subjects, sessions, history and PDF reports (Phase 10).

Subjects   GET/POST /api/subjects, GET/PATCH/DELETE /api/subjects/{id}, GET /api/subjects/{id}/trend
Sessions   GET /api/sessions, GET /api/sessions/active, POST /api/sessions/start, POST /api/sessions/stop,
           POST /api/sessions/analyse (existing recording), GET/DELETE /api/sessions/{id},
           POST /api/sessions/{id}/reanalyse, GET /api/sessions/{id}/report.pdf
"""

from __future__ import annotations

import asyncio
import re

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from rehabsense.api.schemas import AnalyseRecordingRequest, SessionStart, SubjectCreate, SubjectUpdate
from rehabsense.core.sessions import EXERCISES, SessionConflict, SessionManager
from rehabsense.reports.pdf_report import build_session_report
from rehabsense.storage.database import Database, DatabaseError
from rehabsense.storage.recordings import RecordingError

router = APIRouter(tags=["sessions"])


def _db(request: Request) -> Database:
    return request.app.state.database


def _sessions(request: Request) -> SessionManager:
    return request.app.state.sessions


def _not_found_or_bad(exc: DatabaseError) -> HTTPException:
    status = 404 if "not found" in str(exc) else 400
    return HTTPException(status_code=status, detail=str(exc))


# ------------------------------------------------------------------ subjects
@router.get("/subjects")
def list_subjects(request: Request) -> list[dict]:
    return _db(request).list_subjects()


@router.post("/subjects")
def create_subject(body: SubjectCreate, request: Request) -> dict:
    try:
        return _db(request).create_subject(body.code, body.display_name, body.notes)
    except DatabaseError as exc:
        raise _not_found_or_bad(exc) from exc


@router.get("/subjects/{subject_id}")
def get_subject(subject_id: int, request: Request) -> dict:
    try:
        return _db(request).get_subject(subject_id)
    except DatabaseError as exc:
        raise _not_found_or_bad(exc) from exc


@router.patch("/subjects/{subject_id}")
def update_subject(subject_id: int, body: SubjectUpdate, request: Request) -> dict:
    try:
        return _db(request).update_subject(subject_id, body.display_name, body.notes)
    except DatabaseError as exc:
        raise _not_found_or_bad(exc) from exc


@router.delete("/subjects/{subject_id}")
def delete_subject(subject_id: int, request: Request) -> dict:
    try:
        _db(request).delete_subject(subject_id)
    except DatabaseError as exc:
        raise _not_found_or_bad(exc) from exc
    return {"deleted": subject_id, "note": "sessions of this subject are kept without a subject"}


@router.get("/subjects/{subject_id}/trend")
def subject_trend(subject_id: int, request: Request) -> dict:
    try:
        subject = _db(request).get_subject(subject_id)
    except DatabaseError as exc:
        raise _not_found_or_bad(exc) from exc
    return {"subject": subject, "sessions": _db(request).subject_trend(subject_id)}


# ------------------------------------------------------------------ sessions
@router.get("/sessions/exercises")
def exercises() -> list[str]:
    return list(EXERCISES)


@router.get("/sessions")
def list_sessions(request: Request, subject_id: int | None = None, limit: int = 200) -> list[dict]:
    return _db(request).list_sessions(subject_id, max(1, min(limit, 1000)))


@router.get("/sessions/active")
def active_session(request: Request) -> dict:
    return _sessions(request).status()


@router.post("/sessions/start")
async def start_session(body: SessionStart, request: Request) -> dict:
    try:
        return await _sessions(request).start(body.subject_code, body.exercise, body.notes)
    except SessionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise _not_found_or_bad(exc) from exc


@router.post("/sessions/stop")
async def stop_session(request: Request) -> dict:
    try:
        return await _sessions(request).stop()
    except SessionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/sessions/analyse")
async def analyse_recording(body: AnalyseRecordingRequest, request: Request) -> dict:
    try:
        return await _sessions(request).analyse_existing(body.recording_id, body.subject_code or None,
                                                         body.exercise, body.notes)
    except RecordingError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SessionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise _not_found_or_bad(exc) from exc


@router.get("/sessions/{session_id}")
def get_session(session_id: int, request: Request, metrics: bool = True) -> dict:
    try:
        return _db(request).get_session(session_id, include_metrics=metrics)
    except DatabaseError as exc:
        raise _not_found_or_bad(exc) from exc


@router.delete("/sessions/{session_id}")
def delete_session(session_id: int, request: Request) -> dict:
    active = _sessions(request).active
    if active and active["session_id"] == session_id:
        raise HTTPException(status_code=409, detail="stop the session before deleting it")
    try:
        _db(request).delete_session(session_id)
    except DatabaseError as exc:
        raise _not_found_or_bad(exc) from exc
    return {"deleted": session_id, "note": "the raw recording file is kept (delete it on the Recordings page)"}


@router.post("/sessions/{session_id}/reanalyse")
async def reanalyse_session(session_id: int, request: Request) -> dict:
    try:
        return await _sessions(request).reanalyse(session_id)
    except SessionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise _not_found_or_bad(exc) from exc


@router.get("/sessions/{session_id}/report.pdf")
async def session_report(session_id: int, request: Request) -> Response:
    db = _db(request)
    try:
        session = db.get_session(session_id, include_metrics=True)
    except DatabaseError as exc:
        raise _not_found_or_bad(exc) from exc
    if session["status"] != "completed" or not session.get("metrics"):
        raise HTTPException(status_code=409, detail=f"session {session_id} has no analysis results "
                                                    f"(status: {session['status']})")
    trend = db.subject_trend(session["subject_id"]) if session.get("subject_id") else None
    pdf = await asyncio.to_thread(build_session_report, session, trend)
    code = re.sub(r"[^A-Za-z0-9_-]", "", session.get("subject_code") or "nosubject")
    filename = f"RehabSense_session{session_id}_{code}.pdf"
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{filename}"'})
