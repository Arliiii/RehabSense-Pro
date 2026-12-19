"""
SimulatedSource: real-time simulation mode.

Wraps SensorDataGenerator and releases its lines at the configured sample rate.

Windows timing note:
    On Windows, asyncio.sleep(0.01) usually sleeps about 15.6 ms (the default
    system timer resolution). Sleeping once per sample would therefore give
    ~64 Hz instead of 100 Hz. Instead we use "catch-up scheduling": on every
    wake-up we compute how many samples SHOULD exist by now
    (elapsed_time * sample_rate) and emit all missing ones. The average rate is
    exactly 100 Hz on every operating system, and the device timestamps inside
    the packets are always exactly 10 ms apart.
"""

from __future__ import annotations

import asyncio
import time
from typing import AsyncIterator

from rehabsense.config import CONFIG
from rehabsense.sources.base import RawLine, SensorSource, SourceState
from rehabsense.sources.generator import SensorDataGenerator
from rehabsense.sources.scenarios import Scenario, scenario_to_dict

TICK_S = 0.005               # requested wake-up interval (actual may be ~15 ms on Windows)
MAX_BACKLOG_SAMPLES = 200    # if the PC was frozen longer than this, skip ahead instead of bursting


class SimulatedSource(SensorSource):
    name = "simulation"
    is_simulated = True

    def __init__(self, scenario: Scenario, seed: int | None = None,
                 sample_rate_hz: float = CONFIG.sampling.sample_rate_hz) -> None:
        super().__init__()
        self.generator = SensorDataGenerator(scenario, seed=seed, sample_rate_hz=sample_rate_hz)
        self.sample_rate_hz = sample_rate_hz
        self._stop_event = asyncio.Event()
        self.skipped_samples = 0

    @property
    def scenario(self) -> Scenario:
        return self.generator.scenario

    async def start(self) -> None:
        self._stop_event.clear()
        self.state = SourceState.RUNNING

    async def stop(self) -> None:
        self._stop_event.set()
        self.state = SourceState.STOPPED

    async def lines(self) -> AsyncIterator[RawLine]:
        if self.state is not SourceState.RUNNING:
            await self.start()

        for text in self.generator.startup_lines():
            yield RawLine(text, time.perf_counter())

        start = time.perf_counter()
        emitted = 0
        while not self._stop_event.is_set():
            now = time.perf_counter()
            due = int((now - start) * self.sample_rate_hz) - emitted

            if due > MAX_BACKLOG_SAMPLES:
                # The process was paused (debugger, sleep mode...). Advance the
                # generator without flooding the pipeline; this appears as a gap.
                skip = due - MAX_BACKLOG_SAMPLES
                for _ in range(skip):
                    self.generator.next_sample()
                emitted += skip
                self.skipped_samples += skip
                due = MAX_BACKLOG_SAMPLES

            for _ in range(due):
                for text, truth in self.generator.next_raw():
                    yield RawLine(text, now, truth)
                emitted += 1

            await asyncio.sleep(TICK_S)

    def metadata(self) -> dict:
        info = super().metadata()
        info["parameters"] = scenario_to_dict(self.scenario)
        return info

    def describe(self) -> dict:
        info = super().describe()
        info.update({
            "scenario": self.scenario.key,
            "seed": self.generator.seed,
            "sample_rate_hz": self.sample_rate_hz,
            "injected_faults": dict(self.generator.fault_counts),
            "skipped_samples": self.skipped_samples,
        })
        return info
