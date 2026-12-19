"""
SequenceTracker: stream-integrity checks on consecutive SensorPackets.

Serial links deliver bytes in order, so the only things that can go wrong
between two valid packets are:
    - packets lost      -> sequence jumps forward by more than 1   (GAP)
    - packet repeated   -> same sequence again                     (DUPLICATE)
    - device rebooted   -> sequence goes backwards                 (RESET)
    - timing jitter     -> timestamp step differs from nominal     (timing_warning)

The tracker also "unwraps" the uint32 millisecond timestamp, so that the
processing layer always sees a continuously increasing device time.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from rehabsense.config import CONFIG
from rehabsense.models import SensorPacket

_UINT32_RANGE = 2**32
_WRAP_WINDOW = 1_000_000  # how close to the uint32 limit a value must be to count as wrap-around


class SequenceStatus(str, Enum):
    FIRST = "first"
    OK = "ok"
    GAP = "gap"
    DUPLICATE = "duplicate"
    RESET = "reset"


@dataclass(frozen=True, slots=True)
class SequenceResult:
    status: SequenceStatus
    missing: int = 0               # number of lost packets before this one (GAP only)
    device_time_ms: float = 0.0    # unwrapped device time within the current segment
    timing_error_ms: float = 0.0   # actual minus expected timestamp step
    timing_warning: bool = False
    segment: int = 0               # increments on every device RESET

    @property
    def accepted(self) -> bool:
        """Whether the packet should be passed on to processing."""
        return self.status is not SequenceStatus.DUPLICATE


def _forward_delta(new: int, old: int) -> int:
    """Difference new - old, treating a jump across the uint32 limit as wrap-around."""
    delta = new - old
    if delta < 0 and old > _UINT32_RANGE - _WRAP_WINDOW and new < _WRAP_WINDOW:
        delta += _UINT32_RANGE
    return delta


class SequenceTracker:
    def __init__(self,
                 sample_period_ms: float = CONFIG.sampling.sample_period_ms,
                 timestamp_tolerance_ms: float = CONFIG.protocol.timestamp_tolerance_ms) -> None:
        self.sample_period_ms = sample_period_ms
        self.timestamp_tolerance_ms = timestamp_tolerance_ms
        self.reset_counters()
        self._clear_stream_state()

    # ------------------------------------------------------------ public API
    def reset_counters(self) -> None:
        self.received = 0
        self.accepted = 0
        self.lost = 0
        self.gaps = 0
        self.duplicates = 0
        self.resets = 0
        self.timing_warnings = 0
        self.segment = 0

    def check(self, packet: SensorPacket) -> SequenceResult:
        self.received += 1

        if self._last_sequence is None:
            return self._accept(packet, SequenceStatus.FIRST, missing=0, step_samples=0)

        seq_delta = _forward_delta(packet.sequence, self._last_sequence)

        if seq_delta == 0:
            self.duplicates += 1
            return SequenceResult(SequenceStatus.DUPLICATE,
                                  device_time_ms=self._device_time_ms, segment=self.segment)

        if seq_delta < 0:
            # A serial byte stream cannot reorder packets, so a backwards
            # sequence means the ESP32 restarted (sequence starts again at 0).
            self.resets += 1
            self.segment += 1
            self._clear_stream_state()
            return self._accept(packet, SequenceStatus.RESET, missing=0, step_samples=0)

        if seq_delta == 1:
            return self._accept(packet, SequenceStatus.OK, missing=0, step_samples=1)

        missing = seq_delta - 1
        self.gaps += 1
        self.lost += missing
        return self._accept(packet, SequenceStatus.GAP, missing=missing, step_samples=seq_delta)

    def stats(self) -> dict[str, float | int]:
        expected = self.accepted + self.lost
        quality = 100.0 * self.accepted / expected if expected else 100.0
        return {
            "received": self.received,
            "accepted": self.accepted,
            "lost": self.lost,
            "gaps": self.gaps,
            "duplicates": self.duplicates,
            "resets": self.resets,
            "timing_warnings": self.timing_warnings,
            "segment": self.segment,
            "link_quality_pct": round(quality, 2),
        }

    # -------------------------------------------------------------- internals
    def _clear_stream_state(self) -> None:
        self._last_sequence: int | None = None
        self._last_timestamp_ms: int | None = None
        self._device_time_ms: float = 0.0

    def _accept(self, packet: SensorPacket, status: SequenceStatus,
                missing: int, step_samples: int) -> SequenceResult:
        timing_error = 0.0
        warning = False

        if self._last_timestamp_ms is None:
            self._device_time_ms = 0.0
        else:
            ts_delta = _forward_delta(packet.timestamp_ms, self._last_timestamp_ms)
            expected = step_samples * self.sample_period_ms
            timing_error = ts_delta - expected
            warning = abs(timing_error) > self.timestamp_tolerance_ms
            if warning:
                self.timing_warnings += 1
            # Device clock is authoritative; negative steps are clamped to keep time monotonic.
            self._device_time_ms += max(ts_delta, 0)

        self._last_sequence = packet.sequence
        self._last_timestamp_ms = packet.timestamp_ms
        self.accepted += 1

        return SequenceResult(status=status, missing=missing,
                              device_time_ms=self._device_time_ms,
                              timing_error_ms=timing_error, timing_warning=warning,
                              segment=self.segment)
