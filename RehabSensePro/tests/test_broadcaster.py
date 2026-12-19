"""Tests for the per-client WebSocket broadcaster (queues, backpressure, decimation)."""

import asyncio
import json

from rehabsense.core.broadcaster import Broadcaster


class FakeWebSocket:
    """Minimal stand-in for starlette's WebSocket."""

    def __init__(self, delay: float = 0.0, fail: bool = False) -> None:
        self.headers = {"user-agent": "pytest"}
        self.sent: list[dict] = []
        self.delay = delay
        self.fail = fail
        self.blocked = asyncio.Event() if delay == float("inf") else None

    async def accept(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def send_text(self, text: str) -> None:
        if self.fail:
            raise RuntimeError("connection closed")
        if self.blocked is not None:
            await self.blocked.wait()          # never returns: a frozen client
        if self.delay:
            await asyncio.sleep(self.delay)
        self.sent.append(json.loads(text))


def samples(n: int, start: int = 0) -> list[dict]:
    return [{"t": (start + i) / 100, "sequence": start + i} for i in range(n)]


def run(coro):
    return asyncio.run(coro)


def test_hello_and_sequence_numbers():
    async def scenario():
        b = Broadcaster(queue_size=10)
        ws = FakeWebSocket()
        client = await b.connect(ws)
        for _ in range(3):
            await b.broadcast({"type": "status", "x": 1})
        await asyncio.sleep(0.05)
        return client, ws

    client, ws = run(scenario())
    assert ws.sent[0]["type"] == "hello" and ws.sent[0]["client_id"] == client.id
    assert [m["seq"] for m in ws.sent] == [1, 2, 3, 4]
    assert all("server_time" in m for m in ws.sent)


def test_frozen_client_does_not_block_others_and_drops_oldest():
    async def scenario():
        b = Broadcaster(queue_size=5)
        frozen_ws, normal_ws = FakeWebSocket(delay=float("inf")), FakeWebSocket()
        frozen = await b.connect(frozen_ws)
        await b.connect(normal_ws)
        for i in range(50):
            await b.broadcast({"type": "samples", "samples": samples(4, i * 4)})
            await asyncio.sleep(0)
        await asyncio.sleep(0.05)
        return frozen, normal_ws

    frozen, normal_ws = run(scenario())
    assert len([m for m in normal_ws.sent if m["type"] == "samples"]) == 50   # nothing lost
    assert frozen.queue.qsize() == 5                                         # bounded memory
    assert frozen.messages_dropped >= 40
    # The frozen client's queue holds the NEWEST messages (oldest were dropped).
    newest = json.loads(frozen.queue._queue[-1])
    assert newest["samples"][-1]["sequence"] == 199


def test_failed_client_is_removed():
    async def scenario():
        b = Broadcaster()
        await b.connect(FakeWebSocket(fail=True))
        await asyncio.sleep(0.05)
        return b.client_count

    assert run(scenario()) == 0


def test_rate_decimation_per_client():
    async def scenario():
        b = Broadcaster(queue_size=1000)
        full_ws, slow_ws = FakeWebSocket(), FakeWebSocket()
        await b.connect(full_ws)
        slow = await b.connect(slow_ws)
        slow.rate_hz = 25.0
        for i in range(25):                                   # 100 samples = 1 s
            await b.broadcast({"type": "samples", "samples": samples(4, i * 4)})
        await asyncio.sleep(0.05)
        return full_ws, slow_ws

    full_ws, slow_ws = run(scenario())
    count = lambda ws: sum(len(m["samples"]) for m in ws.sent if m["type"] == "samples")
    assert count(full_ws) == 100
    assert count(slow_ws) == 25
    seqs = [s["sequence"] for m in slow_ws.sent if m["type"] == "samples" for s in m["samples"]]
    assert all(b - a == 4 for a, b in zip(seqs, seqs[1:]))   # evenly spaced


def test_channel_subscription_filters_messages():
    async def scenario():
        b = Broadcaster()
        ws = FakeWebSocket()
        client = await b.connect(ws)
        client.channels = {"status"}
        await b.broadcast({"type": "samples", "samples": samples(4)})
        await b.broadcast({"type": "events", "events": []})
        await b.broadcast({"type": "status"})
        await b.broadcast({"type": "heartbeat"})
        await asyncio.sleep(0.05)
        return [m["type"] for m in ws.sent]

    assert run(scenario()) == ["hello", "status", "heartbeat"]


def test_heartbeat_task_runs_and_stops():
    async def scenario():
        from rehabsense.core import broadcaster as module
        b = Broadcaster()
        ws = FakeWebSocket()
        await b.connect(ws)
        original = module.CONFIG.broadcast.heartbeat_interval_s
        object.__setattr__(module.CONFIG.broadcast, "heartbeat_interval_s", 0.02)
        try:
            b.start_heartbeat()
            await asyncio.sleep(0.1)
            await b.close_all()
        finally:
            object.__setattr__(module.CONFIG.broadcast, "heartbeat_interval_s", original)
        return [m["type"] for m in ws.sent]

    assert "heartbeat" in run(scenario())
