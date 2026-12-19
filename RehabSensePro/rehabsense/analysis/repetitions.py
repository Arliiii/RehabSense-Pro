"""
Repetition detection (Phase 6).

A repetition is an EXCURSION of a signal away from its rest level and back:

    wrist flexion    angle goes above +start_deg, peaks, returns below +end_deg
    wrist extension  angle goes below -start_deg, peaks, returns above -end_deg
    grip             grip % goes above start_pct, peaks, returns below end_pct

Two thresholds (start > end) form a HYSTERESIS: noise around one threshold
cannot produce many false repetitions. An excursion is accepted only if its
peak exceeds min_peak and it lasts at least min_duration (rejects twitches).

The recorded excursion is widened to the whole movement: backwards to where
the speed was lowest before the start, forwards until the signal has settled
(speed below the hold threshold). Smoothness metrics are computed on that
complete movement.

All thresholds are detection parameters in config.py (AnalysisConfig),
chosen so that the detector is robust to sensor noise. They are NOT clinical
criteria for what counts as a "good" repetition.
"""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass, field

import numpy as np

from rehabsense.analysis.smoothness import movement_units, sparc, velocity_peaks
from rehabsense.config import CONFIG


@dataclass
class Repetition:
    index: int
    kind: str                 # "flexion", "extension" or "grip"
    start_s: float
    end_s: float
    peak_time_s: float
    peak_value: float         # deg (wrist, signed) or % (grip)
    duration_s: float
    peak_velocity: float      # deg/s (wrist) or %/s (grip), absolute value
    sparc: float | None = None
    velocity_peaks: int | None = None
    hold_s: float | None = None        # time near the peak (>= 90 % of peak excursion)
    rise_time_s: float | None = None   # 10 % -> 90 % of peak (grip)
    release_time_s: float | None = None  # 90 % -> 10 % of peak (grip)

    def to_dict(self) -> dict:
        return {k: (round(v, 3) if isinstance(v, float) else v) for k, v in asdict(self).items()}


@dataclass
class _Active:
    start_index: int
    peak_value: float
    peak_time: float
    returning: bool = False
    samples: list = field(default_factory=list)


class ExcursionDetector:
    """Detects excursions of a signal in one direction (+1 or -1)."""

    PRE_HISTORY = 300           # samples kept before an excursion starts (3 s at 100 Hz)
    MAX_SAMPLES = 6000          # an excursion longer than 60 s is closed

    def __init__(self, kind: str, direction: int, start: float, end: float, min_peak: float,
                 min_duration_s: float, settle_rate: float, sample_rate_hz: float) -> None:
        if not start > end:
            raise ValueError("start threshold must be larger than end threshold")
        self.kind = kind
        self.direction = 1 if direction >= 0 else -1
        self.start, self.end = start, end
        self.min_peak = min_peak
        self.min_duration_s = min_duration_s
        self.settle_rate = settle_rate
        self.fs = sample_rate_hz
        self.count = 0
        self._history: deque = deque(maxlen=self.PRE_HISTORY)
        self._active: _Active | None = None

    def reset_state(self) -> None:
        """Forget an excursion in progress (after a data gap / device reset)."""
        self._history.clear()
        self._active = None

    @property
    def in_progress(self) -> bool:
        return self._active is not None

    def update(self, t: float, value: float, rate: float) -> Repetition | None:
        """Feed one sample: value (deg or %) and its rate of change (deg/s or %/s)."""
        x = value * self.direction
        active = self._active
        if active is None:
            self._history.append((t, value, rate))
            if x > self.start:
                samples = list(self._history)
                rates = np.abs([s[2] for s in samples])
                # Walk back to the slowest point before the threshold crossing.
                i = len(samples) - 1
                while i > 0 and rates[i - 1] <= rates[i]:
                    i -= 1
                self._active = _Active(0, x, t, samples=samples[i:])
                self._history.clear()
            return None

        active.samples.append((t, value, rate))
        if not active.returning:
            if x > active.peak_value:
                active.peak_value, active.peak_time = x, t
            if x < self.end:
                active.returning = True
        if active.returning:
            # Settled = slow enough (or reversed direction / long excursion).
            if (abs(rate) < self.settle_rate or rate * self.direction > 0
                    or len(active.samples) >= self.MAX_SAMPLES):
                self._active = None
                self._history.append((t, value, rate))
                return self._finish(active)
            if x > self.start:          # went out again without settling: continue same excursion
                active.returning = False
        elif len(active.samples) >= self.MAX_SAMPLES:
            self._active = None
            return None
        return None

    def _finish(self, active: _Active) -> Repetition | None:
        data = np.asarray(active.samples, dtype=float)
        t, value, rate = data[:, 0], data[:, 1], data[:, 2]
        duration = float(t[-1] - t[0])
        if active.peak_value < self.min_peak or duration < self.min_duration_s:
            return None
        self.count += 1
        x = value * self.direction
        peak = active.peak_value
        near_peak = x >= 0.9 * peak
        hold = float(np.sum(near_peak) / self.fs)
        rep = Repetition(
            index=self.count, kind=self.kind,
            start_s=float(t[0]), end_s=float(t[-1]),
            peak_time_s=float(active.peak_time),
            peak_value=float(peak * self.direction),
            duration_s=duration,
            peak_velocity=float(np.max(np.abs(rate))),
            hold_s=hold,
        )
        if self.kind == "grip":
            rep.rise_time_s, rep.release_time_s = _rise_release(t, x, peak)
        else:
            units = movement_units(rate, self.settle_rate)
            scores = [sparc(np.abs(rate[u]), self.fs) for u in units if (u.stop - u.start) >= 10]
            scores = [s for s in scores if s is not None]
            rep.sparc = float(np.mean(scores)) if scores else None
            rep.velocity_peaks = int(sum(velocity_peaks(np.abs(rate[u])) for u in units))
        return rep


