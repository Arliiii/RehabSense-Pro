"""Tests for PacketParser: every validation rule in docs/PROTOCOL.md section 5."""

import json

import pytest

from rehabsense.models import DeviceInfo, LogLine, SensorPacket
from rehabsense.protocol.parser import PacketParser, ParseError, ParseErrorCode

# The example packet from the project brief.
VALID_PACKET = {
    "timestamp_ms": 12500, "sequence": 1250,
    "accel_x": 0.12, "accel_y": 0.45, "accel_z": 9.72,
    "gyro_x": 12.4, "gyro_y": 2.8, "gyro_z": 0.6,
    "fsr_raw": 2450,
}

parser = PacketParser()


def make_line(**overrides) -> str:
    packet = {**VALID_PACKET, **overrides}
    return json.dumps(packet) + "\n"


def assert_error(result, code: ParseErrorCode):
    assert isinstance(result, ParseError), f"expected ParseError, got {result!r}"
    assert result.code == code


# ----------------------------------------------------------------- valid data
def test_valid_packet_from_brief_is_accepted():
    result = parser.parse(make_line(), host_time=1.5)
    assert isinstance(result, SensorPacket)
    assert result.sequence == 1250
    assert result.accel == (0.12, 0.45, 9.72)
    assert result.gyro == (12.4, 2.8, 0.6)
    assert result.fsr_raw == 2450
    assert result.protocol_version == 1          # "v" absent -> version 1
    assert result.host_time == 1.5


def test_explicit_version_and_crlf_are_accepted():
    result = parser.parse(json.dumps({"v": 1, **VALID_PACKET}) + "\r\n")
    assert isinstance(result, SensorPacket)


def test_integer_values_allowed_for_float_fields():
    assert isinstance(parser.parse(make_line(accel_x=0, gyro_z=-3)), SensorPacket)


def test_unknown_extra_fields_are_ignored():
    assert isinstance(parser.parse(make_line(battery_mv=3700)), SensorPacket)


def test_round_trip_via_to_dict():
    packet = parser.parse(make_line())
    again = parser.parse(json.dumps(packet.to_dict()))
    assert again == packet


# ------------------------------------------------------------ non-data lines
@pytest.mark.parametrize("line", ["", "\n", "ets Jun  8 2016 00:22:57", "MPU6050 ready"])
def test_text_lines_are_log_lines_not_errors(line):
    assert isinstance(parser.parse(line), LogLine)


def test_hello_message_is_parsed():
    hello = {"v": 1, "type": "hello", "device": "rehabsense-esp32", "firmware": "0.1.0",
             "sample_rate_hz": 100, "accel_range_g": 4, "gyro_range_dps": 500, "fsr_divider_ohm": 10000}
    result = parser.parse(json.dumps(hello))
    assert isinstance(result, DeviceInfo)
    assert result.device == "rehabsense-esp32"
    assert result.sample_rate_hz == 100.0
    assert result.extra == {"fsr_divider_ohm": 10000}


# --------------------------------------------------------------- corruption
@pytest.mark.parametrize("line", [
    '{"timestamp_ms": 12500, "sequence": 1250, "accel_x": 0.1',   # truncated
    '{"timestamp_ms": 12500,, "sequence": 1}',                    # broken syntax
    '{\x00\x13garbage',                                           # line noise
])
def test_corrupted_json_is_rejected(line):
    assert_error(parser.parse(line), ParseErrorCode.INVALID_JSON)


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_numbers_are_rejected(constant):
    line = make_line().replace('"accel_x": 0.12', f'"accel_x": {constant}')
    assert_error(parser.parse(line), ParseErrorCode.INVALID_JSON)


def test_too_long_line_is_rejected():
    assert_error(parser.parse("{" + "x" * 600 + "}"), ParseErrorCode.LINE_TOO_LONG)


# ------------------------------------------------------------ schema errors
def test_missing_field_is_rejected():
    packet = dict(VALID_PACKET)
    del packet["fsr_raw"]
    assert_error(parser.parse(json.dumps(packet)), ParseErrorCode.MISSING_FIELD)


@pytest.mark.parametrize("overrides", [
    {"sequence": 12.5},        # float where int required
    {"sequence": "1250"},      # string
    {"fsr_raw": True},         # bool is not an int in this protocol
    {"accel_x": None},
    {"gyro_y": "2.8"},
])
def test_wrong_types_are_rejected(overrides):
    assert_error(parser.parse(make_line(**overrides)), ParseErrorCode.INVALID_TYPE)


@pytest.mark.parametrize("overrides", [
    {"fsr_raw": 4096},
    {"fsr_raw": -1},
    {"accel_z": 200.0},
    {"gyro_x": -2500.0},
    {"sequence": -1},
    {"timestamp_ms": 2**32},
])
def test_out_of_range_values_are_rejected(overrides):
    assert_error(parser.parse(make_line(**overrides)), ParseErrorCode.OUT_OF_RANGE)


def test_unsupported_version_is_rejected():
    assert_error(parser.parse(make_line(v=2)), ParseErrorCode.UNSUPPORTED_VERSION)


def test_unknown_message_type_is_rejected():
    assert_error(parser.parse(make_line(type="telemetry")), ParseErrorCode.UNKNOWN_TYPE)


def test_json_array_line_is_treated_as_log_line():
    # Only lines starting with "{" are protocol messages; anything else is logged.
    assert isinstance(parser.parse("[1, 2, 3]"), LogLine)
