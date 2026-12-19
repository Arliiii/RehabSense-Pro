"""
SessionManager: measurement sessions (Phase 10).

A session = one exercise of one subject:

    start  -> subject is looked up / created, live counters are reset and a
              recording of the raw stream is started (data\\recordings)
    stop   -> the recording is closed, the complete recording is analysed
              OFFLINE (same pipeline, full session) and the results are stored
              in SQLite. The PDF report is generated from these results.

If the data source stops during a session (replay finished, simulation
stopped, ESP32 disconnected and acquisition stopped), the recording is closed
and the session is finalised automatically.

An existing recording or dataset can also be analysed into a session later
(Recordings page -> "Analyse").
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from rehabsense.analysis.offline import AnalysisError, analyse_recording
from rehabsense.core.acquisition import AcquisitionConflict, AcquisitionManager
from rehabsense.storage.database import Database, DatabaseError, now_iso
from rehabsense.storage.recordings import RecordingError, RecordingStore

logger = logging.getLogger("rehabsense.sessions")

EXERCISES = (
    "Wrist flexion/extension",
    "Grip and release",
    "Combined wrist + grip",
    "Hold / steadiness",
    "Free movement",
)


def summarise(metrics: dict[str, Any]) -> dict[str, Any]:
    """Key numbers of a session, used for history lists and trend charts."""
    rom = metrics.get("rom") or {}
    reps = metrics.get("repetitions") or {}
    smooth = metrics.get("smoothness") or {}
    stab = metrics.get("stability") or {}
    grip = metrics.get("grip") or {}
    band = ((metrics.get("spectrum") or {}).get("band")) or {}
    corr = metrics.get("correlation") or {}
    cal = metrics.get("calibration") or {}
    return {
        "duration_s": metrics.get("duration_s"),
        "max_flexion_deg": rom.get("max_flexion_deg"),
        "max_extension_deg": rom.get("max_extension_deg"),
        "total_arc_deg": rom.get("total_arc_deg"),
        "flexion_reps": reps.get("flexion"),
        "extension_reps": reps.get("extension"),
        "grip_reps": reps.get("grip"),
        "sparc_mean": smooth.get("sparc_mean"),
        "hold_angle_sd_deg": stab.get("angle_sd_deg"),
        "hold_velocity_rms_dps": stab.get("velocity_rms_dps"),
        "grip_peak_pct": grip.get("peak_pct"),
        "grip_rep_peak_mean_pct": grip.get("rep_peak_mean_pct"),
        "grip_scale": grip.get("scale"),
        "osc_peak_hz": band.get("peak_hz"),
        "osc_amplitude_deg": band.get("angle_amplitude_deg"),
        "osc_distinct_peak": band.get("distinct_peak"),
        "corr_lag_s": corr.get("lag_s") if corr.get("available") else None,
        "corr_r_peak": corr.get("r_peak") if corr.get("available") else None,
        "link_quality_pct": (metrics.get("link") or {}).get("link_quality_pct"),
        "rest_calibrated": cal.get("rest_calibrated"),
    }


class SessionConflict(RuntimeError):
    """Action not possible in the current state (HTTP 409)."""


class SessionManager:
    def __init__(self, db: Database, acquisition: AcquisitionManager, store: RecordingStore) -> None:
        self.db = db
        self.acquisition = acquisition
        self.store = store
        self.active: dict[str, Any] | None = None
        self._finalising: dict[int, asyncio.Task] = {}
        acquisition.add_recording_listener(self._on_recording_closed)
        interrupted = db.mark_interrupted()
        if interrupted:
            logger.warning("%d session(s) were interrupted by a server stop (marked failed)", interrupted)

    # ------------------------------------------------------------ live sessions
    async def start(self, subject_code: str, exercise: str, notes: str = "") -> dict:
        if self.active is not None:
            raise SessionConflict(f"session {self.active['session_id']} is already running")
        acq = self.acquisition
        if not acq.running or acq.source is None:
            raise SessionConflict("start a data source (simulation, replay or hardware) first")
        if acq.recorder is not None:
            raise SessionConflict("a manual recording is active - stop it before starting a session")
        subject = self.db.get_or_create_subject(subject_code)
        source = acq.source.describe()
        session = self.db.create_session(
            subject_id=subject["id"], exercise=exercise, notes=notes, status="recording",
            source=acq.source.name, is_simulated=acq.is_simulated, scenario=source.get("scenario"))
        try:
            rec = acq.start_recording(label=f"session{session['id']}_{subject['code']}")
        except AcquisitionConflict as exc:
            self.db.delete_session(session["id"])
            raise SessionConflict(str(exc)) from exc
        self.db.update_session(session["id"], recording_id=rec["id"])
        acq.reset_analysis()
        self.active = {"session_id": session["id"], "recording_id": rec["id"],
                       "subject_code": subject["code"], "exercise": exercise,
                       "started": time.perf_counter(), "started_at": session["started_at"]}
        logger.info("Session %d started (subject %s, %s)", session["id"], subject["code"], exercise)
        return self.status()

    async def stop(self) -> dict:
        if self.active is None:
            raise SessionConflict("no session is running")
        session_id = self.active["session_id"]
        if self.acquisition.recorder is not None and self.acquisition.recorder.id == self.active["recording_id"]:
            self.acquisition.stop_recording()          # triggers _on_recording_closed
        else:
            self._on_recording_closed(self.active["recording_id"], "stopped_by_user")
        task = self._finalising.get(session_id)
        if task is not None:
            await task
        return self.db.get_session(session_id)

    def _on_recording_closed(self, recording_id: str, reason: str) -> None:
        active = self.active
        if active is None or active["recording_id"] != recording_id:
            return
        self.active = None
        session_id = active["session_id"]
        self._finalising[session_id] = asyncio.get_running_loop().create_task(
            self._finalise(session_id, recording_id, reason))

    async def _finalise(self, session_id: int, recording_id: str, reason: str) -> dict:
        try:
            self.db.update_session(session_id, status="analysing", ended_at=now_iso())
            try:
                metrics = await asyncio.to_thread(analyse_recording, self.store, recording_id)
            except (AnalysisError, RecordingError, OSError, ValueError) as exc:
                logger.warning("Session %d analysis failed: %s", session_id, exc)
                return self.db.update_session(session_id, status="failed", error=str(exc))
            metrics["end_reason"] = reason
            session = self.db.update_session(session_id, status="completed",
                                              duration_s=metrics["duration_s"],
                                              summary=summarise(metrics), metrics=metrics)
            logger.info("Session %d completed (%.1f s, %s)", session_id, metrics["duration_s"], reason)
            await self.acquisition.broadcaster.broadcast(
                {"type": "events", "events": [{"kind": "session_completed", "id": session_id}]})
            return session
        finally:
            self._finalising.pop(session_id, None)

    def status(self) -> dict:
        active = self.active
        if active is None:
            return {"active": False}
        return {"active": True, "session_id": active["session_id"], "subject_code": active["subject_code"],
                "exercise": active["exercise"], "recording_id": active["recording_id"],
                "started_at": active["started_at"],
                "elapsed_s": round(time.perf_counter() - active["started"], 1)}

    # ------------------------------------------------------------ offline sessions
    async def analyse_existing(self, recording_id: str, subject_code: str | None, exercise: str,
                               notes: str = "") -> dict:
        info = self.store.get(recording_id)            # RecordingError if missing
        if self.acquisition.is_recording_in_use(recording_id) and self.acquisition.recorder is not None \
                and self.acquisition.recorder.id == recording_id:
            raise SessionConflict("this recording is still being written")
        subject_id = self.db.get_or_create_subject(subject_code)["id"] if subject_code else None
        session = self.db.create_session(
            subject_id=subject_id, exercise=exercise, notes=notes, status="analysing",
            source=info.source.get("name"), is_simulated=info.is_simulated, scenario=info.scenario,
            recording_id=recording_id, started_at=info.created_at)
        return await self._finalise(session["id"], recording_id, "analysed_from_recording")

    async def reanalyse(self, session_id: int) -> dict:
        session = self.db.get_session(session_id)
        if self.active is not None and self.active["session_id"] == session_id:
            raise SessionConflict("the session is still running")
        if not session["recording_id"]:
            raise DatabaseError("this session has no recording")
        return await self._finalise(session_id, session["recording_id"], "reanalysed")
