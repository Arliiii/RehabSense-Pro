"""
PacketParser: converts one raw text line into a validated object.

Every data source (simulator, ESP32 serial, replay file) produces raw text
lines. ALL of them pass through this parser, so the protocol is exercised
identically in simulation and hardware mode.

parse() returns exactly one of:
    SensorPacket  - a valid data packet
    DeviceInfo    - a valid "hello" message
    LogLine       - a non-JSON text line (boot/debug output), not an error
    ParseError    - a corrupted or invalid line (counted, then discarded)
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from enum import Enum
from typing import Any, Union

from rehabsense.config import CONFIG
from rehabsense.models import DeviceInfo, LogLine, SensorPacket
from rehabsense.protocol.schema import (
    DATA_FIELDS,
    MESSAGE_TYPE_DATA,
    MESSAGE_TYPE_HELLO,
    PROTOCOL_VERSION,
    SUPPORTED_PROTOCOL_VERSIONS,
    FieldSpec,
)


class ParseErrorCode(str, Enum):
    LINE_TOO_LONG = "line_too_long"
    INVALID_JSON = "invalid_json"
    NOT_AN_OBJECT = "not_an_object"
    UNSUPPORTED_VERSION = "unsupported_version"
    UNKNOWN_TYPE = "unknown_type"
    MISSING_FIELD = "missing_field"
    INVALID_TYPE = "invalid_type"
    OUT_OF_RANGE = "out_of_range"


@dataclass(frozen=True, slots=True)
class ParseError:
    code: ParseErrorCode
    message: str
    line: str

    @property
    def is_corrupt(self) -> bool:
        """True for transport-level damage (broken bytes/JSON), False for schema violations."""
        return self.code in (ParseErrorCode.LINE_TOO_LONG, ParseErrorCode.INVALID_JSON,
                             ParseErrorCode.NOT_AN_OBJECT)


ParseResult = Union[SensorPacket, DeviceInfo, LogLine, ParseError]


class _NonFiniteConstant(ValueError):
    """Raised when the JSON contains NaN / Infinity / -Infinity."""


def _reject_constant(name: str) -> Any:
    # Python's json module accepts NaN and Infinity by default; the protocol does not.
    raise _NonFiniteConstant(name)


def _is_int(value: Any) -> bool:
    # bool is a subclass of int in Python, so it must be excluded explicitly.
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


class PacketParser:
    """Stateless line parser and validator. Safe to share between sources."""

    def __init__(self, max_line_bytes: int = CONFIG.protocol.max_line_bytes) -> None:
        self.max_line_bytes = max_line_bytes

    # ------------------------------------------------------------------ public
    def parse(self, line: str, host_time: float = 0.0) -> ParseResult:
        if len(line.encode("utf-8", errors="replace")) > self.max_line_bytes:
            return ParseError(ParseErrorCode.LINE_TOO_LONG,
                              f"line exceeds {self.max_line_bytes} bytes", line[:80])

        text = line.strip()
        if not text.startswith("{"):
            # Boot messages, debug prints and empty lines are not protocol messages.
            return LogLine(text)

        try:
            obj = json.loads(text, parse_constant=_reject_constant)
        except _NonFiniteConstant as exc:
            return ParseError(ParseErrorCode.INVALID_JSON,
                              f"non-finite number '{exc}' is not allowed", text)
        except (json.JSONDecodeError, RecursionError) as exc:
            return ParseError(ParseErrorCode.INVALID_JSON, str(exc), text)

        if not isinstance(obj, dict):
            return ParseError(ParseErrorCode.NOT_AN_OBJECT, "top-level JSON must be an object", text)

        version = obj.get("v", PROTOCOL_VERSION)
        if not _is_int(version) or version not in SUPPORTED_PROTOCOL_VERSIONS:
            return ParseError(ParseErrorCode.UNSUPPORTED_VERSION,
                              f"protocol version {version!r} is not supported", text)

        message_type = obj.get("type", MESSAGE_TYPE_DATA)
        if message_type == MESSAGE_TYPE_DATA:
            return self._parse_data(obj, version, host_time, text)
        if message_type == MESSAGE_TYPE_HELLO:
            return self._parse_hello(obj, version)
        return ParseError(ParseErrorCode.UNKNOWN_TYPE,
                          f"unknown message type {message_type!r}", text)

    # ----------------------------------------------------------------- helpers
    @staticmethod
    def _check_field(spec: FieldSpec, obj: dict[str, Any], text: str) -> ParseError | None:
        if spec.name not in obj:
            return ParseError(ParseErrorCode.MISSING_FIELD, f"missing field '{spec.name}'", text)

        value = obj[spec.name]
        type_ok = _is_int(value) if spec.kind == "int" else _is_number(value)
        if not type_ok:
            return ParseError(ParseErrorCode.INVALID_TYPE,
                              f"field '{spec.name}' must be {spec.kind}, got {value!r}", text)

        if not (spec.minimum <= value <= spec.maximum):
            return ParseError(ParseErrorCode.OUT_OF_RANGE,
                              f"field '{spec.name}'={value} outside "
                              f"[{spec.minimum}, {spec.maximum}] {spec.unit}", text)
        return None

    def _parse_data(self, obj: dict[str, Any], version: int, host_time: float,
                    text: str) -> SensorPacket | ParseError:
        for spec in DATA_FIELDS:
            error = self._check_field(spec, obj, text)
            if error is not None:
                return error

        return SensorPacket(
            timestamp_ms=obj["timestamp_ms"],
            sequence=obj["sequence"],
            accel_x=float(obj["accel_x"]),
            accel_y=float(obj["accel_y"]),
            accel_z=float(obj["accel_z"]),
            gyro_x=float(obj["gyro_x"]),
            gyro_y=float(obj["gyro_y"]),
            gyro_z=float(obj["gyro_z"]),
            fsr_raw=obj["fsr_raw"],
            protocol_version=version,
            host_time=host_time,
        )

    @staticmethod
    def _parse_hello(obj: dict[str, Any], version: int) -> DeviceInfo:
        def optional_number(key: str) -> float | None:
            value = obj.get(key)
            return float(value) if _is_number(value) else None

        known = {"v", "type", "device", "firmware", "sample_rate_hz",
                 "accel_range_g", "gyro_range_dps"}
        return DeviceInfo(
            device=str(obj.get("device", "unknown")),
            firmware=str(obj.get("firmware", "unknown")),
            sample_rate_hz=optional_number("sample_rate_hz"),
            accel_range_g=optional_number("accel_range_g"),
            gyro_range_dps=optional_number("gyro_range_dps"),
            protocol_version=version,
            extra={k: v for k, v in obj.items() if k not in known},
        )
