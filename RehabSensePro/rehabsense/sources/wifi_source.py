"""
WifiSource: the ESP32 over WiFi (TCP), hardware mode.

The ESP32 sends exactly the same NDJSON lines as over USB (docs/PROTOCOL.md);
only the transport changes. Parsing, validation, processing and analysis are
identical. The device timestamp stays the time base, so WiFi latency jitter
does not change the measured angles, frequencies or lags.

Two connection directions are supported:

    connect (recommended)  The ESP32 runs a TCP server (port 3333) and the PC
                           connects to it (host = ESP32 IP or rehabsense.local).
                           Outgoing connection: no Windows Firewall rule needed,
                           and the PC's own IP address may change freely.

    listen                 The PC listens (port 5005) and the ESP32 connects to
                           the PC's IP address. Needs an inbound Windows Firewall
                           rule (wifi_firewall.bat) and the PC IP in the firmware.

Why TCP and not UDP? 100 Hz x ~140 bytes = 14 KB/s, far below WiFi capacity.
TCP delivers every line in order; UDP would silently lose or reorder packets on
a busy network. Lost packets are still detected through the sequence numbers.

Robustness:
    - no data for 3 s (ESP32 switched off, out of range) -> connection closed
      and re-opened; TCP alone would not notice a vanished peer for minutes
    - TCP keep-alive enabled as a second safety net
    - in listen mode a new connection from the ESP32 (e.g. after a reboot)
      replaces the old one
    - the firmware re-sends its hello message on every new TCP connection

Implementation: a socket adapter with the small part of the pyserial API that
SerialSource uses (read, in_waiting, close), so the reader thread, reconnect
logic, queueing and the connection test are shared with the USB source.
"""

from __future__ import annotations

import contextlib
import ipaddress
import logging
import socket
import threading
import time
from typing import Any, Literal

from rehabsense.config import CONFIG
from rehabsense.sources.serial_source import SerialSource, probe_port

logger = logging.getLogger("rehabsense.wifi")

WifiMode = Literal["connect", "listen"]
WIFI_MODES: tuple[str, ...] = ("connect", "listen")
RECV_BYTES = 65536


class SocketPort:
    """Minimal pyserial-like wrapper around a connected TCP socket."""

    in_waiting = 0       # unknown for sockets; read() returns whatever has arrived

    def __init__(self, sock: socket.socket, label: str, stall_timeout_s: float, read_timeout_s: float) -> None:
        self.sock = sock
        self.label = label
        self.stall_timeout_s = stall_timeout_s
        self.sock.settimeout(read_timeout_s)
        self.last_data = time.monotonic()
        self.is_open = True

    def read(self, size: int = 1) -> bytes:       # noqa: ARG002 - pyserial signature
        try:
            data = self.sock.recv(RECV_BYTES)
        except socket.timeout:
            if time.monotonic() - self.last_data > self.stall_timeout_s:
                raise OSError(f"no data from {self.label} for {self.stall_timeout_s:.0f} s "
                              "(ESP32 off, out of WiFi range or WiFi lost)") from None
            return b""
        if not data:
            raise OSError(f"{self.label} closed the connection")
        self.last_data = time.monotonic()
        return data

    def write(self, data: bytes) -> int:
        self.sock.sendall(data)
        return len(data)

    def close(self) -> None:
        self.is_open = False
        with contextlib.suppress(OSError):
            self.sock.shutdown(socket.SHUT_RDWR)
        with contextlib.suppress(OSError):
            self.sock.close()


def _tune(sock: socket.socket) -> None:
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    # Windows: keep-alive after 5 s idle, probes every 1 s (ignored where unsupported)
    if hasattr(socket, "SIO_KEEPALIVE_VALS"):
        with contextlib.suppress(OSError, ValueError):
            sock.ioctl(socket.SIO_KEEPALIVE_VALS, (1, 5000, 1000))  # type: ignore[attr-defined]
    elif hasattr(socket, "TCP_KEEPIDLE"):
        with contextlib.suppress(OSError):
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 5)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 1)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)


