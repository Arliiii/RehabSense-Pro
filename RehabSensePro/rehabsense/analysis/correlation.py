"""
Cross-correlation between wrist movement and grip (Phase 8).

For two zero-mean signals x (wrist angle) and y (grip) the normalised
cross-correlation at lag k is

    r(k) = sum_n x[n] * y[n + k] / (N * sigma_x * sigma_y)          -1 <= r <= 1

r(k) tells how similar the two signals are when y is shifted by k samples.
The lag with the largest |r| estimates the time relationship:

    lag > 0  grip changes AFTER the wrist movement (grip lags the wrist)
    lag < 0  grip changes BEFORE the wrist movement

The peak is refined to sub-sample precision with parabolic interpolation.

Limitations: correlation measures linear, time-shifted similarity of the two
signals inside the analysis window. It is not a clinically validated
coordination score, and a low value can simply mean that the exercise did not
couple grip and wrist movement.
"""

from __future__ import annotations

import numpy as np

from rehabsense.analysis.signals import downsample_curve, finite_or_none, to_uniform
from rehabsense.config import CONFIG

MIN_SAMPLES = 200


def cross_correlation(x: np.ndarray, y: np.ndarray, fs: float, max_lag_s: float) -> tuple[np.ndarray, np.ndarray] | None:
    """Normalised cross-correlation r(k) for lags -max_lag..+max_lag (seconds)."""
    x = np.asarray(x, dtype=float) - np.mean(x)
    y = np.asarray(y, dtype=float) - np.mean(y)
    sx, sy = np.std(x), np.std(y)
    n = x.size
    if n < 2 or sx < 1e-9 or sy < 1e-9:
        return None
    max_lag = int(min(round(max_lag_s * fs), n - 1))
    # np.correlate(y, x, 'full')[n - 1 + k] = sum_n y[n + k] * x[n]
    full = np.correlate(y, x, mode="full") / (n * sx * sy)
    centre = n - 1
    r = full[centre - max_lag:centre + max_lag + 1]
    lags = np.arange(-max_lag, max_lag + 1) / fs
    return lags, r


def analyse_correlation(t: np.ndarray, wrist: np.ndarray, grip: np.ndarray, fs: float | None = None,
                        max_lag_s: float | None = None, max_points: int = 201) -> dict | None:
    fs = fs or CONFIG.sampling.sample_rate_hz
    max_lag_s = max_lag_s or CONFIG.analysis.max_lag_s
    _, x = to_uniform(t, wrist, fs)
    _, y = to_uniform(t, grip, fs)
    if x.size < MIN_SAMPLES:
        return None
    min_sd = CONFIG.analysis.correlation_min_sd
    result = None if (np.std(x) < min_sd or np.std(y) < min_sd) else cross_correlation(x, y, fs, max_lag_s)
    if result is None:
        return {"available": False,
                "reason": "one of the signals does not change in this window"}
    lags, r = result
    k = int(np.argmax(np.abs(r)))
    lag = float(lags[k])
    if 0 < k < r.size - 1:
        a, b, c = np.abs(r[k - 1:k + 2])
        denom = a - 2 * b + c
        if denom != 0:
            lag += 0.5 * (a - c) / denom / fs
    centre = r.size // 2
    lx, ry = downsample_curve(lags, r, max_points)
    return {
        "available": True,
        "signals": ["wrist angle", "grip"],
        "lag_s": finite_or_none(lag, 3),
        "r_peak": finite_or_none(r[k], 3),
        "r_zero_lag": finite_or_none(r[centre], 3),
        "window_s": round(x.size / fs, 2),
        "lags": lx,
        "r": [round(v, 4) for v in ry],
    }
