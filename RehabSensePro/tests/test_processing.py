"""Tests for the processing foundation: ring buffer, filters, tilt and pipeline."""

import math

import numpy as np
import pytest
from scipy import signal

from rehabsense.models import SensorPacket
from rehabsense.processing.buffers import RingBuffer
from rehabsense.processing.filters import StreamingLowPass
from rehabsense.processing.orientation import accel_tilt_deg, vector_magnitude
from rehabsense.processing.pipeline import ProcessingPipeline
from rehabsense.protocol.sequence import SequenceTracker


def test_ring_buffer_keeps_latest_in_order():
    buf = RingBuffer(capacity=4, channels=2)
    for i in range(6):
        buf.append((i, i * 10))
    assert len(buf) == 4 and buf.is_full
    assert buf.get()[:, 0].tolist() == [2, 3, 4, 5]
    assert buf.get(last=2)[:, 1].tolist() == [40, 50]
    assert buf.latest().tolist() == [5, 50]
    buf.clear()
    assert len(buf) == 0 and buf.get().shape == (0, 2)


def test_ring_buffer_rejects_wrong_width():
    with pytest.raises(ValueError):
        RingBuffer(3, channels=2).append((1, 2, 3))


def test_streaming_filter_equals_batch_filter():
    fs, n = 100.0, 500
    rng = np.random.default_rng(0)
    x = np.sin(2 * np.pi * 1.0 * np.arange(n) / fs) + 0.3 * rng.standard_normal(n)
    lp = StreamingLowPass(10.0, fs, order=4, channels=1)
    streamed = np.array([lp.process((v,))[0] for v in x])
    zi = signal.sosfilt_zi(lp.sos) * x[0]
    batch, _ = signal.sosfilt(lp.sos, x, zi=zi)
    assert np.allclose(streamed, batch)


def test_low_pass_attenuates_high_frequency():
    fs = 100.0
    t = np.arange(1000) / fs
    slow = np.sin(2 * np.pi * 1.0 * t)
    fast = np.sin(2 * np.pi * 30.0 * t)
    lp_slow, lp_fast = StreamingLowPass(10.0, fs), StreamingLowPass(10.0, fs)
    out_slow = np.array([lp_slow.process((v,))[0] for v in slow])[200:]
    out_fast = np.array([lp_fast.process((v,))[0] for v in fast])[200:]
    assert np.max(np.abs(out_slow)) > 0.95       # 1 Hz passes
    assert np.max(np.abs(out_fast)) < 0.05       # 30 Hz is strongly attenuated


def test_filter_rejects_invalid_cutoff():
    with pytest.raises(ValueError):
        StreamingLowPass(60.0, 100.0)


@pytest.mark.parametrize("pitch", [-60.0, -10.0, 0.0, 30.0, 80.0])
def test_accel_tilt_pitch(pitch):
    g = 9.80665
    rad = math.radians(pitch)
    roll_out, pitch_out = accel_tilt_deg(-g * math.sin(rad), 0.0, g * math.cos(rad))
    assert pitch_out == pytest.approx(pitch)
    assert roll_out == pytest.approx(0.0, abs=1e-9)


def test_vector_magnitude():
    assert vector_magnitude(3, 4, 12) == 13


def make_packet(seq: int, accel_x: float = 0.0, fsr: int = 0) -> SensorPacket:
    return SensorPacket(timestamp_ms=1000 + seq * 10, sequence=seq,
                        accel_x=accel_x, accel_y=0.0, accel_z=9.80665,
                        gyro_x=0.0, gyro_y=1.0, gyro_z=0.0, fsr_raw=fsr)


def test_pipeline_produces_processed_samples():
    pipeline, tracker = ProcessingPipeline(), SequenceTracker()
    sample = None
    for seq in range(200):
        packet = make_packet(seq, fsr=2048)
        sample = pipeline.process(packet, tracker.check(packet))
    assert sample.t == pytest.approx(1.99)
    assert sample.accel_magnitude == pytest.approx(9.80665, rel=1e-3)
    assert sample.pitch_deg == pytest.approx(0.0, abs=1e-6)
    assert sample.fsr_pct == pytest.approx(50.0, abs=0.1)
    assert sample.gyro_y == pytest.approx(1.0)
    assert len(pipeline.buffer) == 200
    assert set(sample.to_dict()) >= {"t", "pitch_deg", "fsr_pct", "gyro_magnitude"}


def test_pipeline_resets_on_device_reset():
    pipeline, tracker = ProcessingPipeline(), SequenceTracker()
    for seq in range(100):
        p = make_packet(seq)
        pipeline.process(p, tracker.check(p))
    p = make_packet(0)               # sequence back to 0 -> device reset
    sample = pipeline.process(p, tracker.check(p))
    assert sample.t == 0.0
    assert len(pipeline.buffer) == 1
