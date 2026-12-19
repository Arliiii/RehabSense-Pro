"""
Offline (full-session) analysis of a recording (Phases 6-8, 10, 12).

The raw lines of a recording are passed through EXACTLY the same parser,
sequence tracker and processing pipeline as live data, with the calibration
that was active when the session was recorded. Then the analysis functions
are applied to the complete session instead of a sliding window.

The result is a plain dict that is stored in the database (sessions.metrics)
and used by the PDF report. If the recording contains simulator ground truth,
a "validation" section compares the measured angle with the true angle.
"""

from __future__ import annotations

from typing import Any, Iterable

import numpy as np

from rehabsense.analysis.correlation import analyse_correlation
from rehabsense.analysis.repetitions import RepetitionCounter
from rehabsense.analysis.rom import rom_from_array
from rehabsense.analysis.signals import finite_or_none
from rehabsense.analysis.spectrum import analyse_spectrum
from rehabsense.analysis.stability import find_holds, summarise_holds
from rehabsense.config import CONFIG
from rehabsense.models import SensorPacket
from rehabsense.processing.calibration import Calibration
from rehabsense.processing.pipeline import ProcessingPipeline
from rehabsense.protocol.parser import PacketParser, ParseError
from rehabsense.protocol.sequence import SequenceTracker
from rehabsense.storage.recordings import RecordingStore

SERIES_RATE_HZ = 20.0         # time series stored for plots (decimated, for display only)
MAX_SERIES_POINTS = 12000


class AnalysisError(ValueError):
    """The recording contains no usable sensor data."""


def analyse_lines(lines: Iterable[tuple[str, dict | None]], calibration: Calibration | dict | None = None,
                  sample_rate_hz: float = CONFIG.sampling.sample_rate_hz) -> dict[str, Any]:
    """Analyse an iterable of (raw line, ground truth or None)."""
    if not isinstance(calibration, Calibration):
        calibration = Calibration.from_dict(calibration)
    parser, tracker = PacketParser(), SequenceTracker()
    pipeline = ProcessingPipeline(sample_rate_hz=sample_rate_hz, calibration=calibration)
    counter = RepetitionCounter(sample_rate_hz)

    rows: list[tuple[float, float, float, float]] = []
    truth_angle: list[float] = []
    truth_idx: list[int] = []
    parse_errors = 0
    session_t = 0.0
    last_t: float | None = None

    for text, truth in lines:
        result = parser.parse(text)
        if isinstance(result, ParseError):
            parse_errors += 1
            continue
        if not isinstance(result, SensorPacket):
            continue
        seq = tracker.check(result)
        if not seq.accepted:
            continue
        sample = pipeline.process(result, seq)
        if last_t is not None and sample.t < last_t:
            counter.reset_state()            # device reset: restart detectors, keep counts
        elif last_t is not None:
            session_t += sample.t - last_t
        last_t = sample.t
        # Continuous session time (device resets would otherwise restart the clock)
        rows.append((session_t, sample.wrist_angle_deg, sample.wrist_velocity_dps, sample.grip_pct))
        counter.update(session_t, sample.wrist_angle_deg, sample.wrist_velocity_dps, sample.grip_pct)
        if truth and "wrist_angle_deg" in truth:
            truth_angle.append(float(truth["wrist_angle_deg"]))
            truth_idx.append(len(rows) - 1)

    if len(rows) < 50:
        raise AnalysisError("the recording contains fewer than 50 valid sensor samples")

    data = np.asarray(rows, dtype=float)
    t, angle, velocity, grip = data.T
    reps = counter.repetitions
    wrist_reps = [r for r in reps if r.kind != "grip"]
    grip_reps = [r for r in reps if r.kind == "grip"]
    sparc_values = [r.sparc for r in wrist_reps if r.sparc is not None]
    holds = find_holds(t, angle, velocity, sample_rate_hz)

    seq_stats = tracker.stats()
    result: dict[str, Any] = {
        "duration_s": round(float(t[-1] - t[0]), 2),
        "samples": int(len(rows)),
        "link": {"lost": seq_stats.get("lost"), "duplicates": seq_stats.get("duplicates"),
                 "resets": seq_stats.get("resets"), "parse_errors": parse_errors,
                 "link_quality_pct": seq_stats.get("link_quality_pct"),
                 "timing_warnings": seq_stats.get("timing_warnings")},
        "calibration": calibration.to_dict(),
        "rom": rom_from_array(angle, reps),
        "repetitions": {**counter.counts(), "items": [r.to_dict() for r in reps]},
        "smoothness": {
            "sparc_mean": finite_or_none(np.mean(sparc_values), 3) if sparc_values else None,
            "sparc_sd": finite_or_none(np.std(sparc_values), 3) if len(sparc_values) > 1 else None,
            "velocity_peaks_mean": finite_or_none(np.mean([r.velocity_peaks for r in wrist_reps]), 2)
            if wrist_reps else None,
            "peak_velocity_mean_dps": finite_or_none(np.mean([r.peak_velocity for r in wrist_reps]), 1)
            if wrist_reps else None,
        },
        "stability": summarise_holds(holds),
        "holds": holds[:200],
        "grip": {
            "scale": calibration.grip_scale,
            "peak_pct": finite_or_none(np.max(grip), 2),
            "mean_pct": finite_or_none(np.mean(grip), 2),
            "rep_peak_mean_pct": finite_or_none(np.mean([r.peak_value for r in grip_reps]), 2) if grip_reps else None,
            "rep_peak_sd_pct": finite_or_none(np.std([r.peak_value for r in grip_reps]), 2) if len(grip_reps) > 1 else None,
            "hold_mean_s": finite_or_none(np.mean([r.hold_s for r in grip_reps]), 2) if grip_reps else None,
            "rise_time_mean_s": finite_or_none(np.mean([r.rise_time_s for r in grip_reps if r.rise_time_s is not None]), 3)
            if any(r.rise_time_s is not None for r in grip_reps) else None,
        },
        "spectrum": analyse_spectrum(t, velocity, sample_rate_hz, max_points=200),
        "correlation": analyse_correlation(t, angle, grip, sample_rate_hz, max_points=201),
        "series": _series(t, angle, grip, velocity),
        "validation": None,
    }

    if truth_angle:
        measured = angle[np.asarray(truth_idx)]
        true = np.asarray(truth_angle)
        err = measured - true
        truth_counter = RepetitionCounter(sample_rate_hz)
        tt = t[np.asarray(truth_idx)]
        dt = 1.0 / sample_rate_hz
        true_velocity = np.gradient(true, dt) if true.size > 1 else np.zeros_like(true)
        for ti, a, v in zip(tt, true, true_velocity):
            truth_counter.update(float(ti), float(a), float(v), 0.0)
        tc = truth_counter.counts()
        result["validation"] = {
            "angle_rmse_deg": finite_or_none(np.sqrt(np.mean(err ** 2)), 3),
            "angle_mean_error_deg": finite_or_none(np.mean(err), 3),
            "angle_max_abs_error_deg": finite_or_none(np.max(np.abs(err)), 3),
            "true_max_flexion_deg": finite_or_none(max(np.max(true), 0.0), 2),
            "true_max_extension_deg": finite_or_none(max(-np.min(true), 0.0), 2),
            "true_flexion_reps": tc["flexion"],
            "true_extension_reps": tc["extension"],
            "samples_compared": int(true.size),
        }
    return result


