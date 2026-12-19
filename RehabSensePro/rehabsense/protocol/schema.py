"""
Protocol schema: the single source of truth for the ESP32 <-> software contract.

The firmware developer and the software both follow docs/PROTOCOL.md; this
module is that document expressed as code. If the protocol changes, change
it here AND in docs/PROTOCOL.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

PROTOCOL_VERSION: int = 1
SUPPORTED_PROTOCOL_VERSIONS: frozenset[int] = frozenset({1})

MESSAGE_TYPE_DATA: str = "data"    # default when "type" is absent
MESSAGE_TYPE_HELLO: str = "hello"

UINT32_MAX: int = 2**32 - 1
STANDARD_GRAVITY: float = 9.80665  # m/s^2

# Hard physical limits = the widest ranges the MPU6050 can be configured to.
# A value outside these limits cannot come from a working sensor -> corrupt.
ACCEL_LIMIT_MS2: float = 16.0 * STANDARD_GRAVITY   # +-16 g  = +-156.9 m/s^2
GYRO_LIMIT_DPS: float = 2000.0                     # +-2000 deg/s
FSR_ADC_MIN: int = 0
FSR_ADC_MAX: int = 4095                            # ESP32 12-bit ADC

FieldKind = Literal["int", "float"]


@dataclass(frozen=True)
class FieldSpec:
    """Definition of one required field in a data packet."""

    name: str
    kind: FieldKind
    minimum: float
    maximum: float
    unit: str
    description: str


DATA_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("timestamp_ms", "int", 0, UINT32_MAX, "ms",
              "Device time since boot (ESP32 millis()), uint32"),
    FieldSpec("sequence", "int", 0, UINT32_MAX, "-",
              "Sample counter, +1 per sample, starts at 0 after boot, uint32"),
    FieldSpec("accel_x", "float", -ACCEL_LIMIT_MS2, ACCEL_LIMIT_MS2, "m/s^2",
              "Acceleration along sensor X axis"),
    FieldSpec("accel_y", "float", -ACCEL_LIMIT_MS2, ACCEL_LIMIT_MS2, "m/s^2",
              "Acceleration along sensor Y axis"),
    FieldSpec("accel_z", "float", -ACCEL_LIMIT_MS2, ACCEL_LIMIT_MS2, "m/s^2",
              "Acceleration along sensor Z axis"),
    FieldSpec("gyro_x", "float", -GYRO_LIMIT_DPS, GYRO_LIMIT_DPS, "deg/s",
              "Angular velocity around sensor X axis"),
    FieldSpec("gyro_y", "float", -GYRO_LIMIT_DPS, GYRO_LIMIT_DPS, "deg/s",
              "Angular velocity around sensor Y axis"),
    FieldSpec("gyro_z", "float", -GYRO_LIMIT_DPS, GYRO_LIMIT_DPS, "deg/s",
              "Angular velocity around sensor Z axis"),
    FieldSpec("fsr_raw", "int", FSR_ADC_MIN, FSR_ADC_MAX, "ADC count",
              "FSR406 voltage-divider reading, 12-bit raw ADC"),
)

REQUIRED_FIELD_NAMES: tuple[str, ...] = tuple(spec.name for spec in DATA_FIELDS)


def describe_protocol() -> dict:
    """Return a JSON-serialisable description of the protocol (used by the API)."""
    return {
        "protocol_version": PROTOCOL_VERSION,
        "supported_versions": sorted(SUPPORTED_PROTOCOL_VERSIONS),
        "framing": "newline-delimited JSON (one object per line, terminated by \\n)",
        "message_types": [MESSAGE_TYPE_DATA, MESSAGE_TYPE_HELLO],
        "fields": [
            {
                "name": s.name,
                "kind": s.kind,
                "minimum": s.minimum,
                "maximum": s.maximum,
                "unit": s.unit,
                "description": s.description,
            }
            for s in DATA_FIELDS
        ],
    }
