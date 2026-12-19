"""
Core data models shared by every layer of RehabSense Pro.

These classes are deliberately plain dataclasses (no framework dependency) so
that the protocol, processing and storage layers can use them freely.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class SensorPacket:
    """One validated sensor sample, as defined in docs/PROTOCOL.md.

    Units:
        accel_*  : m/s^2
        gyro_*   : degrees/second
        fsr_raw  : raw 12-bit ADC count (0..4095)
        timestamp_ms : device time in milliseconds (ESP32 millis())
    """

    timestamp_ms: int
    sequence: int
    accel_x: float
    accel_y: float
    accel_z: float
    gyro_x: float
    gyro_y: float
    gyro_z: float
    fsr_raw: int
    protocol_version: int = 1
    host_time: float = 0.0  # host arrival time (time.perf_counter); statistics only

    @property
    def accel(self) -> tuple[float, float, float]:
        return (self.accel_x, self.accel_y, self.accel_z)

    @property
    def gyro(self) -> tuple[float, float, float]:
        return (self.gyro_x, self.gyro_y, self.gyro_z)

    def to_dict(self) -> dict[str, Any]:
        """Return the packet in wire format (same keys as the JSON protocol)."""
        return {
            "v": self.protocol_version,
            "timestamp_ms": self.timestamp_ms,
            "sequence": self.sequence,
            "accel_x": self.accel_x,
            "accel_y": self.accel_y,
            "accel_z": self.accel_z,
            "gyro_x": self.gyro_x,
            "gyro_y": self.gyro_y,
            "gyro_z": self.gyro_z,
            "fsr_raw": self.fsr_raw,
        }


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """Optional 'hello' message sent once by the device after boot."""

    device: str = "unknown"
    firmware: str = "unknown"
    sample_rate_hz: float | None = None
    accel_range_g: float | None = None
    gyro_range_dps: float | None = None
    protocol_version: int = 1
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class LogLine:
    """A non-JSON text line (e.g. ESP32 boot messages). Logged, never an error."""

    text: str
