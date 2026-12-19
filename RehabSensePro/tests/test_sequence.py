"""Tests for SequenceTracker: gaps, duplicates, device resets, timing and wrap-around."""

from rehabsense.models import SensorPacket
from rehabsense.protocol.sequence import SequenceStatus, SequenceTracker


def packet(sequence: int, timestamp_ms: int | None = None) -> SensorPacket:
    if timestamp_ms is None:
        timestamp_ms = sequence * 10  # nominal 100 Hz
    return SensorPacket(timestamp_ms=timestamp_ms, sequence=sequence,
                        accel_x=0.0, accel_y=0.0, accel_z=9.81,
                        gyro_x=0.0, gyro_y=0.0, gyro_z=0.0, fsr_raw=0)


def feed(tracker: SequenceTracker, sequences):
    return [tracker.check(packet(s)) for s in sequences]


def test_continuous_stream_is_ok():
    tracker = SequenceTracker()
    results = feed(tracker, range(100))
    assert results[0].status is SequenceStatus.FIRST
    assert all(r.status is SequenceStatus.OK for r in results[1:])
    assert results[-1].device_time_ms == 990.0
    stats = tracker.stats()
    assert stats["accepted"] == 100 and stats["lost"] == 0
    assert stats["link_quality_pct"] == 100.0


def test_gap_counts_missing_packets():
    tracker = SequenceTracker()
    results = feed(tracker, [0, 1, 2, 6, 7])        # 3, 4, 5 lost
    assert results[3].status is SequenceStatus.GAP
    assert results[3].missing == 3
    assert not results[3].timing_warning            # timestamp jump matches the gap
    stats = tracker.stats()
    assert stats["lost"] == 3 and stats["gaps"] == 1
    assert stats["link_quality_pct"] == round(100 * 5 / 8, 2)


def test_duplicate_is_rejected():
    tracker = SequenceTracker()
    results = feed(tracker, [0, 1, 1, 2])
    assert results[2].status is SequenceStatus.DUPLICATE
    assert not results[2].accepted
    assert results[3].status is SequenceStatus.OK


def test_backwards_sequence_is_device_reset():
    tracker = SequenceTracker()
    feed(tracker, range(500))
    result = tracker.check(packet(0, timestamp_ms=850))   # ESP32 rebooted
    assert result.status is SequenceStatus.RESET
    assert result.segment == 1
    assert result.device_time_ms == 0.0                   # new segment starts at zero
    assert tracker.check(packet(1, timestamp_ms=860)).status is SequenceStatus.OK


def test_timing_jitter_warning():
    tracker = SequenceTracker()
    tracker.check(packet(0, timestamp_ms=0))
    ok = tracker.check(packet(1, timestamp_ms=12))     # 2 ms late, within tolerance
    late = tracker.check(packet(2, timestamp_ms=40))   # 18 ms step instead of 10 ms
    assert not ok.timing_warning
    assert late.timing_warning and late.timing_error_ms == 18.0
    assert tracker.stats()["timing_warnings"] == 1


def test_uint32_wraparound_is_not_a_reset():
    tracker = SequenceTracker()
    top = 2**32 - 1
    tracker.check(packet(top - 1, timestamp_ms=top - 15))
    tracker.check(packet(top, timestamp_ms=top - 5))
    result = tracker.check(packet(0, timestamp_ms=4))      # both counters wrap
    assert result.status is SequenceStatus.OK
    assert result.device_time_ms == 20.0
