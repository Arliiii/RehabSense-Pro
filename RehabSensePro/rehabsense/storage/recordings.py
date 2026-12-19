"""
Stream recordings: raw sensor streams saved as JSON Lines (.jsonl) files.

Why record the RAW lines (not the processed values)?
    A recording can be replayed later through exactly the same parser and
    processing pipeline. When an algorithm is improved in a later phase, old
    recordings (also real ESP32 recordings) can be re-analysed with it.

File format  (docs/RECORDING_FORMAT.md):
    line 1     {"type": "header", "format": "rehabsense-recording", "format_version": 1, ...}
    lines 2..  {"t": 0.012, "line": "<raw text exactly as received>", "truth": {...}}
    last line  {"type": "footer", "entries": 1234, "duration_s": 12.3, "reason": "..."}

    t      seconds since the recording started (host arrival time)
    line   the received text line: data packets, hello, log lines, even corrupted lines
    truth  optional ground truth from the simulator (never present for real hardware)

A recording without footer (e.g. the computer crashed) is still readable;
it is marked as incomplete.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

RECORDING_FORMAT = "rehabsense-recording"
RECORDING_FORMAT_VERSION = 1
RECORDING_SUFFIX = ".jsonl"
RECORDING_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,119}$")
_FOOTER_SCAN_BYTES = 4096


class RecordingError(Exception):
    """Invalid recording id, missing file or unreadable recording."""


def sanitise_label(label: str | None, max_length: int = 40) -> str:
    """Make a user label safe for Windows file names: letters, digits, '_' and '-' only."""
    if not label:
        return ""
    cleaned = re.sub(r"[^A-Za-z0-9_\-]+", "_", label.strip())
    return cleaned.strip("_-")[:max_length]


@dataclass
class RecordingInfo:
    id: str
    file_name: str
    created_at: str
    source: dict[str, Any]
    is_simulated: bool
    label: str
    sample_rate_hz: float | None
    entries: int
    duration_s: float
    size_bytes: int
    complete: bool
    end_reason: str | None = None
    has_truth: bool = False
    header: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def scenario(self) -> str | None:
        return self.source.get("scenario")

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("header")
        data["scenario"] = self.scenario
        return data


class RecordingWriter:
    """Writes one recording file. Not thread-safe; used from the asyncio loop only."""

    def __init__(self, path: Path, header: dict[str, Any]) -> None:
        self.path = path
        self.id = path.stem
        self.header = {"type": "header", "format": RECORDING_FORMAT,
                       "format_version": RECORDING_FORMAT_VERSION, **header}
        self.entries = 0
        self.last_t = 0.0
        self.has_truth = False
        self.closed = False
        self._file = path.open("w", encoding="utf-8", newline="\n")
        self._write_json(self.header)

    def _write_json(self, obj: dict[str, Any]) -> None:
        self._file.write(json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n")

    def write(self, text: str, t: float, truth: dict[str, Any] | None = None) -> None:
        if self.closed:
            raise RecordingError("recording is already closed")
        entry: dict[str, Any] = {"t": round(max(t, 0.0), 4), "line": text.rstrip("\r\n")}
        if truth is not None:
            entry["truth"] = truth
            self.has_truth = True
        self._write_json(entry)
        self.entries += 1
        self.last_t = max(self.last_t, entry["t"])

    def flush(self) -> None:
        if not self.closed:
            self._file.flush()

    @property
    def size_bytes(self) -> int:
        self.flush()
        return self.path.stat().st_size

    def close(self, reason: str = "stopped") -> None:
        if self.closed:
            return
        self._write_json({"type": "footer", "entries": self.entries,
                          "duration_s": round(self.last_t, 4), "has_truth": self.has_truth,
                          "reason": reason, "closed_at": datetime.now().isoformat(timespec="seconds")})
        self._file.close()
        self.closed = True


class RecordingStore:
    """Manages the recordings folder (data/recordings)."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------ paths
    def path_for(self, recording_id: str) -> Path:
        if not RECORDING_ID_PATTERN.match(recording_id or ""):
            raise RecordingError(f"invalid recording id '{recording_id}'")
        return self.directory / f"{recording_id}{RECORDING_SUFFIX}"

    def _new_id(self, source_name: str, scenario: str | None, label: str | None) -> str:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        parts = [stamp, sanitise_label(source_name)]
        if scenario:
            parts.append(sanitise_label(scenario))
        if label and sanitise_label(label):
            parts.append(sanitise_label(label))
        base = "_".join(p for p in parts if p)
        candidate, counter = base, 2
        while (self.directory / f"{candidate}{RECORDING_SUFFIX}").exists():
            candidate = f"{base}_{counter}"
            counter += 1
        return candidate

    # ------------------------------------------------------------ writing
    def create_writer(self, source_metadata: dict[str, Any], *, sample_rate_hz: float,
                      protocol_version: int, app_version: str,
                      label: str | None = None, extra: dict[str, Any] | None = None) -> RecordingWriter:
        recording_id = self._new_id(source_metadata.get("name", "source"),
                                    source_metadata.get("scenario"), label)
        header = {
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "app_version": app_version,
            "protocol_version": protocol_version,
            "sample_rate_hz": sample_rate_hz,
            "is_simulated": bool(source_metadata.get("is_simulated", False)),
            "label": label or "",
            "source": source_metadata,
            **(extra or {}),
        }
        return RecordingWriter(self.path_for(recording_id), header)

    # ------------------------------------------------------------ reading
    def read_info(self, path: Path) -> RecordingInfo:
        try:
            with path.open("r", encoding="utf-8") as file:
                header = json.loads(file.readline())
        except (OSError, ValueError) as exc:
            raise RecordingError(f"cannot read {path.name}: {exc}") from exc
        if header.get("type") != "header" or header.get("format") != RECORDING_FORMAT:
            raise RecordingError(f"{path.name} is not a RehabSense recording")

        footer = self._read_footer(path)
        if footer is not None:
            entries, duration = int(footer.get("entries", 0)), float(footer.get("duration_s", 0.0))
            has_truth, reason = bool(footer.get("has_truth", False)), footer.get("reason")
        else:
            entries, duration, has_truth = 0, 0.0, False
            for entry in self._iter_file_entries(path):
                entries += 1
                duration = max(duration, float(entry.get("t", 0.0)))
                has_truth = has_truth or "truth" in entry
            reason = None

        return RecordingInfo(
            id=path.stem, file_name=path.name,
            created_at=header.get("created_at", ""),
            source=header.get("source", {}),
            is_simulated=bool(header.get("is_simulated", False)),
            label=header.get("label", ""),
            sample_rate_hz=header.get("sample_rate_hz"),
            entries=entries, duration_s=round(duration, 3),
            size_bytes=path.stat().st_size,
            complete=footer is not None, end_reason=reason, has_truth=has_truth,
            header=header,
        )

    @staticmethod
    def _read_footer(path: Path) -> dict[str, Any] | None:
        size = path.stat().st_size
        with path.open("rb") as file:
            file.seek(max(0, size - _FOOTER_SCAN_BYTES))
            tail = file.read().decode("utf-8", errors="replace").strip().splitlines()
        if not tail:
            return None
        try:
            last = json.loads(tail[-1])
        except ValueError:
            return None
        return last if isinstance(last, dict) and last.get("type") == "footer" else None

    @staticmethod
    def _iter_file_entries(path: Path) -> Iterator[dict[str, Any]]:
        with path.open("r", encoding="utf-8") as file:
            for raw in file:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    obj = json.loads(raw)
                except ValueError:
                    continue  # a half-written last line after a crash
                if isinstance(obj, dict) and "line" in obj:
                    yield obj

    def iter_entries(self, recording_id: str) -> Iterator[dict[str, Any]]:
        path = self.path_for(recording_id)
        if not path.is_file():
            raise RecordingError(f"recording '{recording_id}' not found")
        return self._iter_file_entries(path)

    def get(self, recording_id: str) -> RecordingInfo:
        path = self.path_for(recording_id)
        if not path.is_file():
            raise RecordingError(f"recording '{recording_id}' not found")
        return self.read_info(path)

    def list(self) -> list[RecordingInfo]:
        infos = []
        for path in self.directory.glob(f"*{RECORDING_SUFFIX}"):
            try:
                infos.append(self.read_info(path))
            except RecordingError:
                continue
        return sorted(infos, key=lambda info: info.id, reverse=True)

    def delete(self, recording_id: str) -> None:
        path = self.path_for(recording_id)
        if not path.is_file():
            raise RecordingError(f"recording '{recording_id}' not found")
        try:
            path.unlink()
        except OSError as exc:  # Windows: the file is open in another program
            raise RecordingError(f"cannot delete '{recording_id}': {exc}") from exc
