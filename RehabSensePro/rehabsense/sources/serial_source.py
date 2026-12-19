"""
SerialSource: the ESP32 over USB serial (hardware mode, Phase 11).

The ESP32 sends one JSON object per line (docs/PROTOCOL.md) at 460800 baud.
This source only turns bytes into text lines; parsing, validation and
processing are exactly the same as for the simulator and replays.

Why a thread? pyserial's read() blocks. A dedicated reader thread reads the
port and hands complete lines to the asyncio event loop through a queue
(loop.call_soon_threadsafe). The server stays responsive even if the port
hangs, and no data is lost while the event loop is busy.

Robustness:
    - unplugging the cable -> state DISCONNECTED, automatic reconnect every 2 s
    - port busy / missing at start -> keeps retrying, error shown in the dashboard
    - garbage without newline (wrong baud rate) -> cut into bounded lines,
      which the parser rejects (visible as parse errors)
    - optional EN pulse via RTS on connect (restarts the ESP32 -> hello message)

Besides COM port names (COM3) any pyserial URL works, which is used for testing
without hardware:  loop://  (loopback)  and  socket://127.0.0.1:7777
(tools/fake_esp32.py).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import time
from typing import Any, AsyncIterator, Callable

import serial
from serial.tools import list_ports

from rehabsense.config import CONFIG
from rehabsense.sources.base import RawLine, SensorSource, SourceState

logger = logging.getLogger("rehabsense.serial")

# USB-serial bridge chips used on ESP32 development boards (vendor id, product id)
KNOWN_BRIDGES: dict[tuple[int, int], str] = {
    (0x10C4, 0xEA60): "Silicon Labs CP210x",
    (0x1A86, 0x7523): "WCH CH340",
    (0x1A86, 0x55D4): "WCH CH9102",
    (0x1A86, 0x55D3): "WCH CH343",
    (0x0403, 0x6001): "FTDI FT232R",
    (0x0403, 0x6015): "FTDI FT231X",
    (0x303A, 0x1001): "Espressif USB-Serial/JTAG",
    (0x303A, 0x0002): "Espressif USB (TinyUSB)",
}
ESPRESSIF_VID = 0x303A


def list_serial_ports() -> list[dict[str, Any]]:
    """All serial ports of this PC, with a guess whether an ESP32 board is attached."""
    ports = []
    for p in sorted(list_ports.comports(), key=lambda item: item.device):
        bridge = None
        if p.vid is not None and p.pid is not None:
            bridge = KNOWN_BRIDGES.get((p.vid, p.pid))
            if bridge is None and p.vid == ESPRESSIF_VID:
                bridge = "Espressif USB"
        ports.append({
            "device": p.device,
            "description": p.description,
            "manufacturer": p.manufacturer,
            "hwid": p.hwid,
            "vid": f"{p.vid:04X}" if p.vid is not None else None,
            "pid": f"{p.pid:04X}" if p.pid is not None else None,
            "serial_number": p.serial_number,
            "usb_bridge": bridge,
            "likely_esp32": bridge is not None,
        })
    return ports


def open_port(port: str, baud_rate: int, timeout: float, reset_on_connect: bool = False) -> serial.SerialBase:
    """Open a COM port or pyserial URL without toggling the ESP32 into reset."""
    ser = serial.serial_for_url(port, do_not_open=True, baudrate=baud_rate, timeout=timeout,
                                write_timeout=1.0)
    # Development boards wire DTR/RTS to the ESP32 BOOT/EN pins. Keep both
    # released, otherwise opening the port could hold the chip in reset.
    with contextlib.suppress(Exception):
        ser.dtr = False
        ser.rts = False
    ser.open()
    if reset_on_connect:
        with contextlib.suppress(Exception):
            ser.rts = True          # EN low -> reset
            time.sleep(0.1)
            ser.rts = False         # EN high -> boot (prints boot log + hello)
    return ser


class LineSplitter:
    """Collects bytes and returns complete text lines (bounded length)."""

    def __init__(self, max_line_bytes: int) -> None:
        self.max_line_bytes = max_line_bytes
        self._buffer = bytearray()

    def feed(self, data: bytes) -> list[str]:
        self._buffer.extend(data)
        lines = []
        while True:
            index = self._buffer.find(b"\n")
            if index < 0:
                break
            raw = bytes(self._buffer[:index])
            del self._buffer[:index + 1]
            lines.append(raw.decode("utf-8", errors="replace").rstrip("\r"))
        if len(self._buffer) > 4 * self.max_line_bytes:
            # No newline for a long time: typically a wrong baud rate. Emit the
            # garbage as a line so it is counted and shown as a parse error.
            raw = bytes(self._buffer[:2 * self.max_line_bytes])
            del self._buffer[:2 * self.max_line_bytes]
            lines.append(raw.decode("utf-8", errors="replace"))
        return lines

    def clear(self) -> None:
        self._buffer.clear()


class SerialSource(SensorSource):
    name = "hardware"
    is_simulated = False

    def __init__(self, port: str, baud_rate: int | None = None, reset_on_connect: bool | None = None,
                 opener: Callable[..., serial.SerialBase] = open_port) -> None:
        super().__init__()
        if not port or not port.strip():
            raise ValueError("a serial port is required (e.g. COM3)")
        cfg = CONFIG.serial
        self.port = port.strip()
        self.baud_rate = int(baud_rate or cfg.baud_rate)
        self.reset_on_connect = cfg.reset_on_connect if reset_on_connect is None else bool(reset_on_connect)
        self._opener = opener
        self.serial: serial.SerialBase | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queue: asyncio.Queue[RawLine] | None = None
        self.connected = False
        self.connects = 0
        self.disconnects = 0
        self.bytes_received = 0
        self.lines_received = 0
        self.dropped_lines = 0
        self.last_error: str | None = None
        self.connected_since: float | None = None

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._loop = asyncio.get_running_loop()
        self._queue = asyncio.Queue(maxsize=CONFIG.serial.queue_size)
        self._stop.clear()
        self.state = SourceState.DISCONNECTED
        self._thread = threading.Thread(target=self._reader, name=f"serial-{self.port}", daemon=True)
        self._thread.start()

    async def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None:
            await asyncio.to_thread(thread.join, 2.0)
        self._thread = None
        self._close_port()
        self.connected = False
        self.state = SourceState.STOPPED

    async def lines(self) -> AsyncIterator[RawLine]:
        if self._queue is None:
            await self.start()
        assert self._queue is not None
        while not self._stop.is_set():
            try:
                raw = await asyncio.wait_for(self._queue.get(), timeout=0.25)
            except asyncio.TimeoutError:
                continue
            yield raw

    # ------------------------------------------------------------ reader thread
    def _reader(self) -> None:
        cfg = CONFIG.serial
        splitter = LineSplitter(CONFIG.protocol.max_line_bytes)
        while not self._stop.is_set():
            try:
                self.serial = self._opener(self.port, self.baud_rate, cfg.read_timeout_s,
                                           self.reset_on_connect)
            except (serial.SerialException, OSError, ValueError) as exc:
                self._set_error(f"cannot open {self.port}: {exc}")
                self._stop.wait(cfg.reconnect_interval_s)
                continue

            self.connected = True
            self.connects += 1
            self.connected_since = time.time()
            self.state = SourceState.RUNNING
            self.last_error = None
            splitter.clear()
            logger.info("%s", self._connected_message()[7:])
            self._emit_marker(self._connected_message())
            try:
                while not self._stop.is_set():
                    waiting = self.serial.in_waiting
                    data = self.serial.read(waiting if waiting else 1)
                    if not data:
                        continue
                    self.bytes_received += len(data)
                    now = time.perf_counter()
                    for text in splitter.feed(data):
                        self._emit(RawLine(text, now))
            except (serial.SerialException, OSError, TypeError, AttributeError) as exc:
                # TypeError/AttributeError: pyserial on Windows when the device vanishes mid-read
                self._set_error(f"connection to {self.port} lost: {exc}")
                self.disconnects += 1
            finally:
                self._close_port()
                self.connected = False
                self.connected_since = None
            if not self._stop.is_set():
                self.state = SourceState.DISCONNECTED
                self._stop.wait(cfg.reconnect_interval_s)

    def _connected_message(self) -> str:
        return f"[host] connected to {self.port} at {self.baud_rate} baud"

    def _emit(self, raw: RawLine) -> None:
        self.lines_received += 1
        loop, queue = self._loop, self._queue
        if loop is None or queue is None or loop.is_closed():
            return

        def put() -> None:
            try:
                queue.put_nowait(raw)
            except asyncio.QueueFull:
                self.dropped_lines += 1

        with contextlib.suppress(RuntimeError):     # loop already closed during shutdown
            loop.call_soon_threadsafe(put)

    def _emit_marker(self, text: str) -> None:
        """Host-side text line; the parser treats it as a log line."""
        self._emit(RawLine(text, time.perf_counter()))
        self.lines_received -= 1

    def _set_error(self, message: str) -> None:
        if message != self.last_error:
            logger.warning(message)
        self.last_error = message
        self.state = SourceState.DISCONNECTED

    def _close_port(self) -> None:
        ser, self.serial = self.serial, None
        if ser is not None:
            with contextlib.suppress(Exception):
                ser.close()

    # ------------------------------------------------------------ device commands
    def write_line(self, text: str) -> None:
        """Send one text line to the device (reserved for protocol v2 commands)."""
        ser = self.serial
        if ser is None or not self.connected:
            raise RuntimeError("serial port is not connected")
        ser.write(text.encode("utf-8") + b"\n")

    # ------------------------------------------------------------ status
    def describe(self) -> dict:
        info = super().describe()
        info.update({
            "port": self.port,
            "baud_rate": self.baud_rate,
            "connected": self.connected,
            "connects": self.connects,
            "disconnects": self.disconnects,
            "bytes_received": self.bytes_received,
            "lines_received": self.lines_received,
            "dropped_lines": self.dropped_lines,
            "last_error": self.last_error,
            "connected_since": self.connected_since,
            "reset_on_connect": self.reset_on_connect,
        })
        return info


def probe_port(port: str, baud_rate: int | None = None, seconds: float | None = None,
               reset_on_connect: bool = False,
               opener: Callable[..., serial.SerialBase] = open_port) -> dict[str, Any]:
    """Open a port for a few seconds and report what arrives (blocking; run in a thread).

    Used by the dashboard's "Test connection" button to diagnose cabling,
    baud rate and firmware problems before starting a measurement.
    """
    from rehabsense.models import DeviceInfo, LogLine, SensorPacket
    from rehabsense.protocol.parser import PacketParser, ParseError

    cfg = CONFIG.serial
    baud_rate = int(baud_rate or cfg.baud_rate)
    seconds = float(seconds or cfg.probe_seconds)
    parser = PacketParser()
    splitter = LineSplitter(CONFIG.protocol.max_line_bytes)
    report: dict[str, Any] = {"port": port, "baud_rate": baud_rate, "seconds": seconds,
                              "opened": False, "bytes": 0, "lines": 0, "valid_packets": 0,
                              "parse_errors": {}, "log_lines": [], "device": None,
                              "sample_rate_hz": None, "first_error": None, "verdict": "", "hints": []}
    try:
        ser = opener(port, baud_rate, 0.1, reset_on_connect)
    except (serial.SerialException, OSError, ValueError) as exc:
        report["first_error"] = str(exc)
        report["verdict"] = "cannot_open"
        report["hints"] = ["Check that the port name is correct and the board is plugged in.",
                           "Close other programs that use the port (Arduino Serial Monitor, PuTTY).",
                           "Stop hardware mode in the dashboard before testing the same port."]
        return report

    report["opened"] = True
    timestamps: list[int] = []
    deadline = time.perf_counter() + seconds
    try:
        while time.perf_counter() < deadline:
            data = ser.read(ser.in_waiting or 1)
            if not data:
                continue
            report["bytes"] += len(data)
            for text in splitter.feed(data):
                report["lines"] += 1
                result = parser.parse(text)
                if isinstance(result, SensorPacket):
                    report["valid_packets"] += 1
                    timestamps.append(result.timestamp_ms)
                elif isinstance(result, ParseError):
                    code = result.code.value
                    report["parse_errors"][code] = report["parse_errors"].get(code, 0) + 1
                    if report["first_error"] is None:
                        report["first_error"] = f"{code}: {result.line[:80]}"
                elif isinstance(result, DeviceInfo):
                    report["device"] = {"device": result.device, "firmware": result.firmware,
                                        "sample_rate_hz": result.sample_rate_hz,
                                        "accel_range_g": result.accel_range_g,
                                        "gyro_range_dps": result.gyro_range_dps}
                elif isinstance(result, LogLine) and result.text and len(report["log_lines"]) < 10:
                    report["log_lines"].append(result.text[:120])
    except (serial.SerialException, OSError) as exc:
        report["first_error"] = f"read failed: {exc}"
    finally:
        with contextlib.suppress(Exception):
            ser.close()

    if len(timestamps) > 10:
        span_ms = timestamps[-1] - timestamps[0]
        if span_ms > 0:
            report["sample_rate_hz"] = round((len(timestamps) - 1) * 1000.0 / span_ms, 1)

    errors = sum(report["parse_errors"].values())
    if report["bytes"] == 0:
        report["verdict"] = "no_data"
        report["hints"] = ["The port opened but nothing was received.",
                           "Is the firmware flashed and running? Press the EN/RST button on the board.",
                           "Use a data USB cable (some cables only charge)."]
    elif report["valid_packets"] == 0 and errors > 0:
        report["verdict"] = "invalid_data"
        report["hints"] = ["Data arrives but no valid packet was found.",
                           f"Check that the firmware uses {baud_rate} baud (garbage characters = wrong baud rate).",
                           "Check the JSON format against docs/PROTOCOL.md (first error shown above)."]
    elif report["valid_packets"] == 0:
        report["verdict"] = "text_only"
        report["hints"] = ["Only text lines were received (boot log?). Wait for the firmware to start "
                           "streaming or check that it prints JSON packets."]
    else:
        ratio = report["valid_packets"] / max(report["lines"], 1)
        report["verdict"] = "ok" if ratio > 0.95 else "ok_with_errors"
        rate = report["sample_rate_hz"]
        if rate is not None and abs(rate - CONFIG.sampling.sample_rate_hz) > 5:
            report["hints"].append(f"Device sample rate is {rate} Hz, expected "
                                   f"{CONFIG.sampling.sample_rate_hz:.0f} Hz (check the firmware timer).")
    return report
