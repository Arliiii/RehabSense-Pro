"""
SensorSource: the ONE interface shared by every data source.

    SimulatedSource  (Phase 1)   -> synthetic JSON lines
    ReplaySource     (Phase 2)   -> JSON lines from a recorded .jsonl file
    SerialSource     (Phase 11)  -> JSON lines from the ESP32 over USB serial

A source only produces raw text lines. It never parses or processes them.
Parsing (rehabsense.protocol) and processing (rehabsense.processing) are
completely independent of where the data came from.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any, AsyncIterator


@dataclass(frozen=True, slots=True)
class RawLine:
    """One raw text line as received from a source."""

    text: str
    host_time: float  # time.perf_counter() at arrival on the host
    truth: dict[str, Any] | None = None  # simulator ground truth (never sent by real hardware)


class SourceState(str, Enum):
    STOPPED = "stopped"
    RUNNING = "running"
    STALLED = "stalled"            # running but no data for a while
    DISCONNECTED = "disconnected"  # hardware link lost (serial only)
    FINISHED = "finished"          # finite source (replay) reached its end
    ERROR = "error"


class SensorSource(ABC):
    """Abstract base class for all sensor data sources."""

    #: Short machine-readable name, e.g. "simulation" or "hardware".
    name: str = "abstract"
    #: True for synthetic data. The UI and reports must label such data clearly.
    is_simulated: bool = False

    def __init__(self) -> None:
        self.state: SourceState = SourceState.STOPPED

    @abstractmethod
    async def start(self) -> None:
        """Open the source (start generator thread, open COM port, ...)."""

    @abstractmethod
    async def stop(self) -> None:
        """Close the source and release all resources. Must be safe to call twice."""

    @abstractmethod
    def lines(self) -> AsyncIterator[RawLine]:
        """Asynchronously yield RawLine objects until the source is stopped."""

    def describe(self) -> dict:
        """Short status information shown in the dashboard (sent every second)."""
        return {"name": self.name, "is_simulated": self.is_simulated, "state": self.state.value}

    def metadata(self) -> dict:
        """Complete description of the source, stored in recording headers."""
        return self.describe()
