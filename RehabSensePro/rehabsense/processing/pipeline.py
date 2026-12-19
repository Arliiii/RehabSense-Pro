"""
ProcessingPipeline: SensorPacket -> ProcessedSample, one sample at a time.

Steps for every packet:
    1. 4th-order Butterworth low-pass (15 Hz) on accelerometer, gyroscope and FSR
    2. accelerometer tilt (roll, pitch)                         [Phase 1]
    3. calibration: gyro bias removal, neutral-position offset   [Phase 5]
    4. complementary filter: gyro + accelerometer -> fused angle [Phase 5]
    5. anatomical mapping: wrist flexion(+)/extension(-) angle and angular velocity
    6. relative grip (% of ADC full scale, or % of calibrated max grip)
    7. ring buffer of the last seconds (raw-ish channels)

The same pipeline processes live data, replays and offline session analysis,
so every number shown live can be reproduced from a recording.

The time base is the DEVICE timestamp (seq.device_time_ms), never the PC clock.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from rehabsense.config import CONFIG
from rehabsense.models import SensorPacket
from rehabsense.processing.buffers import RingBuffer
from rehabsense.processing.calibration import Calibration, CalibrationCollector
from rehabsense.processing.filters import StreamingLowPass
from rehabsense.processing.orientation import ComplementaryFilter, accel_tilt_deg, vector_magnitude
from rehabsense.protocol.schema import FSR_ADC_MAX
from rehabsense.protocol.sequence import SequenceResult, SequenceStatus

# Channel order inside the ring buffer
BUFFER_CHANNELS = ("t", "accel_x", "accel_y", "accel_z", "gyro_x", "gyro_y", "gyro_z",
                   "fsr_pct", "pitch_deg", "roll_deg")

_AXIS_INDEX = {"x": 0, "y": 1, "z": 2}


@dataclass(frozen=True, slots=True)
class ProcessedSample:
    t: float                 # device time in seconds since the stream (segment) started
    sequence: int
    accel_x: float           # m/s^2, low-pass filtered
    accel_y: float
    accel_z: float
    gyro_x: float            # deg/s, low-pass filtered, gyro bias removed
    gyro_y: float
    gyro_z: float
    fsr_raw: int
    fsr_pct: float           # filtered FSR as % of ADC full scale (relative only)
    roll_deg: float          # accelerometer-only tilt (Phase 1 value, for comparison)
    pitch_deg: float
    accel_magnitude: float   # m/s^2, ~9.81 at rest
    gyro_magnitude: float    # deg/s
    wrist_angle_deg: float   # fused, relative to neutral: + flexion, - extension
    wrist_velocity_dps: float
    roll_fused_deg: float    # fused rotation about the board x axis, relative to neutral
    grip_pct: float          # relative grip on the active scale (see Calibration)

    def to_dict(self) -> dict:
        data = asdict(self)
        # Round for compact WebSocket messages
        return {k: (round(v, 3) if isinstance(v, float) else v) for k, v in data.items()}


class ProcessingPipeline:
    def __init__(self, sample_rate_hz: float = CONFIG.sampling.sample_rate_hz,
                 cutoff_hz: float = CONFIG.processing.lowpass_cutoff_hz,
                 buffer_seconds: float = CONFIG.processing.buffer_seconds,
                 calibration: Calibration | None = None) -> None:
        self.sample_rate_hz = sample_rate_hz
        self.imu_filter = StreamingLowPass(cutoff_hz, sample_rate_hz, channels=6)
        self.fsr_filter = StreamingLowPass(cutoff_hz, sample_rate_hz, channels=1)
        self.buffer = RingBuffer(int(buffer_seconds * sample_rate_hz), len(BUFFER_CHANNELS))
        tau = CONFIG.analysis.complementary_time_constant_s
        self.pitch_filter = ComplementaryFilter(tau)
        self.roll_filter = ComplementaryFilter(tau)
        self.calibration = calibration or Calibration()
        self.collector = CalibrationCollector()
        self.samples_processed = 0
        self.resets = 0
        self._last_t: float | None = None
        mounting = CONFIG.mounting
        self._flex_axis = _AXIS_INDEX[mounting.flexion_gyro_axis]
        self._flex_sign = 1.0 if mounting.flexion_sign >= 0 else -1.0

    def reset(self) -> None:
        """Clear all history. Called on device reset or long data gaps."""
        self.imu_filter.reset()
        self.fsr_filter.reset()
        self.pitch_filter.reset()
        self.roll_filter.reset()
        self.buffer.clear()
        self._last_t = None
        self.resets += 1

    def process(self, packet: SensorPacket, seq: SequenceResult) -> ProcessedSample:
        if seq.status is SequenceStatus.RESET or (
                seq.status is SequenceStatus.GAP
                and seq.missing > CONFIG.protocol.max_interpolated_gap):
            self.reset()

        ax, ay, az, gx, gy, gz = (float(v) for v in self.imu_filter.process(
            (packet.accel_x, packet.accel_y, packet.accel_z,
             packet.gyro_x, packet.gyro_y, packet.gyro_z)))
        fsr_pct = max(float(self.fsr_filter.process((packet.fsr_raw * 100.0 / FSR_ADC_MAX,))[0]), 0.0)
        roll, pitch = accel_tilt_deg(ax, ay, az)
        t = seq.device_time_ms / 1000.0
        dt = 0.0 if self._last_t is None else t - self._last_t
        self._last_t = t

        cal = self.calibration
        bx, by, bz = cal.gyro_bias_dps
        gx_c, gy_c, gz_c = gx - bx, gy - by, gz - bz

        pitch_fused = self.pitch_filter.update(pitch, gy_c, dt)
        roll_fused = self.roll_filter.update(roll, gx_c, dt)

        if self.collector.active:
            if self.collector.add(t, (gx, gy, gz), (ax, ay, az), pitch_fused, roll_fused, fsr_pct):
                self._pending_calibration_done = True

        pitch_rel = pitch_fused - cal.neutral_pitch_deg
        roll_rel = roll_fused - cal.neutral_roll_deg
        if self._flex_axis == 1:
            angle, velocity = pitch_rel, gy_c
        elif self._flex_axis == 0:
            angle, velocity = roll_rel, gx_c
        else:   # z axis cannot be observed by the accelerometer; gyro only (drifts)
            angle, velocity = pitch_rel, gz_c

        sample = ProcessedSample(
            t=t, sequence=packet.sequence,
            accel_x=ax, accel_y=ay, accel_z=az,
            gyro_x=gx_c, gyro_y=gy_c, gyro_z=gz_c,
            fsr_raw=packet.fsr_raw, fsr_pct=fsr_pct,
            roll_deg=roll, pitch_deg=pitch,
            accel_magnitude=vector_magnitude(ax, ay, az),
            gyro_magnitude=vector_magnitude(gx_c, gy_c, gz_c),
            wrist_angle_deg=self._flex_sign * angle,
            wrist_velocity_dps=self._flex_sign * velocity,
            roll_fused_deg=roll_rel,
            grip_pct=cal.grip_percent(fsr_pct),
        )
        self.buffer.append((t, ax, ay, az, gx_c, gy_c, gz_c, fsr_pct, pitch, roll))
        self.samples_processed += 1
        return sample

    # ------------------------------------------------------------ calibration
    _pending_calibration_done: bool = False

    def calibration_ready(self) -> bool:
        """True once after a calibration window has collected enough data."""
        if self._pending_calibration_done:
            self._pending_calibration_done = False
            return True
        return False
