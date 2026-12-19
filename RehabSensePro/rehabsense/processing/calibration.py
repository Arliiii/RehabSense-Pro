"""
Calibration (Phase 5).

1) Rest calibration - the hand is held still in the neutral position for a few
   seconds. From that window we estimate:
       gyro bias          mean gyroscope reading (should be 0 deg/s at rest)
       neutral angles     mean fused pitch/roll; later angles are reported
                          relative to this position (0 deg = neutral)
       grip rest level    mean FSR reading without grip (offset)
   The window is rejected if the hand moved (standard deviation too large).

2) Max-grip calibration (optional) - the person squeezes as hard as is
   comfortable. The 95th percentile of the FSR reading becomes the top of the
   grip scale, so grip is then shown as "% of calibrated max grip".
   This is a RELATIVE scale for comparing sessions of the same person and
   sensor; it is not a force in newtons and not a clinical grip-strength test.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass

import numpy as np

from rehabsense.config import CONFIG


@dataclass
class Calibration:
    gyro_bias_dps: tuple[float, float, float] = (0.0, 0.0, 0.0)
    neutral_pitch_deg: float = 0.0
    neutral_roll_deg: float = 0.0
    grip_rest_pct: float = 0.0           # FSR % of ADC full scale at rest
    grip_max_pct: float | None = None    # FSR % of ADC full scale at max grip (None = not calibrated)
    rest_calibrated: bool = False
    rest_calibrated_at: float | None = None      # unix time
    max_grip_calibrated_at: float | None = None
    source: str | None = None            # source name the calibration was made with

    @property
    def grip_scale(self) -> str:
        return "pct_of_max_grip" if self.grip_max_pct is not None else "pct_of_adc"

    def grip_percent(self, fsr_pct: float) -> float:
        """Relative grip on the active scale (0 = rest)."""
        above_rest = fsr_pct - self.grip_rest_pct
        if self.grip_max_pct is not None:
            span = max(self.grip_max_pct - self.grip_rest_pct, 1e-6)
            return max(above_rest / span * 100.0, 0.0)
        return max(above_rest, 0.0)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["gyro_bias_dps"] = [round(v, 4) for v in self.gyro_bias_dps]
        data["grip_scale"] = self.grip_scale
        return data

    @classmethod
    def from_dict(cls, data: dict | None) -> "Calibration":
        if not data:
            return cls()
        known = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        if "gyro_bias_dps" in known:
            known["gyro_bias_dps"] = tuple(float(v) for v in known["gyro_bias_dps"])
        return cls(**known)


class CalibrationError(ValueError):
    """Calibration window was not usable (movement, no data, grip too weak)."""


@dataclass
class _Window:
    kind: str                 # "rest" or "max_grip"
    duration_s: float
    started: float
    rows: list


class CalibrationCollector:
    """Collects samples for a calibration window, then computes the result.

    The pipeline calls add() with UNCORRECTED (bias not removed) values.
    """

    def __init__(self) -> None:
        self.window: _Window | None = None
        self.last_result: dict | None = None

    @property
    def active(self) -> bool:
        return self.window is not None

    def begin(self, kind: str, duration_s: float | None = None) -> None:
        if kind not in ("rest", "max_grip"):
            raise ValueError("kind must be 'rest' or 'max_grip'")
        cfg = CONFIG.calibration
        if duration_s is None:
            duration_s = cfg.rest_duration_s if kind == "rest" else cfg.max_grip_duration_s
        self.window = _Window(kind, float(duration_s), time.perf_counter(), [])
        self.last_result = None

    def cancel(self) -> None:
        self.window = None

    def progress(self) -> dict | None:
        if self.window is None:
            return None
        elapsed = time.perf_counter() - self.window.started
        return {"kind": self.window.kind, "duration_s": self.window.duration_s,
                "elapsed_s": round(min(elapsed, self.window.duration_s), 2),
                "samples": len(self.window.rows)}

    def add(self, t: float, gyro: tuple[float, float, float], accel: tuple[float, float, float],
            pitch_deg: float, roll_deg: float, fsr_pct: float) -> bool:
        """Add one sample. Returns True when the window is complete."""
        if self.window is None:
            return False
        self.window.rows.append((t, *gyro, *accel, pitch_deg, roll_deg, fsr_pct))
        return time.perf_counter() - self.window.started >= self.window.duration_s

    def finish(self, current: Calibration, source: str | None = None) -> Calibration:
        """Compute a new Calibration from the collected window (raises CalibrationError)."""
        if self.window is None:
            raise CalibrationError("no calibration in progress")
        window, self.window = self.window, None
        rows = np.asarray(window.rows, dtype=float)
        if rows.shape[0] < 20:
            raise CalibrationError("not enough samples - is the data source streaming?")
        cfg = CONFIG.calibration
        gyro, accel = rows[:, 1:4], rows[:, 4:7]
        pitch, roll, fsr = rows[:, 7], rows[:, 8], rows[:, 9]

        if window.kind == "rest":
            gyro_std = float(np.max(np.std(gyro, axis=0)))
            accel_std = float(np.std(np.linalg.norm(accel, axis=1)))
            if gyro_std > cfg.max_gyro_std_dps or accel_std > cfg.max_accel_std_ms2:
                raise CalibrationError(
                    f"movement detected (gyro SD {gyro_std:.2f} deg/s, accel SD "
                    f"{accel_std:.3f} m/s^2) - hold the hand still and try again")
            result = Calibration(
                gyro_bias_dps=tuple(float(v) for v in np.mean(gyro, axis=0)),
                neutral_pitch_deg=float(np.mean(pitch)),
                neutral_roll_deg=float(np.mean(roll)),
                grip_rest_pct=float(np.mean(fsr)),
                grip_max_pct=current.grip_max_pct,
                rest_calibrated=True,
                rest_calibrated_at=time.time(),
                max_grip_calibrated_at=current.max_grip_calibrated_at,
                source=source,
            )
            if result.grip_max_pct is not None and result.grip_max_pct - result.grip_rest_pct < cfg.min_grip_span_pct:
                result.grip_max_pct = None          # old max no longer valid with this rest level
                result.max_grip_calibrated_at = None
            self.last_result = {"kind": "rest", "samples": int(rows.shape[0]),
                                "gyro_std_dps": round(gyro_std, 3),
                                "accel_std_ms2": round(accel_std, 4)}
            return result

        peak = float(np.percentile(fsr, 95))
        if peak - current.grip_rest_pct < cfg.min_grip_span_pct:
            raise CalibrationError(
                f"grip too weak to define a scale (peak {peak:.1f} % ADC, rest "
                f"{current.grip_rest_pct:.1f} % ADC) - squeeze the sensor during the window")
        result = Calibration(**{**asdict(current), "grip_max_pct": peak,
                                "max_grip_calibrated_at": time.time()})
        result.gyro_bias_dps = tuple(current.gyro_bias_dps)
        self.last_result = {"kind": "max_grip", "samples": int(rows.shape[0]),
                            "peak_pct_adc": round(peak, 2)}
        return result
