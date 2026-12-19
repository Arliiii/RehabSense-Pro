"""
Streaming digital filters.

StreamingLowPass applies a Butterworth low-pass filter sample by sample, as
data arrives. It keeps the internal filter state ("zi") between calls, so the
result is identical to filtering the whole signal at once with
scipy.signal.sosfilt.

Why Butterworth? Its pass band is maximally flat (no ripple), so slow wrist
movements pass with unchanged amplitude while high-frequency sensor noise is
attenuated. It is implemented as second-order sections (SOS), which is
numerically more stable than a single high-order polynomial.

A causal (real-time) filter always introduces a delay (phase lag). For
offline reports we will later use zero-phase filtering (sosfiltfilt) instead.
"""

from __future__ import annotations

import numpy as np
from scipy import signal


class StreamingLowPass:
    def __init__(self, cutoff_hz: float, sample_rate_hz: float,
                 order: int = 4, channels: int = 1) -> None:
        nyquist = sample_rate_hz / 2.0
        if not 0 < cutoff_hz < nyquist:
            raise ValueError(f"cutoff must be between 0 and Nyquist ({nyquist} Hz)")
        self.cutoff_hz = cutoff_hz
        self.sample_rate_hz = sample_rate_hz
        self.order = order
        self.channels = channels
        self.sos = signal.butter(order, cutoff_hz, btype="low", fs=sample_rate_hz, output="sos")
        self._zi_template = signal.sosfilt_zi(self.sos)        # shape (sections, 2)
        self._coeffs = [tuple(float(c) for c in section) for section in self.sos]
        self._state: list[list[float]] | None = None             # [channel][2*section + k]

    def reset(self) -> None:
        """Forget the filter history (used after a data gap or device reset)."""
        self._state = None

    def process(self, values) -> np.ndarray:
        """Filter one sample (one value per channel). Returns the filtered values.

        Implemented as a cascade of biquads in "transposed direct form II", the
        same structure scipy.signal.sosfilt uses, written out in plain Python:
        calling sosfilt once per sample costs ~100 us, this loop ~10 us.
        For each section (b0, b1, b2, 1, a1, a2) with state (z0, z1):
            y  = b0*x + z0
            z0 = b1*x - a1*y + z1
            z1 = b2*x - a2*y
        """
        x_values = [float(v) for v in np.asarray(values, dtype=np.float64).reshape(-1)]
        if len(x_values) != self.channels:
            raise ValueError(f"expected {self.channels} values, got {len(x_values)}")

        if self._state is None:
            # Initialise the state as if the signal had been constant at its first
            # value forever. This avoids a large start-up transient.
            template = [float(v) for v in self._zi_template.reshape(-1)]
            self._state = [[z * x for z in template] for x in x_values]

        out = np.empty(self.channels)
        for ch, x in enumerate(x_values):
            z = self._state[ch]
            for i, (b0, b1, b2, _a0, a1, a2) in enumerate(self._coeffs):
                k = 2 * i
                y = b0 * x + z[k]
                z[k] = b1 * x - a1 * y + z[k + 1]
                z[k + 1] = b2 * x - a2 * y
                x = y
            out[ch] = x
        return out
