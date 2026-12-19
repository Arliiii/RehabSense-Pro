"""
Hardware routes (Phase 11): serial port discovery and connection test.

GET  /api/hardware/ports    serial ports of this PC (likely ESP32 boards marked)
POST /api/hardware/probe    open a port for a few seconds and report what arrives
GET  /api/hardware/info     expected link settings and firmware location
GET  /api/hardware/network  this PC's IP addresses and the WiFi ports (WiFi mode)

Hardware mode itself is started with POST /api/acquisition/start {"mode":"hardware","port":"COM3"}.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request

from rehabsense.api.schemas import ProbeRequest
from rehabsense.config import CONFIG, FIRMWARE_DIR
from rehabsense.protocol.schema import PROTOCOL_VERSION
from rehabsense.sources.serial_source import KNOWN_BRIDGES, SerialSource, list_serial_ports, probe_port
from rehabsense.sources.wifi_source import WifiSource, local_ipv4_addresses, probe_wifi

router = APIRouter(tags=["hardware"])


@router.get("/hardware/ports")
async def ports() -> dict:
    found = await asyncio.to_thread(list_serial_ports)
    return {"ports": found, "count": len(found)}


@router.post("/hardware/probe")
async def probe(body: ProbeRequest, request: Request) -> dict:
    manager = request.app.state.acquisition
    source = manager.source
    if body.transport == "wifi":
        if manager.running and isinstance(source, WifiSource):
            raise HTTPException(status_code=409,
                                detail="WiFi hardware mode is active - disconnect before testing")
        try:
            return await asyncio.to_thread(probe_wifi, body.wifi_mode, body.host, body.tcp_port, body.seconds)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    port = body.port.strip()
    if not port:
        raise HTTPException(status_code=400, detail="select a serial port (e.g. COM3)")
    if manager.running and isinstance(source, SerialSource) and not isinstance(source, WifiSource) \
            and source.port == port:
        raise HTTPException(status_code=409,
                            detail=f"{port} is in use by hardware mode - stop acquisition first")
    return await asyncio.to_thread(probe_port, port, body.baud_rate, body.seconds,
                                   body.reset_on_connect)


@router.get("/hardware/network")
async def network() -> dict:
    cfg = CONFIG.wifi
    return {
        "pc_addresses": await asyncio.to_thread(local_ipv4_addresses),
        "listen_port": cfg.listen_port,
        "esp32_port": cfg.esp32_port,
        "esp32_hostname": cfg.esp32_hostname,
        "recommended_mode": "connect",
        "firewall_rule_needed": "listen mode only (run wifi_firewall.bat as administrator)",
    }


@router.get("/hardware/info")
def hardware_info() -> dict:
    sketch = FIRMWARE_DIR / "RehabSense_ESP32" / "RehabSense_ESP32.ino"
    return {
        "baud_rate": CONFIG.serial.baud_rate,
        "protocol_version": PROTOCOL_VERSION,
        "sample_rate_hz": CONFIG.sampling.sample_rate_hz,
        "reconnect_interval_s": CONFIG.serial.reconnect_interval_s,
        "stall_timeout_s": CONFIG.serial.stall_timeout_s,
        "firmware_sketch": str(sketch),
        "firmware_present": sketch.is_file(),
        "mounting": {"flexion_gyro_axis": CONFIG.mounting.flexion_gyro_axis,
                     "flexion_sign": CONFIG.mounting.flexion_sign},
        "known_usb_bridges": sorted(set(KNOWN_BRIDGES.values())),
        "test_without_hardware": "python tools\\fake_esp32.py  then use port socket://127.0.0.1:7777",
        "wifi": {"esp32_port": CONFIG.wifi.esp32_port, "listen_port": CONFIG.wifi.listen_port,
                 "esp32_hostname": CONFIG.wifi.esp32_hostname,
                 "test_without_hardware": "python tools\\fake_esp32.py  then WiFi: connect to 127.0.0.1 port 7777; "
                                          "or python tools\\fake_esp32.py --connect 127.0.0.1:5005 for listen mode"},
    }
