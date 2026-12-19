"""
Broadcaster: delivers live messages to every connected dashboard (WebSocket).

Phase 3 design - one queue and one sender task per client:

    AcquisitionManager --broadcast(msg)--> Broadcaster
                                             |-- ClientConnection A: queue -> sender task -> WebSocket A
                                             |-- ClientConnection B: queue -> sender task -> WebSocket B
                                             '-- ...

    * broadcast() never waits for the network. It only puts messages into the
      per-client queues, so a slow or frozen browser tab can never delay the
      acquisition loop or the other clients.
    * Backpressure: each queue is bounded. When it is full, the OLDEST message
      is dropped (live data: the newest values matter most) and counted.
    * Every message gets a per-client sequence number "seq". The client can
      detect dropped messages from gaps in "seq".
    * Each client chooses its channels (samples, status, events) and its
      display rate (100/50/25/10 Hz). Rate reduction = keeping every N-th
      sample (decimation). Samples are already low-pass filtered at 15 Hz,
      so 50 Hz (Nyquist 25 Hz) shows the signal without aliasing;
      25 and 10 Hz are lighter but may hide fast oscillations.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import logging
import time
from typing import Any

from starlette.websockets import WebSocket

from rehabsense.config import APP_VERSION, CONFIG

logger = logging.getLogger("rehabsense.broadcaster")

WS_PROTOCOL = "rehabsense-ws"
WS_PROTOCOL_VERSION = 1
CHANNELS = ("samples", "status", "events", "analysis")
ALWAYS_DELIVERED = ("hello", "pong", "ack", "error", "heartbeat")
SEND_TIMEOUT_S = 5.0

_client_ids = itertools.count(1)


def _dumps(message: dict[str, Any]) -> str:
    return json.dumps(message, separators=(",", ":"))


class ClientConnection:
    """State of one connected WebSocket client."""

    def __init__(self, websocket: WebSocket, queue_size: int) -> None:
        self.id = next(_client_ids)
        self.websocket = websocket
        self.queue: asyncio.Queue[str] = asyncio.Queue(maxsize=queue_size)
        self.channels: set[str] = set(CHANNELS)
        self.rate_hz: float = CONFIG.sampling.sample_rate_hz
        self.connected_at = time.time()
        self.seq = 0
        self.messages_sent = 0
        self.bytes_sent = 0
        self.messages_dropped = 0
        self.samples_sent = 0
        self.last_rtt_ms: float | None = None
        self.user_agent = websocket.headers.get("user-agent", "")[:120]
        self._sample_phase = 0.0
        self.sender_task: asyncio.Task | None = None

    # ------------------------------------------------------------ rate control
    @property
    def sample_step(self) -> float:
        """Keep one sample out of every `sample_step` samples."""
        return max(CONFIG.sampling.sample_rate_hz / self.rate_hz, 1.0)

    def select_samples(self, samples: list[dict]) -> list[dict]:
        """Decimate a sample batch to this client's display rate."""
        step = self.sample_step
        if step <= 1.0:
            return samples
        selected = []
        for sample in samples:
            self._sample_phase += 1.0
            if self._sample_phase >= step:
                self._sample_phase -= step
                selected.append(sample)
        return selected

    # ------------------------------------------------------------ queueing
    def offer(self, message: dict[str, Any]) -> None:
        """Queue a message without waiting. Drops the oldest message if the queue is full."""
        self.seq += 1
        text = _dumps({**message, "seq": self.seq})
        if self.queue.full():
            with contextlib.suppress(asyncio.QueueEmpty):
                self.queue.get_nowait()
                self.messages_dropped += 1
        self.queue.put_nowait(text)

    async def run_sender(self, on_failure) -> None:
        try:
            while True:
                text = await self.queue.get()
                await asyncio.wait_for(self.websocket.send_text(text), timeout=SEND_TIMEOUT_S)
                self.messages_sent += 1
                self.bytes_sent += len(text)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - closed socket, timeout, network error
            on_failure(self)

    def stats(self) -> dict[str, Any]:
        return {
            "client_id": self.id,
            "connected_s": round(time.time() - self.connected_at, 1),
            "channels": sorted(self.channels),
            "rate_hz": self.rate_hz,
            "messages_sent": self.messages_sent,
            "bytes_sent": self.bytes_sent,
            "messages_dropped": self.messages_dropped,
            "samples_sent": self.samples_sent,
            "queue_length": self.queue.qsize(),
            "last_rtt_ms": self.last_rtt_ms,
            "user_agent": self.user_agent,
        }


