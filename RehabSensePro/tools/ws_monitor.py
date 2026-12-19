"""
WebSocket monitor and load test for RehabSense Pro (server must be running).

Examples (second terminal, project root, .venv active):
    python tools\\ws_monitor.py
    python tools\\ws_monitor.py --seconds 20 --rate 50
    python tools\\ws_monitor.py --clients 10 --seconds 15      (load test)
    python tools\\ws_monitor.py --slow                          (simulate a frozen client)

Per second it prints, summed over all clients:
    msg/s      WebSocket messages received
    smp/s      sensor samples received
    KB/s       received data
    rtt        round-trip time of JSON pings (ms, average)
    srv        server latency: line arrival -> hand-over to the WebSocket (ms)
    lost       messages the server dropped for these clients (gaps in "seq")

--slow makes one extra client stop reading for 8 seconds. The other clients
must keep receiving normally (no drop in smp/s): one slow client never delays
the others. Short pauses are often absorbed by the operating system's network
buffers, so the slow client may lose 0 messages; the server only starts
dropping its oldest messages once those buffers and its queue are full
(this case is covered by tests/test_broadcaster.py).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time

try:
    from websockets.asyncio.client import connect
except ImportError:  # pragma: no cover
    print("The 'websockets' package is missing. Run setup.bat first.")
    sys.exit(1)

URL = "ws://127.0.0.1:8000/ws/live"


class ClientStats:
    def __init__(self) -> None:
        self.messages = 0
        self.samples = 0
        self.bytes = 0
        self.lost = 0
        self.rtts: list[float] = []
        self.server_latency: list[float] = []
        self.last_seq = 0
        self.client_id = None


async def run_client(index: int, stats: ClientStats, rate: float, stop: asyncio.Event,
                     pause_s: float = 0.0) -> None:
    async with connect(URL, max_size=2**22) as ws:
        if rate:
            await ws.send(json.dumps({"cmd": "set_rate", "hz": rate}))

        async def pinger() -> None:
            ping_id = 0
            while not stop.is_set():
                ping_id += 1
                await ws.send(json.dumps({"cmd": "ping", "id": ping_id,
                                          "client_time": time.perf_counter() * 1000.0}))
                await asyncio.sleep(1.0)

        ping_task = asyncio.create_task(pinger())
        paused = False
        start = time.perf_counter()
        try:
            while not stop.is_set():
                if pause_s and not paused and time.perf_counter() - start > 2.0:
                    paused = True
                    print(f"  [client {index}] not reading for {pause_s:.0f} s ...")
                    await asyncio.sleep(pause_s)
                    print(f"  [client {index}] reading again")
                try:
                    text = await asyncio.wait_for(ws.recv(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue
                message = json.loads(text)
                stats.messages += 1
                stats.bytes += len(text)
                seq = message.get("seq", 0)
                if stats.last_seq and seq > stats.last_seq + 1:
                    stats.lost += seq - stats.last_seq - 1
                stats.last_seq = seq
                kind = message.get("type")
                if kind == "hello":
                    stats.client_id = message.get("client_id")
                elif kind == "samples":
                    stats.samples += len(message["samples"])
                    stats.server_latency.append(message.get("latency_ms", {}).get("newest", 0.0))
                elif kind == "pong" and isinstance(message.get("client_time"), (int, float)):
                    stats.rtts.append(time.perf_counter() * 1000.0 - message["client_time"])
        finally:
            ping_task.cancel()


async def main_async(args: argparse.Namespace) -> int:
    stop = asyncio.Event()
    normal = [ClientStats() for _ in range(args.clients)]
    slow = ClientStats() if args.slow else None
    tasks = [asyncio.create_task(run_client(i + 1, s, args.rate, stop)) for i, s in enumerate(normal)]
    if slow is not None:
        tasks.append(asyncio.create_task(run_client(0, slow, args.rate, stop, pause_s=8.0)))

    print(f"Connecting {args.clients} client(s){' + 1 slow client' if slow else ''} to {URL} "
          f"for {args.seconds:.0f} s (rate {args.rate or 100:g} Hz)\n")
    print(f"{'time':>5} {'msg/s':>7} {'smp/s':>7} {'KB/s':>7} {'rtt ms':>7} {'srv ms':>7} {'lost':>6}")

    previous = (0, 0, 0)
    start = time.perf_counter()
    try:
        for second in range(1, int(args.seconds) + 1):
            await asyncio.sleep(1.0)
            failed = [t for t in tasks if t.done() and t.exception()]
            if failed:
                print(f"\n[ERROR] {failed[0].exception()!r}")
                print("Is the server running? Start run_server.bat first.")
                return 1
            msgs = sum(s.messages for s in normal)
            smps = sum(s.samples for s in normal)
            kb = sum(s.bytes for s in normal) / 1024
            rtts = [r for s in normal for r in s.rtts[-3:]]
            srv = [v for s in normal for v in s.server_latency[-25:]]
            print(f"{second:>4}s {msgs - previous[0]:>7} {smps - previous[1]:>7} "
                  f"{kb - previous[2]:>7.1f} {statistics.fmean(rtts) if rtts else 0:>7.1f} "
                  f"{statistics.fmean(srv) if srv else 0:>7.1f} {sum(s.lost for s in normal):>6}")
            previous = (msgs, smps, kb)
    finally:
        stop.set()
        await asyncio.gather(*tasks, return_exceptions=True)

    elapsed = time.perf_counter() - start
    all_rtt = [r for s in normal for r in s.rtts]
    print("\nSummary (normal clients)")
    print(f"  samples per client : {statistics.fmean(s.samples for s in normal) / elapsed:.1f} /s")
    if all_rtt:
        print(f"  round-trip time    : mean {statistics.fmean(all_rtt):.1f} ms, "
              f"max {max(all_rtt):.1f} ms")
    print(f"  lost messages      : {sum(s.lost for s in normal)}")
    if slow is not None:
        print(f"  slow client lost   : {slow.lost} messages (0 is possible: OS buffers "
              f"absorbed the pause; what matters is that the normal clients were not slowed down)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Monitor / load-test the RehabSense WebSocket.")
    parser.add_argument("--seconds", type=float, default=10.0)
    parser.add_argument("--clients", type=int, default=1)
    parser.add_argument("--rate", type=float, default=0.0, help="display rate: 100, 50, 25 or 10 Hz")
    parser.add_argument("--slow", action="store_true", help="add one client that stops reading for 8 s")
    args = parser.parse_args()
    args.clients = max(1, min(args.clients, 50))
    try:
        return asyncio.run(main_async(args))
    except KeyboardInterrupt:
        print("\nStopped.")
        return 0
    except OSError as exc:
        print(f"[ERROR] cannot connect: {exc}. Start run_server.bat first.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
