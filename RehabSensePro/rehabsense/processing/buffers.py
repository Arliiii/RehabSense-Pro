"""
RingBuffer: fixed-size circular buffer for multi-channel signals.

Real-time analysis (FFT, correlation, stability) always works on "the last N
seconds" of data. A ring buffer stores exactly that without growing memory:
when it is full, the newest sample overwrites the oldest.
"""

from __future__ import annotations

import numpy as np


class RingBuffer:
    def __init__(self, capacity: int, channels: int = 1, dtype=np.float64) -> None:
        if capacity <= 0 or channels <= 0:
            raise ValueError("capacity and channels must be positive")
        self.capacity = capacity
        self.channels = channels
        self._data = np.zeros((capacity, channels), dtype=dtype)
        self._index = 0      # position of the next write
        self._count = 0      # number of valid samples

    def __len__(self) -> int:
        return self._count

    @property
    def is_full(self) -> bool:
        return self._count == self.capacity

    def clear(self) -> None:
        self._index = 0
        self._count = 0

    def append(self, values) -> None:
        """Append one sample (scalar or sequence with `channels` values)."""
        row = np.asarray(values, dtype=self._data.dtype).reshape(-1)
        if row.size != self.channels:
            raise ValueError(f"expected {self.channels} values, got {row.size}")
        self._data[self._index] = row
        self._index = (self._index + 1) % self.capacity
        self._count = min(self._count + 1, self.capacity)

    def get(self, last: int | None = None) -> np.ndarray:
        """Return the most recent `last` samples (default: all) in time order, oldest first.

        The result has shape (n, channels) and is a copy, safe to modify.
        """
        n = self._count if last is None else min(max(last, 0), self._count)
        if n == 0:
            return np.empty((0, self.channels), dtype=self._data.dtype)
        start = (self._index - n) % self.capacity
        if start + n <= self.capacity:
            return self._data[start:start + n].copy()
        first = self._data[start:]
        second = self._data[: n - first.shape[0]]
        return np.concatenate((first, second))

    def latest(self) -> np.ndarray:
        if self._count == 0:
            raise IndexError("buffer is empty")
        return self._data[(self._index - 1) % self.capacity].copy()
