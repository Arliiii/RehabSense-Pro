"""
Generates simulated datasets (recording files) without running the server.

Examples (project root, .venv active):
    python tools\\generate_dataset.py
    python tools\\generate_dataset.py --scenario tremor_like_oscillation --seconds 120 --seed 7
    python tools\\generate_dataset.py --all --seconds 30

Files are written to data\\recordings\\ and appear in the dashboard's
"Recordings & datasets" table, where they can be replayed or downloaded.
Every data line contains the simulator's ground truth (true wrist angle,
angular velocity and grip force) for validating algorithms in later phases.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rehabsense.config import RECORDINGS_DIR  # noqa: E402
from rehabsense.sources.dataset import MAX_DATASET_SECONDS, generate_dataset  # noqa: E402
from rehabsense.sources.scenarios import SCENARIOS, get_scenario  # noqa: E402
from rehabsense.storage.recordings import RecordingStore  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate simulated RehabSense datasets.")
    parser.add_argument("--scenario", default="combined_exercise", choices=sorted(SCENARIOS))
    parser.add_argument("--all", action="store_true", help="generate one file for every scenario")
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--label", default="dataset")
    args = parser.parse_args()

    if not 0 < args.seconds <= MAX_DATASET_SECONDS:
        print(f"--seconds must be between 0 and {MAX_DATASET_SECONDS:.0f}")
        return 1

    store = RecordingStore(RECORDINGS_DIR)
    keys = sorted(SCENARIOS) if args.all else [args.scenario]
    for key in keys:
        start = time.perf_counter()
        info = generate_dataset(store, get_scenario(key), args.seconds, seed=args.seed,
                                label=args.label)
        elapsed = time.perf_counter() - start
        print(f"[ OK ] {info.file_name}")
        print(f"       {info.duration_s:.1f} s of data, {info.entries} lines, "
              f"{info.size_bytes / 1024:.0f} KB, generated in {elapsed:.2f} s")
    print(f"\nSaved in: {RECORDINGS_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
