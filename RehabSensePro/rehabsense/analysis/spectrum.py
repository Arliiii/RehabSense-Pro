"""
Frequency analysis (Phase 7).

The angular velocity of the wrist is analysed with Welch's method:
    1. remove the linear trend (slow voluntary drift)
    2. split into overlapping segments (50 %), apply a Hann window
    3. FFT of each segment, average the squared magnitudes -> PSD in (deg/s)^2/Hz

Why velocity and not angle? Voluntary movements are slow (< ~2 Hz) and large;
in the angle spectrum they hide small fast oscillations. Differentiation
multiplies each component by 2*pi*f, which emphasises faster components.
The angle amplitude of an oscillation at frequency f is recovered as

    A_angle = sqrt(2 * P_band) / (2 * pi * f)

where P_band is the velocity power integrated over the oscillation peak.

Frequency resolution = fs / segment length (100 Hz / 512 = 0.195 Hz).
Highest analysable frequency = fs/2 = 50 Hz, but the 15 Hz low-pass filter and
the MPU6050 DLPF limit useful content to below ~15 Hz.

The "oscillation band" (default 3-12 Hz) is just the band that is searched for
an oscillation peak. "distinct_peak" is a signal-detection criterion: the peak
is at least 10x the band median AND its angle amplitude is at least 0.1 deg
(above the sensor noise floor). A peak there means "periodic oscillation at this
frequency was measured" - it is NOT a tremor diagnosis.
"""

from __future__ import annotations

import numpy as np
from scipy import signal

from rehabsense.analysis.signals import downsample_curve, finite_or_none, to_uniform
from rehabsense.config import CONFIG

MIN_SAMPLES = 256


def welch_psd(values: np.ndarray, fs: float, segment: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    segment = segment or CONFIG.analysis.spectrum_segment
    values = np.asarray(values, dtype=float)
    nperseg = int(min(segment, values.size))
    return signal.welch(values, fs=fs, window="hann", nperseg=nperseg,
                        noverlap=nperseg // 2, detrend="linear", scaling="density")


def analyse_spectrum(t: np.ndarray, velocity: np.ndarray, fs: float | None = None,
                     band: tuple[float, float] | None = None, max_points: int = 160) -> dict | None:
    """PSD of angular velocity + dominant frequency + oscillation-band metrics."""
    cfg = CONFIG.analysis
    fs = fs or CONFIG.sampling.sample_rate_hz
    band = band or cfg.oscillation_band_hz
    t_u, v_u = to_uniform(t, velocity, fs)
    if v_u.size < MIN_SAMPLES:
        return None
    freqs, psd = welch_psd(v_u, fs)
    df = float(freqs[1] - freqs[0])

    analysable = (freqs >= 0.3) & (freqs <= cfg.spectrum_max_hz)
    total_power = float(np.sum(psd[analysable]) * df)
    dominant = float(freqs[analysable][np.argmax(psd[analysable])]) if np.any(analysable) else None

    in_band = (freqs >= band[0]) & (freqs <= band[1])
    band_info: dict = {"low_hz": band[0], "high_hz": band[1], "peak_hz": None,
                       "power": None, "power_fraction": None, "angle_amplitude_deg": None,
                       "peak_to_median": None, "distinct_peak": False}
    if np.any(in_band) and total_power > 0:
        band_freqs, band_psd = freqs[in_band], psd[in_band]
        k = int(np.argmax(band_psd))
        peak_hz = float(band_freqs[k])
        # Refine the peak frequency with parabolic interpolation on log power.
        if 0 < k < band_psd.size - 1:
            a, b, c = np.log(band_psd[k - 1:k + 2] + 1e-20)
            denom = a - 2 * b + c
            if denom != 0:
                peak_hz += 0.5 * (a - c) / denom * df
        # Power of the peak: +-2 bins around it (Hann main lobe is 4 bins wide)
        lo, hi = max(k - 2, 0), min(k + 3, band_psd.size)
        peak_power = float(np.sum(band_psd[lo:hi]) * df)
        band_power = float(np.sum(band_psd) * df)
        median = float(np.median(band_psd))
        band_info.update({
            "peak_hz": finite_or_none(peak_hz, 3),
            "power": finite_or_none(band_power, 4),
            "power_fraction": finite_or_none(band_power / total_power, 4),
            "angle_amplitude_deg": finite_or_none(np.sqrt(2 * peak_power) / (2 * np.pi * peak_hz), 3)
            if peak_hz > 0 else None,
            "peak_to_median": finite_or_none(band_psd[k] / median, 2) if median > 0 else None,
        })
        ratio = band_info["peak_to_median"] or 0.0
        amplitude = band_info["angle_amplitude_deg"] or 0.0
        band_info["distinct_peak"] = bool(ratio >= cfg.oscillation_min_peak_ratio
                                          and amplitude >= cfg.oscillation_min_amplitude_deg)

    shown = freqs <= cfg.spectrum_max_hz
    fx, fy = downsample_curve(freqs[shown], psd[shown], max_points)
    return {
        "signal": "wrist angular velocity",
        "unit": "(deg/s)^2/Hz",
        "fs_hz": fs,
        "duration_s": round(float(t_u[-1] - t_u[0]), 2),
        "resolution_hz": round(df, 4),
        "dominant_hz": finite_or_none(dominant, 3),
        "total_power": finite_or_none(total_power, 4),
        "band": band_info,
        "freqs": fx,
        "psd": fy,
    }
