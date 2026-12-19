"""
Offline dataset generation: creates a recording file from the simulator
WITHOUT waiting in real time (60 s of data is generated in about a second).

The file has exactly the same format as a live recording and can be replayed,
downloaded or used as a test dataset for the algorithms in later phases.
Each data line carries the simulator's ground truth.
"""

from __future__ import annotations

from rehabsense.config import APP_VERSION, CONFIG
from rehabsense.protocol.schema import PROTOCOL_VERSION
from rehabsense.sources.generator import SensorDataGenerator
from rehabsense.sources.scenarios import Scenario, scenario_to_dict
from rehabsense.storage.recordings import RecordingInfo, RecordingStore

MAX_DATASET_SECONDS = 600.0


def generate_dataset(store: RecordingStore, scenario: Scenario, seconds: float,
                     seed: int | None = None, label: str | None = None,
                     sample_rate_hz: float = CONFIG.sampling.sample_rate_hz) -> RecordingInfo:
    if not 0 < seconds <= MAX_DATASET_SECONDS:
        raise ValueError(f"seconds must be between 0 and {MAX_DATASET_SECONDS:.0f}")

    generator = SensorDataGenerator(scenario, seed=seed, sample_rate_hz=sample_rate_hz)
    metadata = {
        "name": "simulation",
        "is_simulated": True,
        "offline": True,
        "scenario": scenario.key,
        "seed": generator.seed,
        "sample_rate_hz": sample_rate_hz,
        "parameters": scenario_to_dict(scenario),
    }
    writer = store.create_writer(metadata, sample_rate_hz=sample_rate_hz,
                                 protocol_version=PROTOCOL_VERSION, app_version=APP_VERSION,
                                 label=label or "dataset")
    try:
        for line in generator.startup_lines():
            writer.write(line, 0.0)
        total = int(round(seconds * sample_rate_hz))
        for _ in range(total):
            t = generator.sample_index / sample_rate_hz
            for line, truth in generator.next_raw():
                writer.write(line, t, truth)
    finally:
        writer.close(reason="generated")
    return store.get(writer.id)
