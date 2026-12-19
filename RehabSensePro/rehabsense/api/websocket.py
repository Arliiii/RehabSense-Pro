"""
WebSocket endpoint /ws/live (protocol "rehabsense-ws" v1, see docs/WEBSOCKET_API.md).

Server -> client (JSON, every message has "type", "seq" and "server_time"):
    hello       once, right after connecting (client id, channels, rates)
    status      every 1 s while streaming, and on start/stop
    samples     batches of processed samples (~every 40 ms), decimated per client
    events      log lines, device info, gaps, resets, recording events
    heartbeat   every 5 s, also when nothing is streaming
    pong / ack / error   answers to client commands

Client -> server (JSON text):
    {"cmd": "ping", "id": 7, "client_time": 1712345678901.2}
    {"cmd": "set_rate", "hz": 50}
    {"cmd": "subscribe", "channels": ["samples", "status"]}
    {"cmd": "get_status"}
The plain text "ping" (Phase 1 clients) is still answered with a pong.
Commands that change acquisition (start/stop/record) stay on the REST API.
"""

from __future__ import annotations

import json
import time
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from rehabsense.config import CONFIG
from rehabsense.core.broadcaster import CHANNELS, Broadcaster, ClientConnection

router = APIRouter()

MAX_COMMAND_BYTES = 2048


def handle_command(broadcaster: Broadcaster, client: ClientConnection, manager,
                   raw: str) -> None:
    """Parse and execute one client command. Answers are queued to the client."""
    if raw.strip() == "ping":
        broadcaster.send(client, {"type": "pong"})
        return
    if len(raw) > MAX_COMMAND_BYTES:
        broadcaster.send(client, {"type": "error", "message": "command too long"})
        return
    try:
        command: dict[str, Any] = json.loads(raw)
        if not isinstance(command, dict):
            raise ValueError
    except ValueError:
        broadcaster.send(client, {"type": "error", "message": "commands must be JSON objects"})
        return

    name = command.get("cmd")
    if name == "ping":
        reply = {"type": "pong", "id": command.get("id"), "client_time": command.get("client_time")}
        rtt = command.get("last_rtt_ms")
        if isinstance(rtt, (int, float)) and not isinstance(rtt, bool) and 0 <= rtt < 60_000:
            client.last_rtt_ms = round(float(rtt), 1)
        broadcaster.send(client, reply)

    elif name == "set_rate":
        hz = command.get("hz")
        if hz not in CONFIG.broadcast.allowed_rates_hz:
            broadcaster.send(client, {"type": "error", "cmd": "set_rate",
                                      "message": f"hz must be one of {list(CONFIG.broadcast.allowed_rates_hz)}"})
            return
        client.rate_hz = float(hz)
        broadcaster.send(client, {"type": "ack", "cmd": "set_rate", "rate_hz": client.rate_hz})

    elif name == "subscribe":
        channels = command.get("channels")
        if not isinstance(channels, list) or not all(c in CHANNELS for c in channels):
            broadcaster.send(client, {"type": "error", "cmd": "subscribe",
                                      "message": f"channels must be a list from {list(CHANNELS)}"})
            return
        client.channels = set(channels)
        broadcaster.send(client, {"type": "ack", "cmd": "subscribe", "channels": sorted(client.channels)})

    elif name == "get_status":
        broadcaster.send(client, {"type": "status", **manager.status()})

    else:
        broadcaster.send(client, {"type": "error", "message": f"unknown command {name!r}"})


@router.websocket("/ws/live")
async def live(websocket: WebSocket) -> None:
    manager = websocket.app.state.acquisition
    broadcaster: Broadcaster = websocket.app.state.broadcaster
    client = await broadcaster.connect(websocket)
    try:
        broadcaster.send(client, {"type": "status", **manager.status()})
        while True:
            raw = await websocket.receive_text()
            handle_command(broadcaster, client, manager, raw)
    except WebSocketDisconnect:
        pass
    finally:
        broadcaster.disconnect(client)


def connection_summary(broadcaster: Broadcaster) -> dict[str, Any]:
    clients = broadcaster.stats()
    return {
        "clients": len(clients),
        "connections": clients,
        "time": time.time(),
    }