def _series(t, angle, grip, velocity) -> dict:
    step = max(int(round(CONFIG.sampling.sample_rate_hz / SERIES_RATE_HZ)), 1)
    idx = np.arange(0, t.size, step)
    if idx.size > MAX_SERIES_POINTS:
        idx = np.linspace(0, t.size - 1, MAX_SERIES_POINTS).round().astype(int)
    return {
        "rate_hz": SERIES_RATE_HZ if idx.size < MAX_SERIES_POINTS else None,
        "t": [round(float(v), 2) for v in t[idx]],
        "wrist_angle_deg": [round(float(v), 2) for v in angle[idx]],
        "grip_pct": [round(float(v), 2) for v in grip[idx]],
        "wrist_velocity_dps": [round(float(v), 1) for v in velocity[idx]],
    }


def analyse_recording(store: RecordingStore, recording_id: str,
                      calibration: Calibration | dict | None = None) -> dict[str, Any]:
    info = store.get(recording_id)
    if calibration is None:
        calibration = info.header.get("calibration")
    lines = ((entry["line"], entry.get("truth")) for entry in store.iter_entries(recording_id))
    result = analyse_lines(lines, calibration, info.sample_rate_hz or CONFIG.sampling.sample_rate_hz)
    result["recording"] = {"id": info.id, "is_simulated": info.is_simulated,
                           "source": info.source.get("name"), "scenario": info.scenario,
                           "created_at": info.created_at}
    params = info.source.get("parameters")
    if params and result["validation"] is not None:
        motion = params.get("motion", {})
        result["validation"]["scenario_parameters"] = {
            k: motion.get(k) for k in ("flexion_deg", "extension_deg", "tremor_enabled",
                                        "tremor_frequency_hz", "tremor_amplitude_deg",
                                        "grip_follows_wrist", "grip_lag_s", "noise_scale")}
    return result
