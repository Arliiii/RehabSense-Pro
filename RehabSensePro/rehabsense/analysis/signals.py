"""Small helpers shared by the analysis modules."""

from __future__ import annotations

import numpy as np


def to_uniform(t: np.ndarray, values: np.ndarray, rate_hz: float) -> tuple[np.ndarray, np.ndarray]:
    """Resample (t, values) onto a uniform time grid with linear interpolation.

    Device timestamps may jitter or contain short interpolated gaps; FFT and
    correlation assume equally spaced samples, so we resample first.
    """
    t = np.asarray(t, dtype=float)
    values = np.asarray(values, dtype=float)
    if t.size < 2:
        return t.copy(), values.copy()
    order = np.argsort(t, kind="stable")
    t, values = t[order], values[order]
    keep = np.concatenate(([True], np.diff(t) > 0))
    t, values = t[keep], values[keep]
    n = int(np.floor((t[-1] - t[0]) * rate_hz)) + 1
    grid = t[0] + np.arange(n) / rate_hz
    return grid, np.interp(grid, t, values)


def finite_or_none(value: float | None, digits: int = 3) -> float | None:
    if value is None:
        return None
    value = float(value)
    if not np.isfinite(value):
        return None
    return round(value, digits)


def downsample_curve(x: np.ndarray, y: np.ndarray, max_points: int) -> tuple[list, list]:
    """Reduce a curve to at most max_points (for JSON messages and plots)."""
    if x.size <= max_points:
        idx = np.arange(x.size)
    else:
        idx = np.linspace(0, x.size - 1, max_points).round().astype(int)
    return [round(float(v), 4) for v in x[idx]], [float(f"{v:.5g}") for v in y[idx]]
