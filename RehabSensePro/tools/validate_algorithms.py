"""Validate the analysis algorithms against the simulator's ground truth.

Generates a simulated recording for every scenario (in a temporary folder),
analyses it offline exactly like a measurement session and prints the measured
values next to the true values. Nothing is written to data\\.

Usage (in the project folder, with .venv active):
    python tools\\validate_algorithms.py
    python tools\\validate_algorithms.py --seconds 120 --seed 7
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from rehabsense.analysis.offline import analyse_recording  # noqa: E402
from rehabsense.sources.dataset import generate_dataset  # noqa: E402
from rehabsense.sources.scenarios import SCENARIOS, get_scenario  # noqa: E402
from rehabsense.storage.recordings import RecordingStore  # noqa: E402


def fmt(value, digits: int = 2) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def main() -> int:
    parser = argparse.ArgumentParser(description="Algorithm validation with simulated ground truth.")
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    header = (f"{'scenario':<26}{'RMSE':>6}{'max err':>8}{'flex':>8}{'ext':>8}{'grip':>5}"
              f"{'max flex':>14}{'SPARC':>7}{'osc Hz':>8}{'osc deg':>8}{'peak':>5}{'lag s':>7}{'link %':>8}{'time s':>7}")
    print(f"Ground-truth validation: {args.seconds:.0f} s per scenario, seed {args.seed}")
    print("flex/ext = measured/true repetitions, max flex = measured/true degrees")
    print(header)
    print("-" * len(header))
    with tempfile.TemporaryDirectory() as folder:
        store = RecordingStore(Path(folder))
        for key in sorted(SCENARIOS):
            info = generate_dataset(store, get_scenario(key), args.seconds, seed=args.seed)
            started = time.perf_counter()
            result = analyse_recording(store, info.id)
            elapsed = time.perf_counter() - started
            val = result["validation"] or {}
            reps = result["repetitions"]
            band = (result["spectrum"] or {}).get("band", {})
            corr = result["correlation"] or {}
            print(f"{key:<26}{fmt(val.get('angle_rmse_deg')):>6}{fmt(val.get('angle_max_abs_error_deg')):>8}"
                  f"{reps['flexion']:>4}/{fmt(val.get('true_flexion_reps')):<3}"
                  f"{reps['extension']:>4}/{fmt(val.get('true_extension_reps')):<3}{reps['grip']:>5}"
                  f"{fmt(result['rom']['max_flexion_deg'], 1):>8}/{fmt(val.get('true_max_flexion_deg'), 1):<5}"
                  f"{fmt(result['smoothness']['sparc_mean']):>7}{fmt(band.get('peak_hz')):>8}"
                  f"{fmt(band.get('angle_amplitude_deg')):>8}{fmt(band.get('distinct_peak')):>5}"
                  f"{fmt(corr.get('lag_s'), 3):>7}{fmt(result['link']['link_quality_pct'], 1):>8}{elapsed:>7.2f}")
    print()
    print("These numbers test the software against a synthetic model. They say nothing about")
    print("clinical accuracy; real sensors must be validated separately (e.g. with a goniometer).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