def _rise_release(t: np.ndarray, x: np.ndarray, peak: float) -> tuple[float | None, float | None]:
    lo, hi = 0.1 * peak, 0.9 * peak
    peak_i = int(np.argmax(x))
    rise = release = None
    before = x[:peak_i + 1]
    i10 = np.nonzero(before >= lo)[0]
    i90 = np.nonzero(before >= hi)[0]
    if i10.size and i90.size:
        rise = float(t[i90[0]] - t[i10[0]])
    after = x[peak_i:]
    j90 = np.nonzero(after <= hi)[0]
    j10 = np.nonzero(after <= lo)[0]
    if j90.size and j10.size:
        release = float(t[peak_i + j10[0]] - t[peak_i + j90[0]])
    return rise, release


class RepetitionCounter:
    """Wrist flexion + extension + grip repetition detectors with shared settings."""

    def __init__(self, sample_rate_hz: float = CONFIG.sampling.sample_rate_hz) -> None:
        cfg = CONFIG.analysis
        wrist = dict(start=cfg.rep_start_deg, end=cfg.rep_end_deg, min_peak=cfg.rep_min_peak_deg,
                     min_duration_s=cfg.rep_min_duration_s, settle_rate=cfg.hold_velocity_dps,
                     sample_rate_hz=sample_rate_hz)
        self.flexion = ExcursionDetector("flexion", +1, **wrist)
        self.extension = ExcursionDetector("extension", -1, **wrist)
        self.grip = ExcursionDetector("grip", +1, start=cfg.grip_start_pct, end=cfg.grip_end_pct,
                                      min_peak=cfg.grip_min_peak_pct,
                                      min_duration_s=cfg.rep_min_duration_s,
                                      settle_rate=cfg.grip_end_pct * 2.0,   # %/s
                                      sample_rate_hz=sample_rate_hz)
        self.repetitions: list[Repetition] = []
        self._last_grip: tuple[float, float] | None = None

    def reset_state(self) -> None:
        for det in (self.flexion, self.extension, self.grip):
            det.reset_state()
        self._last_grip = None

    def update(self, t: float, angle: float, velocity: float, grip: float) -> list[Repetition]:
        found = []
        for det in (self.flexion, self.extension):
            rep = det.update(t, angle, velocity)
            if rep is not None:
                found.append(rep)
        grip_rate = 0.0
        if self._last_grip is not None and t > self._last_grip[0]:
            grip_rate = (grip - self._last_grip[1]) / (t - self._last_grip[0])
        self._last_grip = (t, grip)
        rep = self.grip.update(t, grip, grip_rate)
        if rep is not None:
            found.append(rep)
        self.repetitions.extend(found)
        return found

    def counts(self) -> dict:
        return {"flexion": self.flexion.count, "extension": self.extension.count,
                "grip": self.grip.count}
