"""
SensorDataGenerator: turns the motion model into protocol-compliant JSON lines.

This class is synchronous and has no timing: it simply produces "the next
sample". That makes it easy to test and lets tools generate files offline.
SimulatedSource (simulated.py) adds real-time pacing on top of it.

Each sample becomes exactly the JSON line an ESP32 would send (docs/PROTOCOL.md),
so the simulated data passes through the same PacketParser as real data.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

import numpy as np

from rehabsense.config import CONFIG
from rehabsense.protocol.schema import FSR_ADC_MAX, FSR_ADC_MIN, PROTOCOL_VERSION
from rehabsense.sources.motion_model import MotionModel, TruthState
from rehabsense.sources.scenarios import Scenario

SIMULATED_DEVICE_NAME = "rehabsense-simulator"
SIMULATED_FIRMWARE = "sim-1.0"
BOOT_OFFSET_MS = 1500  # pretend the "device" booted 1.5 s before streaming starts


@dataclass(frozen=True)
class GeneratedSample:
    """One generated sample: the wire packet plus the ground truth behind it."""

    sequence: int
    time_s: float
    packet: dict
    truth: TruthState

    def truth_dict(self) -> dict:
        """Compact ground-truth record (stored in recordings for algorithm validation)."""
        return {
            "t": round(self.time_s, 4),
            "wrist_angle_deg": round(self.truth.wrist_angle_deg, 4),
            "wrist_velocity_dps": round(self.truth.wrist_velocity_dps, 4),
            "grip_force_n": round(self.truth.grip_force_n, 4),
        }


class SensorDataGenerator:
    def __init__(self, scenario: Scenario, seed: int | None = None,
                 sample_rate_hz: float = CONFIG.sampling.sample_rate_hz) -> None:
        self.scenario = scenario
        self.seed = scenario.default_seed if seed is None else seed
        self.sample_rate_hz = sample_rate_hz
        self.model = MotionModel(scenario.motion)
        self.rng = np.random.default_rng(self.seed)

        params = scenario.motion
        # Constant per-run gyroscope bias, like a real uncalibrated MPU6050.
        self.gyro_bias = tuple(float(b) for b in
                               self.rng.uniform(-params.gyro_bias_max_dps,
                                                params.gyro_bias_max_dps, size=3))
        self.sequence = 0            # per-boot packet counter (restarts after a simulated reset)
        self.sample_index = 0        # global sample counter: drives the motion (time never resets)
        self.boot_index = 0          # sample_index at the last (simulated) boot
        self.fault_counts = {"dropped": 0, "corrupted": 0, "duplicated": 0, "resets": 0}

    # ---------------------------------------------------------------- samples
    def next_sample(self) -> GeneratedSample:
        """Generate the next sample (always advances the sequence counter)."""
        params = self.scenario.motion
        faults = self.scenario.faults
        seq = self.sequence
        self.sequence += 1
        t = self.sample_index / self.sample_rate_hz
        self.sample_index += 1

        truth = self.model.truth(t)
        accel, gyro = self.model.ideal_imu(truth)
        noise = params.noise_scale
        accel_noise = self.rng.normal(0.0, params.accel_noise_ms2 * noise, size=3)
        gyro_noise = self.rng.normal(0.0, params.gyro_noise_dps * noise, size=3)

        fsr = (self.model.ideal_fsr_adc(truth.grip_force_n)
               + self.rng.normal(0.0, params.fsr_noise_adc * noise))
        fsr_raw = int(min(max(round(fsr), FSR_ADC_MIN), FSR_ADC_MAX))

        timestamp_ms = BOOT_OFFSET_MS + seq * 1000.0 / self.sample_rate_hz
        if faults.timing_jitter_ms > 0:
            timestamp_ms += float(self.rng.normal(0.0, faults.timing_jitter_ms))

        packet = {
            "v": PROTOCOL_VERSION,
            "timestamp_ms": max(int(round(timestamp_ms)), 0),
            "sequence": seq,
            "accel_x": round(accel[0] + float(accel_noise[0]), 3),
            "accel_y": round(accel[1] + float(accel_noise[1]), 3),
            "accel_z": round(accel[2] + float(accel_noise[2]), 3),
            "gyro_x": round(gyro[0] + self.gyro_bias[0] + float(gyro_noise[0]), 2),
            "gyro_y": round(gyro[1] + self.gyro_bias[1] + float(gyro_noise[1]), 2),
            "gyro_z": round(gyro[2] + self.gyro_bias[2] + float(gyro_noise[2]), 2),
            "fsr_raw": fsr_raw,
        }
        return GeneratedSample(seq, t, packet, truth)

    @staticmethod
    def encode(packet: dict) -> str:
        """Compact JSON line, identical in format to the ESP32 firmware output."""
        return json.dumps(packet, separators=(",", ":"))

    def next_raw(self) -> list[tuple[str, dict | None]]:
        """Return (line, truth) pairs for the next sample after fault injection.

        Normally one pair. A dropped sample gives [], a duplicated one gives two
        identical lines, a corrupted one gives one damaged line. When a simulated
        device reset is due, the boot lines are emitted first and the sequence
        counter and device clock restart from zero (like a real ESP32 reboot).
        Log/hello lines carry truth=None.
        """
        faults = self.scenario.faults
        out: list[tuple[str, dict | None]] = []

        if faults.reset_interval_s > 0 and self.sample_index > self.boot_index and (
                (self.sample_index - self.boot_index) / self.sample_rate_hz >= faults.reset_interval_s):
            self.sequence = 0
            self.boot_index = self.sample_index
            self.fault_counts["resets"] += 1
            out.extend((line, None) for line in self.startup_lines())

        sample = self.next_sample()
        line = self.encode(sample.packet)
        truth = sample.truth_dict()

        roll = float(self.rng.random()) if (faults.drop_probability or faults.corrupt_probability
                                            or faults.duplicate_probability) else 1.0
        if roll < faults.drop_probability:
            self.fault_counts["dropped"] += 1
            return out
        roll -= faults.drop_probability
        if roll < faults.corrupt_probability:
            self.fault_counts["corrupted"] += 1
            cut = int(self.rng.integers(5, max(6, len(line) - 5)))
            out.append((line[:cut], truth))           # truncated line = typical serial damage
            return out
        roll -= faults.corrupt_probability
        if roll < faults.duplicate_probability:
            self.fault_counts["duplicated"] += 1
            out.extend([(line, truth), (line, truth)])
            return out
        out.append((line, truth))
        return out

    def next_lines(self) -> list[str]:
        """Same as next_raw() but text only."""
        return [line for line, _ in self.next_raw()]

    # ------------------------------------------------------------- start-up
    def startup_lines(self) -> list[str]:
        """Lines a freshly booted device prints before streaming: a log line and a hello."""
        params = self.scenario.motion
        hello = {
            "v": PROTOCOL_VERSION,
            "type": "hello",
            "device": SIMULATED_DEVICE_NAME,
            "firmware": SIMULATED_FIRMWARE,
            "sample_rate_hz": self.sample_rate_hz,
            "accel_range_g": 4,
            "gyro_range_dps": 500,
            "scenario": self.scenario.key,
            "seed": self.seed,
            "simulated": True,
        }
        return [f"RehabSense simulator ready (scenario={self.scenario.key}, seed={self.seed})",
                self.encode(hello)]

    @property
    def gyro_bias_magnitude(self) -> float:
        return math.sqrt(sum(b * b for b in self.gyro_bias))