def validate_wifi(mode: str, host: str | None, port: int | None) -> tuple[WifiMode, str, int]:
    cfg = CONFIG.wifi
    if mode not in WIFI_MODES:
        raise ValueError(f"WiFi mode must be one of {', '.join(WIFI_MODES)}")
    if mode == "connect":
        host = (host or "").strip()
        if not host:
            raise ValueError("enter the ESP32 address (e.g. 192.168.1.50 or rehabsense.local)")
        if len(host) > 253 or any(c in host for c in " /\\:@"):
            raise ValueError(f"invalid ESP32 address: {host!r}")
        port = int(port or cfg.esp32_port)
    else:
        host = (host or cfg.listen_host).strip() or cfg.listen_host
        port = int(port or cfg.listen_port)
    if not 1 <= port <= 65535:
        raise ValueError("TCP port must be between 1 and 65535")
    return mode, host, port  # type: ignore[return-value]


class WifiSource(SerialSource):
    """ESP32 over WiFi/TCP. Shares the reader thread with SerialSource."""

    name = "hardware"
    is_simulated = False
    transport = "wifi"

    def __init__(self, mode: str = "connect", host: str | None = None, port: int | None = None) -> None:
        mode, host, port = validate_wifi(mode, host, port)
        self.wifi_mode: WifiMode = mode
        self.host = host
        self.tcp_port = port
        self._listener: socket.socket | None = None
        self._listener_lock = threading.Lock()
        self.peer: str | None = None
        label = f"tcp://{host}:{port}" if mode == "connect" else f"listen://{host}:{port}"
        super().__init__(label, baud_rate=CONFIG.serial.baud_rate, reset_on_connect=False,
                         opener=self._open)

    # ------------------------------------------------------------ connections
    def _open(self, *_args: Any) -> SocketPort:
        cfg = CONFIG.wifi
        if self.wifi_mode == "connect":
            try:
                sock = socket.create_connection((self.host, self.tcp_port), timeout=cfg.connect_timeout_s)
            except socket.gaierror as exc:
                raise OSError(f"cannot resolve {self.host} - use the IP address shown by the ESP32 "
                              f"on the Serial Monitor ({exc})") from exc
            self.peer = f"{self.host}:{self.tcp_port}"
        else:
            listener = self._ensure_listener()
            try:
                sock, addr = listener.accept()
            except socket.timeout:
                raise OSError(f"waiting for the ESP32 to connect to port {self.tcp_port} "
                              f"(PC address: {', '.join(local_ipv4_addresses()) or 'unknown'})") from None
            self.peer = f"{addr[0]}:{addr[1]}"
        _tune(sock)
        return SocketPort(sock, self.peer, cfg.stall_reconnect_s, CONFIG.serial.read_timeout_s)

    def _ensure_listener(self) -> socket.socket:
        with self._listener_lock:
            if self._listener is None:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):       # Windows: no port sharing
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)  # type: ignore[attr-defined]
                else:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    sock.bind((self.host, self.tcp_port))
                except OSError as exc:
                    sock.close()
                    raise OSError(f"cannot listen on port {self.tcp_port}: {exc} "
                                  "(is another program using it?)") from exc
                sock.listen(2)
                sock.settimeout(CONFIG.wifi.accept_timeout_s)
                self._listener = sock
                logger.info("Listening for the ESP32 on %s:%d", self.host, self.tcp_port)
            return self._listener

    def _connected_message(self) -> str:
        if self.wifi_mode == "connect":
            return f"[host] connected to ESP32 at {self.peer} over WiFi (TCP)"
        return f"[host] ESP32 connected from {self.peer} over WiFi (TCP port {self.tcp_port})"

    async def stop(self) -> None:
        await super().stop()
        with self._listener_lock:
            if self._listener is not None:
                with contextlib.suppress(OSError):
                    self._listener.close()
                self._listener = None

    def write_line(self, text: str) -> None:
        ser = self.serial
        if ser is None or not self.connected:
            raise RuntimeError("the ESP32 is not connected")
        ser.write(text.encode("utf-8") + b"\n")

    def describe(self) -> dict:
        info = super().describe()
        info.pop("baud_rate", None)
        info.pop("reset_on_connect", None)
        info.update({"transport": "wifi", "wifi_mode": self.wifi_mode, "host": self.host,
                     "tcp_port": self.tcp_port, "peer": self.peer if self.connected else None})
        if self.wifi_mode == "listen":
            info["pc_addresses"] = local_ipv4_addresses()
        return info


