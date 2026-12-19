"""Tests for WiFi hardware mode (TCP) without a real ESP32.

tools/fake_esp32.py plays the ESP32 in both directions:
    connect mode - fake runs a TCP server, the PC connects (like LINK_WIFI_SERVER)
    listen mode  - the PC listens, the fake connects (like LINK_WIFI_CLIENT)
Real WiFi (2.4 GHz radio, router, Windows Firewall) can only be verified with hardware.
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
from fastapi.testclient import TestClient

from rehabsense.main import create_app
from rehabsense.sources.base import SourceState
from rehabsense.sources.wifi_source import WifiSource, local_ipv4_addresses, probe_wifi, validate_wifi

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FAKE = str(PROJECT_ROOT / "tools" / "fake_esp32.py")


def packet(seq: int) -> str:
    return json.dumps({"v": 1, "timestamp_ms": 1000 + seq * 10, "sequence": seq,
                       "accel_x": 0.0, "accel_y": 0.0, "accel_z": 9.81,
                       "gyro_x": 0.0, "gyro_y": 0.0, "gyro_z": 0.0, "fsr_raw": 100})


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_port(port: int, proc: subprocess.Popen, timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                time.sleep(0.3)
                return
        except OSError:
            if proc.poll() is not None:
                pytest.fail(proc.stdout.read().decode(errors="replace"))
            time.sleep(0.1)
    pytest.fail("fake ESP32 did not start")


def stop_process(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()


class OneShotServer:
    """Tiny TCP server: sends the given lines to each client, then keeps the connection open."""

    def __init__(self, lines: list[str], close_after: bool = False) -> None:
        self.data = "".join(line + "\n" for line in lines).encode("utf-8")
        self.close_after = close_after
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.accepted = 0
        self._stop = threading.Event()
        self._conns: list[socket.socket] = []
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except OSError:
                continue
            self.accepted += 1
            conn.sendall(self.data)
            if self.close_after:
                conn.close()
            else:
                self._conns.append(conn)

    def close(self) -> None:
        self._stop.set()
        self.thread.join(2)
        for conn in self._conns:
            conn.close()
        self.sock.close()


# ------------------------------------------------------------ validation / helpers
def test_validate_wifi_settings():
    assert validate_wifi("connect", " 192.168.1.50 ", None) == ("connect", "192.168.1.50", 3333)
    assert validate_wifi("listen", None, None) == ("listen", "0.0.0.0", 5005)
    with pytest.raises(ValueError):
        validate_wifi("connect", "", None)
    with pytest.raises(ValueError):
        validate_wifi("connect", "http://x", None)
    with pytest.raises(ValueError):
        validate_wifi("udp", "x", None)


def test_local_addresses_are_ipv4_and_not_loopback():
    for ip in local_ipv4_addresses():
        parts = ip.split(".")
        assert len(parts) == 4 and not ip.startswith("127.")


# ------------------------------------------------------------ source behaviour
def test_wifi_connect_reads_lines_and_reports_transport():
    lines = ['{"v":1,"type":"hello","device":"RehabSense-ESP32","firmware":"t","sample_rate_hz":100}'] + \
            [packet(i) for i in range(30)]
    server = OneShotServer(lines)

    async def run():
        source = WifiSource("connect", "127.0.0.1", server.port)
        await source.start()
        received = []

        async def collect():
            async for raw in source.lines():
                received.append(raw.text)
                if len(received) >= len(lines) + 1:
                    break
        await asyncio.wait_for(collect(), 5.0)
        info = source.describe()
        await source.stop()
        return received, info

    try:
        received, info = asyncio.run(run())
    finally:
        server.close()
    assert "over WiFi" in received[0]
    assert received[1:] == lines
    assert info["transport"] == "wifi" and info["wifi_mode"] == "connect"
    assert info["state"] == SourceState.RUNNING.value or info["state"] == SourceState.RUNNING


def test_wifi_reconnects_when_device_disappears():
    server = OneShotServer([packet(i) for i in range(5)], close_after=True)

    async def run():
        source = WifiSource("connect", "127.0.0.1", server.port)
        await source.start()
        await asyncio.sleep(2.8)            # reconnect interval is 2 s
        state = (source.connects, source.disconnects, source.last_error)
        await source.stop()
        return state

    try:
        connects, disconnects, last_error = asyncio.run(run())
    finally:
        server.close()
    assert connects >= 2 and disconnects >= 1
    assert server.accepted >= 2


def test_wifi_connect_refused_keeps_retrying():
    port = free_port()

    async def run():
        source = WifiSource("connect", "127.0.0.1", port)
        await source.start()
        await asyncio.sleep(0.5)
        state, error = source.state, source.last_error
        await source.stop()
        return state, error

    state, error = asyncio.run(run())
    assert state == SourceState.DISCONNECTED
    assert error and str(port) in error


def test_probe_wifi_connect_ok_and_cannot_open():
    lines = [packet(i) for i in range(100)]
    server = OneShotServer(lines)
    try:
        report = probe_wifi("connect", "127.0.0.1", server.port, seconds=0.6)
    finally:
        server.close()
    assert report["verdict"] == "ok" and report["valid_packets"] == 100
    assert report["transport"] == "wifi"
    bad = probe_wifi("connect", "127.0.0.1", free_port(), seconds=0.5)
    assert bad["verdict"] == "cannot_open" and any("same WiFi" in h for h in bad["hints"])


# ------------------------------------------------------------ end to end with fake_esp32
def test_wifi_connect_mode_end_to_end_with_fake_esp32():
    port = free_port()
    proc = subprocess.Popen([sys.executable, FAKE, "--port", str(port), "--seed", "3"], cwd=str(PROJECT_ROOT),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        wait_port(port, proc)
        with TestClient(create_app()) as client:
            started = client.post("/api/acquisition/start",
                                  json={"mode": "hardware", "transport": "wifi", "wifi_mode": "connect",
                                        "host": "127.0.0.1", "tcp_port": port})
            assert started.status_code == 200, started.text
            status = wait_streaming(client)
            assert status["source"]["transport"] == "wifi"
            assert status["is_simulated"] is True                  # fake says "simulated": true
            assert status["device"] and status["device"]["device"]
            assert client.post("/api/hardware/probe", json={"transport": "wifi", "host": "127.0.0.1",
                                                            "tcp_port": port}).status_code == 409
            client.post("/api/acquisition/stop")
    finally:
        stop_process(proc)


def test_wifi_listen_mode_end_to_end_with_fake_esp32():
    port = free_port()
    with TestClient(create_app()) as client:
        started = client.post("/api/acquisition/start",
                              json={"mode": "hardware", "transport": "wifi", "wifi_mode": "listen",
                                    "tcp_port": port})
        assert started.status_code == 200, started.text
        proc = subprocess.Popen([sys.executable, FAKE, "--connect", f"127.0.0.1:{port}"],
                                cwd=str(PROJECT_ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            status = wait_streaming(client, timeout=15)
            assert status["source"]["wifi_mode"] == "listen"
            assert status["source"]["peer"].startswith("127.0.0.1:")
            assert status["is_simulated"] is True
        finally:
            stop_process(proc)
            client.post("/api/acquisition/stop")
        network = client.get("/api/hardware/network").json()
        assert network["listen_port"] == 5005 and network["esp32_port"] == 3333


def test_wifi_api_validation():
    with TestClient(create_app()) as client:
        bad = client.post("/api/acquisition/start",
                          json={"mode": "hardware", "transport": "wifi", "wifi_mode": "connect", "host": ""})
        assert bad.status_code == 400 and "ESP32 address" in bad.json()["detail"]
        assert client.post("/api/hardware/probe", json={"transport": "serial", "port": ""}).status_code == 400


def wait_streaming(client, timeout: float = 10.0) -> dict:
    status = {}
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = client.get("/api/acquisition/status").json()
        if status["link_state"] == "streaming" and status["lines_received"] > 150:
            return status
        time.sleep(0.2)
    pytest.fail(f"not streaming: {status.get('link_state')} {status.get('source')}")


def test_wifi_silent_connection_is_dropped_and_reopened():
    # ESP32 powered off: TCP does not notice, the 3 s no-data watchdog must.
    server = OneShotServer([packet(i) for i in range(5)])          # sends, then stays silent

    async def run():
        source = WifiSource("connect", "127.0.0.1", server.port)
        await source.start()
        await asyncio.sleep(5.6)            # 3 s watchdog + 2 s reconnect interval
        result = (source.disconnects, source.connects, source.last_error)
        await source.stop()
        return result

    try:
        disconnects, connects, last_error = asyncio.run(run())
    finally:
        server.close()
    assert disconnects >= 1 and connects >= 2
    assert server.accepted >= 2
