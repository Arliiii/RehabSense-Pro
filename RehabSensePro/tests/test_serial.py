"""Tests for hardware mode (Phase 11) without a real ESP32.

pyserial's loop:// and socket:// URLs stand in for the USB COM port, and
tools/fake_esp32.py plays the role of the firmware. Real COM-port behaviour
(drivers, DTR/RTS wiring, USB disconnects) can only be verified on hardware.
"""

import asyncio
import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import serial
from fastapi.testclient import TestClient

from rehabsense.main import create_app
from rehabsense.sources.base import SourceState
from rehabsense.sources.serial_source import LineSplitter, SerialSource, probe_port

PROJECT_ROOT = Path(__file__).resolve().parents[1]
HELLO = json.dumps({"v": 1, "type": "hello", "device": "RehabSense-ESP32", "firmware": "test",
                    "sample_rate_hz": 100, "accel_range_g": 4, "gyro_range_dps": 500})


def packet(seq: int) -> str:
    return json.dumps({"v": 1, "timestamp_ms": 1000 + seq * 10, "sequence": seq,
                       "accel_x": 0.0, "accel_y": 0.0, "accel_z": 9.81,
                       "gyro_x": 0.0, "gyro_y": 0.0, "gyro_z": 0.0, "fsr_raw": 100})


def feed(ser, data: bytes) -> None:
    try:
        for i in range(0, len(data), 1024):
            ser.write(data[i:i + 1024])
    except Exception:          # port closed by the test
        pass


def preloaded_opener(lines: list[str]):
    """Opener returning a loop:// port that already contains the given lines."""
    calls = {"count": 0}

    def opener(port, baud_rate, timeout, reset_on_connect=False):
        calls["count"] += 1
        ser = serial.serial_for_url("loop://", baudrate=baud_rate, timeout=timeout)
        data = "".join(line + "\n" for line in lines).encode("utf-8")
        # loop:// has a 4 KB buffer, so feed it from a thread like a real device would.
        threading.Thread(target=feed, args=(ser, data), daemon=True).start()
        return ser
    return opener, calls


# ------------------------------------------------------------ line splitting
def test_line_splitter_handles_partial_lines_and_crlf():
    splitter = LineSplitter(512)
    assert splitter.feed(b'{"a":1}\r\n{"b"') == ['{"a":1}']
    assert splitter.feed(b':2}\n') == ['{"b":2}']
    assert splitter.feed(b"") == []


def test_line_splitter_flushes_garbage_without_newline():
    splitter = LineSplitter(64)
    lines = splitter.feed(bytes(range(128, 256)) * 3)       # wrong baud rate: no newline ever
    assert lines and all(isinstance(line, str) for line in lines)


def test_serial_source_requires_port():
    with pytest.raises(ValueError):
        SerialSource("   ")


# ------------------------------------------------------------ SerialSource via loop://
def test_serial_source_reads_lines_from_loopback():
    lines = ["ets boot log", HELLO] + [packet(i) for i in range(50)]
    opener, calls = preloaded_opener(lines)

    async def run():
        source = SerialSource("loop://", 460800, opener=opener)
        await source.start()
        received = []

        async def collect():
            async for raw in source.lines():
                received.append(raw.text)
                if len(received) >= len(lines) + 1:      # + host "connected" marker
                    break
        await asyncio.wait_for(collect(), 5.0)
        state = source.state
        await source.stop()
        return source, received, state

    source, received, state = asyncio.run(run())
    assert received[0].startswith("[host] connected to loop://")
    assert received[1:] == lines
    assert state == SourceState.RUNNING and calls["count"] == 1
    assert source.lines_received == len(lines)
    assert source.state == SourceState.STOPPED


def test_serial_source_retries_when_port_cannot_open():
    attempts = {"count": 0}

    def failing_opener(*args, **kwargs):
        attempts["count"] += 1
        raise serial.SerialException("could not open port 'COM99'")

    async def run():
        source = SerialSource("COM99", opener=failing_opener)
        await source.start()
        await asyncio.sleep(2.6)                 # reconnect interval is 2 s
        state = source.state
        await source.stop()
        return source, state

    try:
        source, state = asyncio.run(run())
    except Exception as exc:                         # pragma: no cover - diagnostic
        pytest.fail(f"source raised instead of retrying: {exc}")
    assert attempts["count"] >= 2
    assert state == SourceState.DISCONNECTED
    assert "COM99" in (source.last_error or "")


def test_probe_reports_ok_for_valid_stream():
    opener, _ = preloaded_opener([HELLO] + [packet(i) for i in range(100)])
    report = probe_port("loop://", 460800, seconds=0.5, opener=opener)
    assert report["opened"] and report["verdict"] == "ok"
    assert report["valid_packets"] == 100
    assert report["device"]["device"] == "RehabSense-ESP32"
    assert report["sample_rate_hz"] == pytest.approx(100.0, abs=1.0)


def test_probe_reports_invalid_data_and_no_data():
    opener, _ = preloaded_opener(["\x95\xfa garbage", "{broken json"] * 10)
    assert probe_port("loop://", seconds=0.3, opener=opener)["verdict"] == "invalid_data"
    empty, _ = preloaded_opener([])
    assert probe_port("loop://", seconds=0.3, opener=empty)["verdict"] == "no_data"


def test_probe_reports_cannot_open():
    report = probe_port("COM_DOES_NOT_EXIST_123", seconds=0.2)
    assert report["verdict"] == "cannot_open" and report["hints"]


# ------------------------------------------------------------ end to end with fake_esp32
def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def fake_esp32():
    port = free_port()
    proc = subprocess.Popen([sys.executable, str(PROJECT_ROOT / "tools" / "fake_esp32.py"),
                             "--port", str(port), "--seed", "5"],
                            cwd=str(PROJECT_ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            if proc.poll() is not None:
                pytest.fail(proc.stdout.read().decode(errors="replace"))
            time.sleep(0.1)
    # The probe connection above was accepted and closed; give the server a moment.
    time.sleep(0.3)
    yield f"socket://127.0.0.1:{port}"
    proc.terminate()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()


def test_hardware_mode_end_to_end_with_fake_esp32(fake_esp32):
    with TestClient(create_app()) as client:
        info = client.get("/api/hardware/info").json()
        assert info["baud_rate"] == 460800 and info["firmware_present"]
        assert "count" in client.get("/api/hardware/ports").json()

        started = client.post("/api/acquisition/start", json={"mode": "hardware", "port": fake_esp32})
        assert started.status_code == 200, started.text
        status = {}
        deadline = time.time() + 10
        while time.time() < deadline:
            status = client.get("/api/acquisition/status").json()
            if status["link_state"] == "streaming" and status["lines_received"] > 150:
                break
            time.sleep(0.2)
        assert status["mode"] == "hardware"
        # The fake device declares itself simulated, so the data stays labelled SIMULATED.
        assert status["is_simulated"] is True, (status["device"], status["log_lines"])
        assert status["link_state"] == "streaming", status
        assert status["device"] and status["device"]["device"]
        assert status["effective_rate_hz"] == pytest.approx(100, abs=10)

        busy = client.post("/api/hardware/probe", json={"port": fake_esp32, "seconds": 1})
        assert busy.status_code == 409
        client.post("/api/acquisition/stop")
