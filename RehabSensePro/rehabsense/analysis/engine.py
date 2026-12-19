"""
LiveAnalysisEngine: movement analysis running inside the server (Phases 6-8).

Per sample (cheap):   repetition detectors, ROM extremes, grip peak
Every second (heavy): spectrum, cross-correlation and hold stability over the
                      last `window_s` seconds of data

The engine keeps "session counters" (repetitions, ROM, grip peak) until
reset_session() is called - by the user, or when a measurement session starts.
"""

from __future__ import annotations

import numpy as np

from rehabsense.analysis.correlation import analyse_correlation
from rehabsense.analysis.repetitions import RepetitionCounter
from rehabsense.analysis.rom import RomTracker
from rehabsense.analysis.signals import finite_or_none
from rehabsense.analysis.spectrum import analyse_spectrum
from rehabsense.analysis.stability import find_holds, summarise_holds
from rehabsense.config import CONFIG
from rehabsense.processing.buffers import RingBuffer

HISTORY_CHANNELS = ("t", "wrist_angle_deg", "wrist_velocity_dps", "grip_pct")


class LiveAnalysisEngine:
    def __init__(self, sample_rate_hz: float = CONFIG.sampling.sample_rate_hz) -> None:
        self.fs = sample_rate_hz
        cfg = CONFIG.analysis
        self.history = RingBuffer(int(cfg.history_s * sample_rate_hz), len(HISTORY_CHANNELS))
        self.reset_session()

    def reset_session(self) -> None:
        self.counter = RepetitionCounter(self.fs)
        self.rom = RomTracker()
        self.grip_peak: float | None = None
        self.samples = 0
        self.session_start_t: float | None = None
        self.elapsed_s = 0.0
        self._last_t: float | None = None
        self.new_repetitions: list[dict] = []

    def update(self, sample: dict) -> None:
        t = sample["t"]
        angle, velocity, grip = sample["wrist_angle_deg"], sample["wrist_velocity_dps"], sample["grip_pct"]
        if self._last_t is not None and t < self._last_t:
            # Device time jumped backwards: device reset. Window history is no longer continuous.
            self.history.clear()
            self.counter.reset_state()
        if self._last_t is not None and 0 < t - self._last_t < 1.0:
            self.elapsed_s += t - self._last_t
        self._last_t = t
        self.history.append((t, angle, velocity, grip))
        self.rom.update(angle)
        if self.grip_peak is None or grip > self.grip_peak:
            self.grip_peak = grip
        self.samples += 1
        for rep in self.counter.update(t, angle, velocity, grip):
            self.new_repetitions.append(rep.to_dict())

    def pop_new_repetitions(self) -> list[dict]:
        reps, self.new_repetitions = self.new_repetitions, []
        return reps

    def snapshot(self, include_curves: bool = True) -> dict:
        cfg = CONFIG.analysis
        data = self.history.get(int(cfg.window_s * self.fs))
        reps = self.counter.repetitions
        wrist_reps = [r for r in reps if r.kind != "grip"]
        sparc_values = [r.sparc for r in wrist_reps if r.sparc is not None]
        out: dict = {
            "samples": self.samples,
            "elapsed_s": round(self.elapsed_s, 1),
            "window_s": cfg.window_s,
            "rom": self.rom.summary(),
            "repetitions": {
                **self.counter.counts(),
                "last": [r.to_dict() for r in reps[-12:]],
            },
            "smoothness": {
                "sparc_mean": finite_or_none(np.mean(sparc_values), 3) if sparc_values else None,
                "sparc_last": finite_or_none(sparc_values[-1], 3) if sparc_values else None,
                "velocity_peaks_mean": finite_or_none(
                    np.mean([r.velocity_peaks for r in wrist_reps if r.velocity_peaks is not None]), 2)
                if wrist_reps else None,
            },
            "grip": {"peak_pct": finite_or_none(self.grip_peak, 2)},
            "stability": None,
            "spectrum": None,
            "correlation": None,
        }
        if data.shape[0] >= 50:
            t, angle, velocity, grip = data[:, 0], data[:, 1], data[:, 2], data[:, 3]
            out["current"] = {"wrist_angle_deg": finite_or_none(angle[-1], 2),
                              "grip_pct": finite_or_none(grip[-1], 2)}
            out["stability"] = summarise_holds(find_holds(t, angle, velocity, self.fs))
            spectrum = analyse_spectrum(t, velocity, self.fs)
            correlation = analyse_correlation(t, angle, grip, self.fs)
            if not include_curves:
                for d, keys in ((spectrum, ("freqs", "psd")), (correlation, ("lags", "r"))):
                    if d:
                        for k in keys:
                            d.pop(k, None)
            out["spectrum"] = spectrum
            out["correlation"] = correlation
        return out
