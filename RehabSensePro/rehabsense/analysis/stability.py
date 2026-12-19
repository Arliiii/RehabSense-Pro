"""
Movement stability during holds (Phase 6).

A HOLD is a period where the voluntary movement is (almost) still:
the 2 Hz low-pass filtered angular velocity stays below hold_velocity_dps
for at least hold_min_duration_s. Using the low-passed velocity means that a
small fast oscillation does not hide the hold - it is measured inside it.

For every hold we report
    mean angle          where the hand was held (deg)
    angle SD            variability of the angle around its mean (deg)
    velocity RMS        residual angular velocity, unfiltered (deg/s)

Lower SD / RMS = steadier hold. These are measurement values for comparison
between sessions; there is no "normal" threshold.
"""

from __future__ import annotations

import numpy as np
from scipy import signal

from rehabsense.analysis.signals import finite_or_none, to_uniform
from rehabsense.config import CONFIG


def find_holds(t: np.ndarray, angle: np.ndarray, velocity: np.ndarray,
               fs: float | None = None) -> list[dict]:
    cfg = CONFIG.analysis
    fs = fs or CONFIG.sampling.sample_rate_hz
    tu, a = to_uniform(t, angle, fs)
    _, v = to_uniform(t, velocity, fs)
    if v.size < 50:
        return []
    sos = signal.butter(2, 2.0, btype="low", fs=fs, output="sos")
    v_slow = signal.sosfiltfilt(sos, v) if v.size > 30 else v
    still = np.abs(v_slow) < cfg.hold_velocity_dps
    min_len = int(cfg.hold_min_duration_s * fs)
    holds = []
    i, n = 0, still.size
    while i < n:
        if not still[i]:
            i += 1
            continue
        j = i
        while j < n and still[j]:
            j += 1
        if j - i >= min_len:
            seg_a, seg_v = a[i:j], v[i:j]
            holds.append({
                "start_s": round(float(tu[i]), 3),
                "duration_s": round((j - i) / fs, 3),
                "mean_angle_deg": round(float(np.mean(seg_a)), 2),
                "angle_sd_deg": round(float(np.std(seg_a)), 3),
                "velocity_rms_dps": round(float(np.sqrt(np.mean(seg_v ** 2))), 3),
            })
        i = j
    return holds


def summarise_holds(holds: list[dict]) -> dict:
    if not holds:
        return {"holds": 0, "hold_time_s": 0.0, "angle_sd_deg": None, "velocity_rms_dps": None,
                "away_from_neutral": {"holds": 0, "angle_sd_deg": None, "velocity_rms_dps": None}}
    weights = np.array([h["duration_s"] for h in holds])
    sd = np.array([h["angle_sd_deg"] for h in holds])
    rms = np.array([h["velocity_rms_dps"] for h in holds])
    away = [h for h in holds if abs(h["mean_angle_deg"]) >= CONFIG.analysis.rep_start_deg]
    away_info = {"holds": len(away), "angle_sd_deg": None, "velocity_rms_dps": None}
    if away:
        w = np.array([h["duration_s"] for h in away])
        away_info["angle_sd_deg"] = finite_or_none(np.average([h["angle_sd_deg"] for h in away], weights=w), 3)
        away_info["velocity_rms_dps"] = finite_or_none(np.average([h["velocity_rms_dps"] for h in away], weights=w), 3)
    return {
        "holds": len(holds),
        "hold_time_s": round(float(weights.sum()), 2),
        "angle_sd_deg": finite_or_none(np.average(sd, weights=weights), 3),
        "velocity_rms_dps": finite_or_none(np.average(rms, weights=weights), 3),
        "away_from_neutral": away_info,
    }