# ------------------------------------------------------------ helpers
def local_ipv4_addresses() -> list[str]:
    """IPv4 addresses of this PC that an ESP32 on the same network could reach."""
    found: list[str] = []

    def add(ip: str) -> None:
        with contextlib.suppress(ValueError):
            addr = ipaddress.IPv4Address(ip)
            if not (addr.is_loopback or addr.is_link_local or addr.is_unspecified) and ip not in found:
                found.append(ip)

    # The interface used for the default route (no packet is sent by a UDP connect).
    for target in ("192.168.0.1", "10.255.255.255", "8.8.8.8"):
        with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((target, 9))
            add(s.getsockname()[0])
    with contextlib.suppress(OSError):
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            add(str(info[4][0]))
    # Private (LAN) addresses first
    return sorted(found, key=lambda ip: (not ipaddress.IPv4Address(ip).is_private, ip))


def probe_wifi(mode: str, host: str | None, port: int | None, seconds: float | None = None) -> dict[str, Any]:
    """Connection test for the dashboard (blocking; run in a thread)."""
    mode, host, port = validate_wifi(mode, host, port)
    seconds = float(seconds or CONFIG.serial.probe_seconds)
    cfg = CONFIG.wifi
    holder: dict[str, Any] = {}

    def opener(*_args: Any) -> SocketPort:
        if mode == "connect":
            try:
                sock = socket.create_connection((host, port), timeout=cfg.connect_timeout_s)
            except socket.gaierror as exc:
                raise OSError(f"cannot resolve {host}: {exc}") from exc
            peer = f"{host}:{port}"
        else:
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            holder["listener"] = listener
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)  # type: ignore[attr-defined]
            else:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((host, port))
            listener.listen(1)
            listener.settimeout(max(seconds, cfg.probe_wait_s))
            try:
                sock, addr = listener.accept()
            except socket.timeout:
                raise OSError(f"the ESP32 did not connect to port {port} within "
                              f"{max(seconds, cfg.probe_wait_s):.0f} s") from None
            peer = f"{addr[0]}:{addr[1]}"
        holder["peer"] = peer
        _tune(sock)
        return SocketPort(sock, peer, cfg.stall_reconnect_s, 0.1)

    label = f"tcp://{host}:{port}" if mode == "connect" else f"listen://{host}:{port}"
    try:
        report = probe_port(label, seconds=seconds, opener=opener)
    finally:
        listener = holder.get("listener")
        if listener is not None:
            listener.close()
    report.pop("baud_rate", None)
    report.update({"transport": "wifi", "wifi_mode": mode, "peer": holder.get("peer"),
                   "pc_addresses": local_ipv4_addresses()})
    verdict = report["verdict"]
    if verdict == "cannot_open":
        if mode == "connect":
            report["hints"] = [
                "Check the ESP32 address: it is printed on the Arduino Serial Monitor after WiFi connects.",
                "PC and ESP32 must be on the same WiFi network (campus WiFi often blocks devices "
                "from seeing each other - use a phone hotspot or a home router).",
                "The ESP32 only supports 2.4 GHz WiFi.",
                "If rehabsense.local does not work, use the IP address instead.",
            ]
        else:
            report["hints"] = [
                "Check PC_IP in the firmware: it must be one of the PC addresses listed here.",
                "Allow the port in Windows Firewall: run wifi_firewall.bat as administrator.",
                "PC and ESP32 must be on the same WiFi network; the ESP32 only supports 2.4 GHz.",
                "Stop hardware mode before testing the same port.",
            ]
    elif verdict == "no_data":
        report["hints"] = ["The TCP connection opened but no data arrived.",
                           "Is the WiFi firmware running? Check the Serial Monitor of the ESP32."]
    elif verdict == "invalid_data":
        report["hints"] = ["Data arrives but no valid packet was found - check the firmware "
                           "against docs/PROTOCOL.md (first error shown above)."]
    elif verdict in ("ok", "ok_with_errors"):
        rate = report.get("sample_rate_hz")
        if rate is not None and abs(rate - CONFIG.sampling.sample_rate_hz) > 5:
            report["hints"] = [f"Device sample rate is {rate} Hz, expected "
                               f"{CONFIG.sampling.sample_rate_hz:.0f} Hz."]
    return report
