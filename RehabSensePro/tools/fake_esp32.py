"""
Fake ESP32: tests HARDWARE MODE without the real device.

It produces exactly the byte stream the ESP32 firmware sends (boot text,
hello message, 100 Hz JSON packets at "460800 baud") and serves it over
    - TCP (default):  connect the dashboard to port  socket://127.0.0.1:7777
    - a real/virtual COM port (--serial COM10), e.g. one side of a com0com pair
    - WiFi "listen" mode test (--connect 127.0.0.1:5005): the fake device
      connects to the PC like the WiFi firmware with LINK_MODE = LINK_WIFI_CLIENT

TCP server mode is also the test for WiFi "connect" mode: in the dashboard
choose WiFi, address 127.0.0.1, port 7777 (the real ESP32 uses port 3333).

The data comes from the simulator, so the hello message contains
"simulated": true and the dashboard still labels the data as SIMULATED,
even though it arrives through the hardware (serial) path.

Usage (project root, .venv active):
    python tools\\fake_esp32.py
    python tools\\fake_esp32.py --scenario tremor_like_oscillation
    python tools\\fake_esp32.py --scenario faulty_link --port 7777
    python tools\\fake_esp32.py --serial COM10        (needs a virtual COM pair, e.g. com0com)
    python tools\\fake_esp32.py --connect 127.0.0.1:5005   (WiFi listen mode)
Stop with Ctrl+C.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import threading
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rehabsense.config import CONFIG  # noqa: E402
from rehabsense.sources.generator import SensorDataGenerator  # noqa: E402
from rehabsense.sources.scenarios import SCENARIOS, get_scenario  # noqa: E402

FAKE_DEVICE = "rehabsense-fake-esp32"


def boot_lines(generator: SensorDataGenerator) -> list[str]:
    hello = {"v": 1, "type": "hello", "device": FAKE_DEVICE, "firmware": "fake-1.0",
             "sample_rate_hz": generator.sample_rate_hz, "accel_range_g": 4, "gyro_range_dps": 500,
             "simulated": True, "scenario": generator.scenario.key}
    return ["ets Jul 29 2019 12:21:46", "rst:0x1 (POWERON_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)",
            "RehabSense fake ESP32 booting", json.dumps(hello, separators=(",", ":"))]


def stream(write, scenario_key: str, seed: int, stop: threading.Event, stats: dict) -> None:
    """Write lines at 100 Hz until write() fails or stop is set (catch-up scheduling)."""
    generator = SensorDataGenerator(get_scenario(scenario_key), seed=seed)
    for line in boot_lines(generator):
        write((line + "\n").encode("utf-8"))
    rate = generator.sample_rate_hz
    start = time.perf_counter()
    sent = 0
    while not stop.is_set():
        due = int((time.perf_counter() - start) * rate) - sent
        if due > 200:              # we were paused: skip ahead instead of bursting
            sent += due - 200
            due = 200
        chunk = bytearray()
        for _ in range(due):
            for text, _truth in generator.next_raw():
                chunk += (text + "\n").encode("utf-8")
            sent += 1
        if chunk:
            write(bytes(chunk))
            stats["lines"] += due
            stats["bytes"] += len(chunk)
        time.sleep(0.005)


def serve_tcp(host: str, port: int, scenario: str, seed: int) -> None:
    stop = threading.Event()
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((host, port))
    server.listen(1)
    server.settimeout(0.5)
    print(f"Fake ESP32 listening on {host}:{port} (scenario {scenario}, seed {seed})")
    print(f"In the dashboard: Hardware -> port  socket://{host}:{port}  -> Connect")
    print("Press Ctrl+C to stop.")
    try:
        while True:
            try:
                conn, addr = server.accept()
            except socket.timeout:
                continue
            print(f"Client connected from {addr[0]}:{addr[1]}")
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            stats = {"lines": 0, "bytes": 0}
            # pyserial's socket:// clears its input buffer right after connecting,
            # so wait a moment (like a real board booting) before sending the hello.
            time.sleep(0.5)
            started = time.perf_counter()
            try:
                stream(conn.sendall, scenario, seed, stop, stats)
            except OSError:
                pass
            finally:
                conn.close()
            elapsed = max(time.perf_counter() - started, 1e-6)
            print(f"Client disconnected after {elapsed:.1f} s ({stats['lines']} samples, "
                  f"{stats['bytes'] / elapsed / 1024:.1f} KB/s)")
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        stop.set()
        server.close()


def serve_serial(port: str, baud: int, scenario: str, seed: int) -> None:
    import serial
    stop = threading.Event()
    stats = {"lines": 0, "bytes": 0}
    with serial.Serial(port, baud, write_timeout=2) as ser:
        print(f"Fake ESP32 writing to {port} at {baud} baud (scenario {scenario}). Ctrl+C to stop.")
        try:
            stream(ser.write, scenario, seed, stop, stats)
        except KeyboardInterrupt:
            print(f"Stopped after {stats['lines']} samples.")


def connect_tcp(target: str, scenario: str, seed: int) -> None:
    """Behave like the WiFi firmware in client mode: connect to the PC, retry every 2 s."""
    host, _, port_text = target.rpartition(":")
    if not host or not port_text.isdigit():
        print("--connect needs HOST:PORT, e.g. 127.0.0.1:5005")
        return
    stop = threading.Event()
    print(f"Fake ESP32 (WiFi client) connecting to {host}:{port_text} (scenario {scenario}). Ctrl+C to stop.")
    try:
        while True:
            try:
                conn = socket.create_connection((host, int(port_text)), timeout=3)
            except OSError as exc:
                print(f"Cannot connect ({exc}); retrying in 2 s")
                time.sleep(2)
                continue
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            print(f"Connected to {host}:{port_text}")
            stats = {"lines": 0, "bytes": 0}
            try:
                stream(conn.sendall, scenario, seed, stop, stats)
            except OSError:
                pass
            finally:
                conn.close()
            print(f"Connection closed after {stats['lines']} samples; retrying in 2 s")
            time.sleep(2)
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        stop.set()


def main() -> int:
    parser = argparse.ArgumentParser(description="Simulated ESP32 for testing hardware mode.")
    parser.add_argument("--scenario", default="combined_exercise", choices=sorted(SCENARIOS))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7777, help="TCP port (default 7777)")
    parser.add_argument("--serial", help="write to this COM port instead of TCP (e.g. COM10)")
    parser.add_argument("--baud", type=int, default=CONFIG.serial.baud_rate)
    parser.add_argument("--connect", metavar="HOST:PORT",
                        help="act as WiFi client and connect to the PC (WiFi listen mode test)")
    args = parser.parse_args()
    if args.connect:
        connect_tcp(args.connect, args.scenario, args.seed)
    elif args.serial:
        serve_serial(args.serial, args.baud, args.scenario, args.seed)
    else:
        serve_tcp(args.host, args.port, args.scenario, args.seed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
