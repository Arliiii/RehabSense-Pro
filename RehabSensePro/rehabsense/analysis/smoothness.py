"""
Movement smoothness.

SPARC - spectral arc length (Balasubramanian, Melendez-Calderon, Roby-Brami,
Burdet 2015, J. NeuroEng. Rehabil. 12:112). The speed profile of one movement
is transformed with an FFT; the length of the normalised magnitude-spectrum
curve between 0 Hz and an adaptive cut-off is computed. A smooth movement has
a compact spectrum and a short arc length; jerky, intermittent movement
produces a longer arc (a more NEGATIVE SPARC value).

Reference point (verified by tests/test_analysis.py): an ideal minimum-jerk
movement gives SPARC of about -1.4 to -1.6 (depends on where the movement is
cut); added oscillation or sub-movements make it clearly more negative. The value has no unit. It is meaningful for
comparing movements of the same type measured the same way (e.g. sessions of
the same person); it is not a clinical score.

Velocity peaks - the number of local maxima of the speed profile. One smooth
point-to-point movement has one peak; corrective sub-movements add peaks.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import find_peaks

from rehabsense.config import CONFIG


def sparc(speed: np.ndarray, fs: float, padlevel: int | None = None, fc: float | None = None,
          amp_th: float | None = None) -> float | None:
    """Spectral arc length of a speed profile (|velocity|). Returns None if undefined."""
    cfg = CONFIG.analysis
    padlevel = cfg.sparc_padding_level if padlevel is None else padlevel
    fc = cfg.sparc_cutoff_hz if fc is None else fc
    amp_th = cfg.sparc_amplitude_threshold if amp_th is None else amp_th

    speed = np.abs(np.asarray(speed, dtype=float))
    if speed.size < 8 or not np.any(speed > 0):
        return None
    nfft = int(2 ** (np.ceil(np.log2(speed.size)) + padlevel))
    freqs = np.arange(nfft) * fs / nfft
    magnitude = np.abs(np.fft.fft(speed, nfft))
    magnitude = magnitude / magnitude.max()

    sel = freqs <= fc
    f_sel, m_sel = freqs[sel], magnitude[sel]
    above = np.nonzero(m_sel >= amp_th)[0]
    if above.size < 2:
        return None
    f_sel = f_sel[above[0]:above[-1] + 1]
    m_sel = m_sel[above[0]:above[-1] + 1]
    span = f_sel[-1] - f_sel[0]
    if span <= 0:
        return None
    return float(-np.sum(np.sqrt((np.diff(f_sel) / span) ** 2 + np.diff(m_sel) ** 2)))


def velocity_peaks(speed: np.ndarray, min_fraction: float = 0.1) -> int:
    """Number of speed peaks higher than min_fraction of the maximum speed."""
    speed = np.abs(np.asarray(speed, dtype=float))
    if speed.size < 3 or speed.max() <= 0:
        return 0
    peaks, _ = find_peaks(speed, height=min_fraction * speed.max(),
                          prominence=min_fraction * speed.max())
    return int(peaks.size)


def movement_units(velocity: np.ndarray, threshold: float) -> list[slice]:
    """Split a velocity trace into movement units separated by still phases.

    A unit is a run where |v| >= threshold, widened on both sides while |v|
    keeps decreasing (so the slow start and end of the movement are included).
    """
    speed = np.abs(np.asarray(velocity, dtype=float))
    moving = speed >= threshold
    units: list[slice] = []
    i, n = 0, speed.size
    while i < n:
        if not moving[i]:
            i += 1
            continue
        start = i
        while i < n and moving[i]:
            i += 1
        end = i                        # exclusive
        while start > 0 and speed[start - 1] < speed[start]:
            start -= 1
        while end < n and speed[end] < speed[end - 1]:
            end += 1
        if units and start <= units[-1].stop:
            units[-1] = slice(units[-1].start, end)
        else:
            units.append(slice(start, end))
    return units
