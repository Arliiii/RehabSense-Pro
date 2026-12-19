"""
Prints the simulated sensor stream in the terminal (no server, no browser).

Examples (project root, .venv active):
    python tools\\stream_console.py
    python tools\\stream_console.py --scenario faulty_link --seconds 5
    python tools\\stream_console.py --scenario tremor_like_oscillation --raw

It runs the same chain as the server: SimulatedSource -> PacketParser ->
SequenceTracker -> ProcessingPipeline, and prints a summary at the end.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rehabsense.models import DeviceInfo, LogLine, SensorPacket  # noqa: E402
from rehabsense.processing.pipeline import ProcessingPipeline  # noqa: E402
from rehabsense.protocol.parser import PacketParser, ParseError  # noqa: E402
from rehabsense.protocol.sequence import SequenceTracker  # noqa: E402
from rehabsense.sources.scenarios import SCENARIOS, get_scenario  # noqa: E402
from rehabsense.sources.simulated import SimulatedSource  # noqa: E402


async def run(scenario_key: str, seconds: float, seed: int | None, raw: bool, every: int) -> None:
    source = SimulatedSource(get_scenario(scenario_key), seed=seed)
    parser, tracker, pipeline = PacketParser(), SequenceTracker(), ProcessingPipeline()
    errors: Counter[str] = Counter()
    start = time.perf_counter()

    print(f"Scenario '{scenario_key}' (seed {source.generator.seed}) for {seconds:.1f} s - Ctrl+C to stop\n")
    if not raw:
        print(f"{'t[s]':>7} {'seq':>6} {'pitch':>7} {'gyro_y':>8} {'|a|':>6} {'fsr%':>6}  status")

    async def consume() -> None:
        async for line in source.lines():
            result = parser.parse(line.text, line.host_time)
            if raw:
                print(line.text)
            if isinstance(result, SensorPacket):
                seq = tracker.check(result)
                if not seq.accepted:
                    continue
                sample = pipeline.process(result, seq)
                if not raw and (result.sequence % every == 0 or seq.status.value != "ok"):
                    print(f"{sample.t:7.2f} {sample.sequence:6d} {sample.pitch_deg:7.1f} "
                          f"{sample.gyro_y:8.1f} {sample.accel_magnitude:6.2f} {sample.fsr_pct:6.1f}  "
                          f"{seq.status.value}{' missing=' + str(seq.missing) if seq.missing else ''}")
            elif isinstance(result, ParseError):
                errors[result.code.value] += 1
                if not raw:
                    print(f"{'':7} {'':6} REJECTED {result.code.value}: {result.line[:50]}")
            elif isinstance(result, DeviceInfo) and not raw:
                print(f"hello: device={result.device} firmware={result.firmware}")
            elif isinstance(result, LogLine) and result.text and not raw:
                print(f"log: {result.text}")

    task = asyncio.create_task(consume())
    try:
        await asyncio.sleep(seconds)
    finally:
        await source.stop()
        await asyncio.wait_for(task, timeout=2)

    elapsed = time.perf_counter() - start
    stats = tracker.stats()
    print("\nSummary")
    print(f"  accepted packets : {stats['accepted']}  ({stats['accepted'] / elapsed:.1f} Hz)")
    print(f"  lost / gaps      : {stats['lost']} / {stats['gaps']}")
    print(f"  duplicates       : {stats['duplicates']}")
    print(f"  rejected lines   : {sum(errors.values())} {dict(errors) if errors else ''}")
    print(f"  link quality     : {stats['link_quality_pct']} %")
    print(f"  injected faults  : {source.generator.fault_counts}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Show the simulated RehabSense sensor stream.")
    parser.add_argument("--scenario", default="combined_exercise", choices=sorted(SCENARIOS))
    parser.add_argument("--seconds", type=float, default=3.0)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--raw", action="store_true", help="print the raw JSON lines")
    parser.add_argument("--every", type=int, default=10, help="print every N-th sample (default 10)")
    args = parser.parse_args()
    try:
        asyncio.run(run(args.scenario, args.seconds, args.seed, args.raw, max(args.every, 1)))
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
