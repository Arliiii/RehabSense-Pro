"""
ReplaySource: plays back a recorded stream (.jsonl) as if it were live.

The recorded raw lines go through the same PacketParser, SequenceTracker and
ProcessingPipeline as live data. This lets us:
    - re-analyse a recording with improved algorithms (later phases)
    - develop algorithms on real ESP32 recordings without the hardware present
    - reproduce a problem exactly

Timing: lines are released according to their recorded arrival time "t",
divided by the playback speed (2.0 = twice as fast). As in SimulatedSource,
we wait in small steps and release every line that is due, so the average
rate is correct even with the ~15.6 ms Windows timer resolution.

With loop=True the recording restarts at the end. The sequence numbers jump
back, so the SequenceTracker reports a RESET and the pipeline starts a new
segment, exactly like a device reboot.
"""

from __future__ import annotations

import asyncio
import time
from typing import AsyncIterator

from rehabsense.sources.base import RawLine, SensorSource, SourceState
from rehabsense.storage.recordings import RecordingInfo, RecordingStore

MAX_WAIT_S = 0.02
ALLOWED_SPEEDS = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0)


class ReplaySource(SensorSource):
    name = "replay"

    def __init__(self, store: RecordingStore, info: RecordingInfo,
                 speed: float = 1.0, loop: bool = False) -> None:
        super().__init__()
        if speed <= 0:
            raise ValueError("replay speed must be positive")
        self.store = store
        self.info = info
        self.speed = speed
        self.loop = loop
        self.is_simulated = info.is_simulated   # replayed simulation stays labelled as simulated
        self.emitted = 0          # lines emitted in total
        self.position = 0         # lines emitted in the current pass
        self.loops_completed = 0
        self._stop_event = asyncio.Event()

    @property
    def recording_id(self) -> str:
        return self.info.id

    async def start(self) -> None:
        self._stop_event.clear()
        self.state = SourceState.RUNNING

    async def stop(self) -> None:
        self._stop_event.set()
        if self.state is not SourceState.FINISHED:
            self.state = SourceState.STOPPED

    async def lines(self) -> AsyncIterator[RawLine]:
        if self.state is not SourceState.RUNNING:
            await self.start()

        while not self._stop_event.is_set():
            start = time.perf_counter()
            first_t: float | None = None
            self.position = 0
            for entry in self.store.iter_entries(self.info.id):
                if self._stop_event.is_set():
                    return
                t = float(entry.get("t", 0.0))
                if first_t is None:
                    first_t = t
                due = start + (t - first_t) / self.speed
                while True:
                    now = time.perf_counter()
                    if now >= due or self._stop_event.is_set():
                        break
                    await asyncio.sleep(min(due - now, MAX_WAIT_S))
                if self._stop_event.is_set():
                    return
                self.emitted += 1
                self.position += 1
                yield RawLine(str(entry["line"]), time.perf_counter(), entry.get("truth"))
                if self.emitted % 50 == 0:
                    await asyncio.sleep(0)   # let other tasks run during fast replays

            self.loops_completed += 1
            if not self.loop:
                self.state = SourceState.FINISHED
                return

    @property
    def progress_pct(self) -> float:
        return round(min(100.0, 100.0 * self.position / max(self.info.entries, 1)), 1)

    def describe(self) -> dict:
        info = super().describe()
        info.update({
            "recording_id": self.info.id,
            "scenario": self.info.scenario,
            "original_source": self.info.source.get("name"),
            "speed": self.speed,
            "loop": self.loop,
            "progress_pct": self.progress_pct,
            "loops_completed": self.loops_completed,
            "duration_s": self.info.duration_s,
        })
        return info
