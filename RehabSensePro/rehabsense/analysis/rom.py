"""
Range of motion (Phase 6).

Angles are the fused wrist angle relative to the calibrated neutral position:
positive = flexion, negative = extension.

    max flexion     largest positive angle
    max extension   largest negative angle (reported as a positive number)
    total arc       max flexion + max extension

Besides the absolute extremes (sensitive to a single outlier) we report the
mean and SD of the repetition peaks, which describe the typical excursion.

IMPORTANT limitation: one IMU on the hand measures the orientation of the HAND
relative to gravity, not the joint angle. The value equals the wrist angle
only if the forearm is fixed and horizontal and the sensor is mounted as
documented. Values are not clinically validated goniometer measurements.
"""

from __future__ import annotations

import numpy as np

from rehabsense.analysis.signals import finite_or_none


class RomTracker:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.max_angle: float | None = None
        self.min_angle: float | None = None

    def update(self, angle: float) -> None:
        if self.max_angle is None or angle > self.max_angle:
            self.max_angle = angle
        if self.min_angle is None or angle < self.min_angle:
            self.min_angle = angle

    def summary(self) -> dict:
        return rom_summary(self.max_angle, self.min_angle)


def rom_summary(max_angle: float | None, min_angle: float | None, reps: list | None = None) -> dict:
    flex = max(max_angle, 0.0) if max_angle is not None else None
    ext = max(-min_angle, 0.0) if min_angle is not None else None
    out = {
        "max_flexion_deg": finite_or_none(flex, 2),
        "max_extension_deg": finite_or_none(ext, 2),
        "total_arc_deg": finite_or_none(flex + ext, 2) if flex is not None and ext is not None else None,
    }
    if reps is not None:
        for kind in ("flexion", "extension"):
            peaks = [abs(r.peak_value) for r in reps if r.kind == kind]
            out[f"{kind}_rep_peak_mean_deg"] = finite_or_none(np.mean(peaks), 2) if peaks else None
            out[f"{kind}_rep_peak_sd_deg"] = finite_or_none(np.std(peaks), 2) if len(peaks) > 1 else None
    return out


def rom_from_array(angle: np.ndarray, reps: list | None = None) -> dict:
    angle = np.asarray(angle, dtype=float)
    if angle.size == 0:
        return rom_summary(None, None, reps)
    return rom_summary(float(np.max(angle)), float(np.min(angle)), reps)
