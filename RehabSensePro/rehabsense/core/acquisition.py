"""
AcquisitionManager: connects a data source to the processing pipeline and the dashboard.

    SensorSource --RawLine--> PacketParser --SensorPacket--> SequenceTracker
        --> ProcessingPipeline --ProcessedSample--> batch --> Broadcaster (WebSocket)

Two asyncio tasks run while acquisition is active:
    _consume_loop  reads lines from the source as fast as they arrive
    _publish_loop  every 40 ms sends the collected samples to the dashboard,
                   and every 1 s sends a status message (rates, errors, link quality)

Only one source is active at a time. Switching mode = stop() then start().

Calibration (Phase 5): a rest window (gyro bias, neutral position, grip rest
level) and an optional max-grip window are collected from the live stream.
The calibration stays active when the data source is restarted, and is
cleared when a different kind of source is started.

Live analysis (Phases 6-8): every processed sample also goes to the
LiveAnalysisEngine (repetitions, ROM); once per second its snapshot
(spectrum, correlation, stability) is broadcast as an "analysis" message.

Recording (Phase 2): while a recording is active, every raw line received from
the source (including corrupted lines and log lines) is written to a .jsonl
file, together with its arrival time and, for the simulator, the ground truth.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections import Counter, deque
from typing import Any

from rehabsense.analysis.engine import LiveAnalysisEngine
from rehabsense.config import APP_VERSION, CONFIG, RECORDINGS_DIR
from rehabsense.core.broadcaster import Broadcaster
from rehabsense.models import DeviceInfo, LogLine, SensorPacket
from rehabsense.processing.calibration import Calibration, CalibrationError
from rehabsense.processing.pipeline import ProcessingPipeline
from rehabsense.protocol.parser import PacketParser, ParseError
from rehabsense.protocol.schema import PROTOCOL_VERSION
from rehabsense.protocol.sequence import SequenceStatus, SequenceTracker
from rehabsense.sources.base import RawLine, SensorSource, SourceState
from rehabsense.sources.replay import ReplaySource
from rehabsense.sources.scenarios import customise_scenario, get_scenario
from rehabsense.sources.serial_source import SerialSource
from rehabsense.sources.wifi_source import WifiSource
from rehabsense.sources.simulated import SimulatedSource
from rehabsense.storage.recordings import RecordingError, RecordingStore, RecordingWriter

logger = logging.getLogger("rehabsense.acquisition")

LOG_HISTORY = 50
ERROR_HISTORY = 20


class AcquisitionConflict(RuntimeError):
    """Raised when an action is not possible in the current state (HTTP 409)."""


class AcquisitionManager:
    def __init__(self, broadcaster: Broadcaster, recordings: RecordingStore | None = None) -> None:
        self.broadcaster = broadcaster
        self.recordings = recordings or RecordingStore(RECORDINGS_DIR)
        self.recorder: RecordingWriter | None = None
        self._recorder_start: float = 0.0
        self.last_recording: dict | None = None
        self.parser = PacketParser()
        self.source: SensorSource | None = None
        self._consume_task: asyncio.Task | None = None
        self._publish_task: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self.calibration = Calibration()
        self.calibration_message: dict | None = None
        self.analysis = LiveAnalysisEngine()
        self.last_analysis: dict | None = None
        self._recording_listeners: list = []
        self._reset_run_state()

    # ------------------------------------------------------------ properties
    @property
    def running(self) -> bool:
        return self._consume_task is not None and not self._consume_task.done()

    @property
    def mode(self) -> str | None:
        return self.source.name if self.source else None

    # ------------------------------------------------------------ control
    async def start_simulation(self, scenario_key: str | None = None, seed: int | None = None,
                               **overrides: Any) -> dict:
        scenario = get_scenario(scenario_key or CONFIG.simulation.default_scenario)
        scenario = customise_scenario(scenario, **overrides)
        return await self.start(SimulatedSource(scenario, seed=seed))

    async def start_replay(self, recording_id: str, speed: float = 1.0, loop: bool = False) -> dict:
        info = self.recordings.get(recording_id)          # raises RecordingError if missing
        return await self.start(ReplaySource(self.recordings, info, speed=speed, loop=loop))

    async def start_hardware(self, port: str | None = None, baud_rate: int | None = None,
                             reset_on_connect: bool | None = None) -> dict:
        """Start hardware mode: ESP32 on a COM port (or a pyserial URL such as socket://...)."""
        if not port:
            raise ValueError("select a serial port (e.g. COM3) for hardware mode")
        return await self.start(SerialSource(port, baud_rate=baud_rate,
                                             reset_on_connect=reset_on_connect))

    async def start_wifi(self, mode: str = "connect", host: str | None = None,
                         port: int | None = None) -> dict:
        """Start hardware mode over WiFi/TCP (same packets, same parser as USB)."""
        return await self.start(WifiSource(mode, host, port))

    async def start(self, source: SensorSource) -> dict:
        async with self._lock:
            await self._stop_unlocked()
            if self.calibration.source is not None and self.calibration.source != source.name:
                self.calibration = Calibration()
                self.calibration_message = {"ok": True, "message":
                                            "calibration cleared because the data source type changed"}
            self._reset_run_state()
            self.analysis.reset_session()
            self.last_analysis = None
            self.source = source
            await source.start()
            self._consume_task = asyncio.create_task(self._consume_loop(source),
                                                     name="rehabsense-consume")
            self._publish_task = asyncio.create_task(self._publish_loop(),
                                                     name="rehabsense-publish")
            logger.info("Acquisition started: %s", source.describe())
        await self.broadcaster.broadcast({"type": "status", **self.status()})
        return self.status()

    async def stop(self) -> dict:
        async with self._lock:
            await self._stop_unlocked()
        await self.broadcaster.broadcast({"type": "status", **self.status()})
        return self.status()

    async def _stop_unlocked(self) -> None:
        self._close_recording("acquisition_stopped")
        if self.source is not None:
            await self.source.stop()
        for task in (self._consume_task, self._publish_task):
            if task is not None and not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        if self._consume_task is not None:
            await self._flush()  # deliver the last samples
        self._consume_task = None
        self._publish_task = None

    # ------------------------------------------------------------ state
    def _reset_run_state(self) -> None:
        self.tracker = SequenceTracker()
        self.pipeline = ProcessingPipeline(calibration=self.calibration)
        self.parse_errors: Counter[str] = Counter()
        self.log_lines: deque[str] = deque(maxlen=LOG_HISTORY)
        self.recent_errors: deque[dict] = deque(maxlen=ERROR_HISTORY)
        self.device_info: DeviceInfo | None = None
        self.last_sample: dict | None = None
        self.last_error: str | None = None
        self.started_at: float | None = time.time()
        self._pending_samples: list[dict] = []
        self._pending_host_times: list[float] = []
        self._pending_events: list[dict] = []
        self.pipeline_latency_ms: float | None = None   # arrival on host -> handed to broadcaster
        self._last_packet_host_time: float | None = None
        self._rate_window_start = time.perf_counter()
        self._rate_window_count = 0
        self.effective_rate_hz = 0.0
        self.lines_received = 0

    # ------------------------------------------------------------ loops
    async def _consume_loop(self, source: SensorSource) -> None:
        try:
            async for raw in source.lines():
                self.lines_received += 1
                if self.recorder is not None:
                    self._record(raw)
                self._handle_line(raw.text, raw.host_time)
            # A finite source (replay) ended normally.
            if source.state is SourceState.FINISHED:
                self._pending_events.append({"kind": "finished", "source": source.name})
                self._close_recording("source_finished")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - keep the server alive, report the error
            logger.exception("Acquisition source failed")
            self.last_error = f"{type(exc).__name__}: {exc}"
            source.state = SourceState.ERROR
            self._close_recording("source_error")

    # ------------------------------------------------------------ recording
    def start_recording(self, label: str | None = None) -> dict:
        if not self.running or self.source is None:
            raise AcquisitionConflict("start a data source before recording")
        if self.recorder is not None:
            raise AcquisitionConflict(f"already recording to '{self.recorder.id}'")
        metadata = dict(self.source.metadata())
        if self.is_simulated:
            metadata["is_simulated"] = True     # e.g. tools/fake_esp32.py over a serial link
        self.recorder = self.recordings.create_writer(
            metadata, sample_rate_hz=CONFIG.sampling.sample_rate_hz,
            protocol_version=PROTOCOL_VERSION, app_version=APP_VERSION, label=label,
            extra={"calibration": self.calibration.to_dict()})
        self._recorder_start = time.perf_counter()
        self._recording_label = label
        if self.device_info is not None:
            # The hello message was received before recording started; keep it in the file.
            d = self.device_info
            hello = {"v": d.protocol_version, "type": "hello", "device": d.device,
                     "firmware": d.firmware, "sample_rate_hz": d.sample_rate_hz,
                     "accel_range_g": d.accel_range_g, "gyro_range_dps": d.gyro_range_dps,
                     **d.extra}
            self.recorder.write(json.dumps({k: v for k, v in hello.items() if v is not None}), 0.0)
        logger.info("Recording started: %s", self.recorder.path)
        self._pending_events.append({"kind": "recording_started", "id": self.recorder.id})
        return self.recording_status()

    def stop_recording(self) -> dict:
        if self.recorder is None:
            raise AcquisitionConflict("no recording is active")
        self._close_recording("stopped_by_user")
        return self.recording_status()

    def _record(self, raw: RawLine) -> None:
        assert self.recorder is not None
        self.recorder.write(raw.text, raw.host_time - self._recorder_start, raw.truth)

    def _close_recording(self, reason: str) -> None:
        if self.recorder is None:
            return
        writer, self.recorder = self.recorder, None
        try:
            writer.close(reason)
            info = self.recordings.get(writer.id)
            self.last_recording = info.to_dict()
            logger.info("Recording saved: %s (%d entries, %.1f s, %s)",
                        writer.path, info.entries, info.duration_s, reason)
        except (OSError, RecordingError) as exc:
            logger.exception("Could not finalise recording")
            self.last_recording = {"id": writer.id, "error": str(exc)}
        self._pending_events.append({"kind": "recording_saved", "id": writer.id, "reason": reason})
        for listener in list(self._recording_listeners):
            try:
                listener(writer.id, reason)
            except Exception:  # noqa: BLE001 - a listener must never break acquisition
                logger.exception("recording listener failed")

    def add_recording_listener(self, callback) -> None:
        """callback(recording_id, reason) is called whenever a recording is closed."""
        self._recording_listeners.append(callback)

    def recording_status(self) -> dict:
        if self.recorder is not None:
            return {
                "active": True,
                "id": self.recorder.id,
                "elapsed_s": round(time.perf_counter() - self._recorder_start, 1),
                "entries": self.recorder.entries,
                "size_bytes": self.recorder.size_bytes,
                "max_duration_s": CONFIG.recording.max_duration_s,
            }
        return {"active": False, "last": self.last_recording,
                "max_duration_s": CONFIG.recording.max_duration_s}

    def is_recording_in_use(self, recording_id: str) -> bool:
        """True if the file is being written or replayed (cannot be deleted on Windows)."""
        if self.recorder is not None and self.recorder.id == recording_id:
            return True
        return (self.running and isinstance(self.source, ReplaySource)
                and self.source.recording_id == recording_id)

    def _handle_line(self, text: str, host_time: float) -> None:
        result = self.parser.parse(text, host_time=host_time)

        if isinstance(result, SensorPacket):
            seq = self.tracker.check(result)
            if not seq.accepted:
                return
            if seq.status in (SequenceStatus.GAP, SequenceStatus.RESET):
                self._pending_events.append({
                    "kind": seq.status.value, "sequence": result.sequence,
                    "missing": seq.missing, "segment": seq.segment})
            sample = self.pipeline.process(result, seq).to_dict()
            if self.pipeline.calibration_ready():
                self._finish_calibration()
            self.analysis.update(sample)
            self._pending_samples.append(sample)
            self._pending_host_times.append(host_time)
            self.last_sample = sample
            self._last_packet_host_time = host_time
            self._rate_window_count += 1
        elif isinstance(result, ParseError):
            self.parse_errors[result.code.value] += 1
            self.recent_errors.append({"code": result.code.value, "message": result.message,
                                       "line": result.line[:120]})
        elif isinstance(result, DeviceInfo):
            self.device_info = result
            self._pending_events.append({"kind": "device_info", "device": result.device,
                                         "firmware": result.firmware})
        elif isinstance(result, LogLine) and result.text:
            self.log_lines.append(result.text)
            self._pending_events.append({"kind": "log", "text": result.text})

    async def _publish_loop(self) -> None:
        cfg = CONFIG.broadcast
        next_status = time.perf_counter()
        next_analysis = next_status + CONFIG.analysis.update_interval_s
        while True:
            await asyncio.sleep(cfg.batch_interval_s)
            await self._flush()
            now = time.perf_counter()
            if self.recorder is not None and \
                    now - self._recorder_start >= CONFIG.recording.max_duration_s:
                self._close_recording("max_duration_reached")
            if now >= next_status:
                if self.recorder is not None:
                    self.recorder.flush()
                self._update_rate(now)
                await self.broadcaster.broadcast({"type": "status", **self.status()})
                next_status = now + cfg.status_interval_s
            if now >= next_analysis:
                next_analysis = now + CONFIG.analysis.update_interval_s
                await self.publish_analysis()

    async def publish_analysis(self) -> dict:
        snapshot = self.analysis.snapshot()
        snapshot["calibration"] = self.calibration_status()
        self.last_analysis = snapshot
        await self.broadcaster.broadcast({"type": "analysis", **snapshot})
        return snapshot

    async def _flush(self) -> None:
        for rep in self.analysis.pop_new_repetitions():
            details = {k: v for k, v in rep.items() if k != "kind"}
            self._pending_events.append({"kind": "repetition", "rep_type": rep["kind"], **details})
        if self._pending_events:
            events, self._pending_events = self._pending_events, []
            await self.broadcaster.broadcast({"type": "events", "events": events})
        while self._pending_samples:
            size = CONFIG.broadcast.max_batch_samples
            batch = self._pending_samples[:size]
            times = self._pending_host_times[:size]
            del self._pending_samples[:len(batch)]
            del self._pending_host_times[:len(batch)]
            # Latency inside the server: from line arrival to hand-over for sending.
            now = time.perf_counter()
            oldest_ms = (now - times[0]) * 1000.0 if times else 0.0
            newest_ms = (now - times[-1]) * 1000.0 if times else 0.0
            self.pipeline_latency_ms = round(newest_ms, 1)
            await self.broadcaster.broadcast({
                "type": "samples",
                "latency_ms": {"oldest": round(oldest_ms, 1), "newest": round(newest_ms, 1)},
                "samples": batch,
            })

    def _update_rate(self, now: float) -> None:
        elapsed = now - self._rate_window_start
        if elapsed > 0:
            self.effective_rate_hz = self._rate_window_count / elapsed
        self._rate_window_start = now
        self._rate_window_count = 0

    # ------------------------------------------------------------ calibration
    def start_calibration(self, kind: str, duration_s: float | None = None) -> dict:
        if not self.running:
            raise AcquisitionConflict("start a data source before calibrating")
        if self.pipeline.collector.active:
            raise AcquisitionConflict("a calibration is already in progress")
        if kind == "max_grip" and not self.calibration.rest_calibrated:
            raise AcquisitionConflict("do the rest calibration first (it defines the grip rest level)")
        self.pipeline.collector.begin(kind, duration_s)
        self.calibration_message = None
        self._pending_events.append({"kind": "calibration_started", "type": kind})
        return self.calibration_status()

    def cancel_calibration(self) -> dict:
        self.pipeline.collector.cancel()
        return self.calibration_status()

    def reset_calibration(self) -> dict:
        self.pipeline.collector.cancel()
        self.calibration = Calibration()
        self.pipeline.calibration = self.calibration
        self.calibration_message = {"ok": True, "message": "calibration reset"}
        return self.calibration_status()

    def _finish_calibration(self) -> None:
        kind = self.pipeline.collector.window.kind if self.pipeline.collector.window else "rest"
        try:
            new = self.pipeline.collector.finish(self.calibration,
                                                 self.source.name if self.source else None)
        except CalibrationError as exc:
            self.calibration_message = {"ok": False, "kind": kind, "message": str(exc)}
            self._pending_events.append({"kind": "calibration_failed", "type": kind, "message": str(exc)})
            return
        neutral_shift = new.neutral_pitch_deg - self.calibration.neutral_pitch_deg
        self.calibration = new
        self.pipeline.calibration = new
        self.calibration_message = {"ok": True, "kind": kind,
                                    "message": f"{kind.replace('_', ' ')} calibration done",
                                    "details": self.pipeline.collector.last_result}
        self._pending_events.append({"kind": "calibration_done", "type": kind,
                                     "details": self.pipeline.collector.last_result})
        if kind == "rest" and abs(neutral_shift) > 0.5:
            # Angles are now relative to a new neutral position: restart ROM extremes.
            self.analysis.rom.reset()

    def calibration_status(self) -> dict:
        return {**self.calibration.to_dict(),
                "in_progress": self.pipeline.collector.progress(),
                "message": self.calibration_message}

    def reset_analysis(self) -> dict:
        self.analysis.reset_session()
        self.last_analysis = None
        return {"ok": True}

    # ------------------------------------------------------------ status
    def link_state(self) -> str:
        if self.source is None or not self.running:
            if self.source is not None and self.source.state is SourceState.ERROR:
                return "error"
            if self.source is not None and self.source.state is SourceState.FINISHED:
                return "finished"
            return "stopped"
        if self._last_packet_host_time is None:
            return "waiting"
        silent_for = time.perf_counter() - self._last_packet_host_time
        return "stalled" if silent_for > CONFIG.serial.stall_timeout_s else "streaming"

    def status(self) -> dict:
        device = None
        if self.device_info is not None:
            d = self.device_info
            device = {"device": d.device, "firmware": d.firmware,
                      "sample_rate_hz": d.sample_rate_hz, "accel_range_g": d.accel_range_g,
                      "gyro_range_dps": d.gyro_range_dps, "extra": d.extra}
        return {
            "running": self.running,
            "mode": self.mode,
            "is_simulated": self.is_simulated,
            "link_state": self.link_state(),
            "source": self.source.describe() if self.source else None,
            "device": device,
            "effective_rate_hz": round(self.effective_rate_hz, 1),
            "target_rate_hz": CONFIG.sampling.sample_rate_hz,
            "lines_received": self.lines_received,
            "sequence": self.tracker.stats(),
            "parse_errors": dict(self.parse_errors),
            "parse_errors_total": sum(self.parse_errors.values()),
            "recent_errors": list(self.recent_errors)[-5:],
            "log_lines": list(self.log_lines)[-10:],
            "last_sample": self.last_sample,
            "last_error": self.last_error,
            "clients": self.broadcaster.client_count,
            "pipeline_latency_ms": self.pipeline_latency_ms,
            "recording": self.recording_status(),
            "calibration": {"rest_calibrated": self.calibration.rest_calibrated,
                            "grip_scale": self.calibration.grip_scale,
                            "in_progress": self.pipeline.collector.progress()},
        }

    @property
    def is_simulated(self) -> bool:
        """True for the simulator, replays of simulated data, and fake devices
        that announce "simulated": true in their hello message (tools/fake_esp32.py)."""
        if self.source is None:
            return False
        if self.source.is_simulated:
            return True
        return bool(self.device_info is not None and self.device_info.extra.get("simulated"))