class Broadcaster:
    def __init__(self, queue_size: int = CONFIG.broadcast.client_queue_size) -> None:
        self.queue_size = queue_size
        self._clients: dict[int, ClientConnection] = {}
        self._heartbeat_task: asyncio.Task | None = None

    @property
    def client_count(self) -> int:
        return len(self._clients)

    @property
    def clients(self) -> list[ClientConnection]:
        return list(self._clients.values())

    # ------------------------------------------------------------ lifecycle
    async def connect(self, websocket: WebSocket) -> ClientConnection:
        await websocket.accept()
        client = ClientConnection(websocket, self.queue_size)
        self._clients[client.id] = client
        client.sender_task = asyncio.create_task(client.run_sender(self.disconnect),
                                                 name=f"ws-sender-{client.id}")
        logger.info("WebSocket client %d connected (%d total)", client.id, self.client_count)
        self.send(client, {
            "type": "hello",
            "protocol": WS_PROTOCOL,
            "version": WS_PROTOCOL_VERSION,
            "server_version": APP_VERSION,
            "client_id": client.id,
            "channels": list(CHANNELS),
            "rates_hz": list(CONFIG.broadcast.allowed_rates_hz),
            "rate_hz": client.rate_hz,
            "heartbeat_interval_s": CONFIG.broadcast.heartbeat_interval_s,
        })
        return client

    def disconnect(self, client: ClientConnection) -> None:
        if self._clients.pop(client.id, None) is None:
            return
        if client.sender_task is not None and client.sender_task is not asyncio.current_task():
            client.sender_task.cancel()
        logger.info("WebSocket client %d disconnected (%d total, %d dropped messages)",
                    client.id, self.client_count, client.messages_dropped)

    async def close_all(self) -> None:
        self.stop_heartbeat()
        for client in self.clients:
            self.disconnect(client)
            with contextlib.suppress(Exception):
                await client.websocket.close()

    # ------------------------------------------------------------ sending
    @staticmethod
    def _stamp(message: dict[str, Any]) -> dict[str, Any]:
        return {**message, "server_time": round(time.time() * 1000.0, 1)}

    def send(self, client: ClientConnection, message: dict[str, Any]) -> None:
        """Queue a message for one client."""
        client.offer(self._stamp(message))

    async def broadcast(self, message: dict[str, Any]) -> None:
        """Queue a message for all subscribed clients (never blocks on the network).

        Declared async so callers can await it; it returns immediately.
        """
        if not self._clients:
            return
        message = self._stamp(message)
        kind = message.get("type", "")
        for client in self.clients:
            if kind not in ALWAYS_DELIVERED and kind not in client.channels:
                continue
            if kind == "samples":
                selected = client.select_samples(message["samples"])
                if not selected:
                    continue
                client.samples_sent += len(selected)
                client.offer({**message, "samples": selected})
            else:
                client.offer(message)

    # ------------------------------------------------------------ heartbeat
    def start_heartbeat(self) -> None:
        if self._heartbeat_task is None or self._heartbeat_task.done():
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop(), name="ws-heartbeat")

    def stop_heartbeat(self) -> None:
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            self._heartbeat_task = None

    async def _heartbeat_loop(self) -> None:
        while True:
            await asyncio.sleep(CONFIG.broadcast.heartbeat_interval_s)
            await self.broadcast({"type": "heartbeat", "clients": self.client_count})

    def stats(self) -> list[dict[str, Any]]:
        return [client.stats() for client in self.clients]
