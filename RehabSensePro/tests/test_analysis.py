"""Tests for the analysis layer (Phases 5-8): filters, calibration, repetitions,
smoothness, stability, spectrum, cross-correlation and offline validation.

The simulator's ground truth is used as the reference, so these tests check
that the algorithms recover known synthetic values - not clinical accuracy.
"""

import math

import numpy as np
import pytest

from rehabsense.analysis.correlation import analyse_correlation
from rehabsense.analysis.engine import LiveAnalysisEngine
from rehabsense.analysis.offline import AnalysisError, analyse_lines, analyse_recording
from rehabsense.analysis.repetitions import RepetitionCounter
from rehabsense.analysis.rom import RomTracker, rom_from_array
from rehabsense.analysis.smoothness import sparc, velocity_peaks
from rehabsense.analysis.spectrum import analyse_spectrum
from rehabsense.analysis.stability import find_holds, summarise_holds
from rehabsense.processing.calibration import Calibration, CalibrationCollector, CalibrationError
from rehabsense.processing.orientation import ComplementaryFilter
from rehabsense.sources.dataset import generate_dataset
from rehabsense.sources.scenarios import get_scenario
from rehabsense.storage.recordings import RecordingStore

FS = 100.0


def min_jerk(n: int, amplitude: float) -> np.ndarray:
    s = np.linspace(0.0, 1.0, n)
    return amplitude * (10 * s ** 3 - 15 * s ** 4 + 6 * s ** 5)


def wrist_cycles(cycles: int = 3, amp: float = 40.0) -> tuple[np.ndarray, np.ndarray]:
    """Rest - flex - hold - return - rest, repeated; returns angle and velocity."""
    parts = []
    for _ in range(cycles):
        parts += [np.zeros(100), min_jerk(100, amp), np.full(80, amp), amp - min_jerk(100, amp)]
    parts.append(np.zeros(150))
    angle = np.concatenate(parts)
    return angle, np.gradient(angle, 1 / FS)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return RecordingStore(tmp_path_factory.mktemp("recordings"))


@pytest.fixture(scope="module")
def combined(store):
    info = generate_dataset(store, get_scenario("combined_exercise"), 60.0, seed=7)
    return analyse_recording(store, info.id)


@pytest.fixture(scope="module")
def tremor(store):
    info = generate_dataset(store, get_scenario("tremor_like_oscillation"), 60.0, seed=7)
    return analyse_recording(store, info.id), info


# ------------------------------------------------------------ processing
def test_complementary_filter_converges_and_tracks_gyro():
    f = ComplementaryFilter(0.5)
    angle = 0.0
    for _ in range(300):                       # accelerometer says 30 deg, no rotation
        angle = f.update(30.0, 0.0, 0.01)
    assert angle == pytest.approx(30.0, abs=0.1)
    for _ in range(100):                       # 1 s at 20 deg/s, accelerometer agrees
        angle = f.update(angle + 0.2, 20.0, 0.01)
    assert 48.0 < angle < 52.0


def test_complementary_filter_reinitialises_on_time_gap():
    f = ComplementaryFilter(0.5)
    f.update(0.0, 0.0, 0.01)
    assert f.update(45.0, 0.0, 2.0) == pytest.approx(45.0)    # gap -> trust accelerometer


def test_calibration_grip_scales():
    cal = Calibration(grip_rest_pct=10.0)
    assert cal.grip_scale == "pct_of_adc"
    assert cal.grip_percent(30.0) == pytest.approx(20.0)
    assert cal.grip_percent(5.0) == 0.0
    cal.grip_max_pct = 60.0
    assert cal.grip_scale == "pct_of_max_grip"
    assert cal.grip_percent(35.0) == pytest.approx(50.0)
    again = Calibration.from_dict(cal.to_dict())
    assert again.grip_max_pct == 60.0 and again.grip_scale == "pct_of_max_grip"


def test_calibration_rest_computes_bias_and_neutral():
    col = CalibrationCollector()
    col.begin("rest", 1.0)
    rng = np.random.default_rng(2)
    for i in range(200):
        col.add(i / FS, (1.5 + rng.normal(0, 0.1), -0.5, 0.2), (0.0, 0.0, 9.81),
                12.0 + rng.normal(0, 0.05), -3.0, 4.0)
    cal = col.finish(Calibration(), source="simulation")
    assert cal.rest_calibrated
    assert cal.gyro_bias_dps[0] == pytest.approx(1.5, abs=0.05)
    assert cal.neutral_pitch_deg == pytest.approx(12.0, abs=0.05)
    assert cal.grip_rest_pct == pytest.approx(4.0)


def test_calibration_rejects_movement_and_weak_grip():
    col = CalibrationCollector()
    col.begin("rest", 1.0)
    for i in range(200):
        col.add(i / FS, (50 * math.sin(i / 5), 0.0, 0.0), (0.0, 0.0, 9.81), 0.0, 0.0, 0.0)
    with pytest.raises(CalibrationError, match="movement"):
        col.finish(Calibration())
    col.begin("max_grip", 1.0)
    for i in range(200):
        col.add(i / FS, (0.0, 0.0, 0.0), (0.0, 0.0, 9.81), 0.0, 0.0, 2.0)
    with pytest.raises(CalibrationError, match="too weak"):
        col.finish(Calibration())
    with pytest.raises(CalibrationError):
        col.finish(Calibration())                # nothing in progress


# ------------------------------------------------------------ repetitions / ROM
def test_repetition_counter_counts_flexion_cycles():
    angle, velocity = wrist_cycles(3, 40.0)
    counter = RepetitionCounter(FS)
    for i, (a, v) in enumerate(zip(angle, velocity)):
        counter.update(i / FS, float(a), float(v), 0.0)
    counts = counter.counts()
    assert counts["flexion"] == 3 and counts["extension"] == 0
    peaks = [r.peak_value for r in counter.repetitions]
    assert all(p == pytest.approx(40.0, abs=0.5) for p in peaks)


def test_small_movements_are_not_repetitions():
    angle, velocity = wrist_cycles(3, 8.0)       # below the 10 deg start threshold
    counter = RepetitionCounter(FS)
    for i, (a, v) in enumerate(zip(angle, velocity)):
        counter.update(i / FS, float(a), float(v), 0.0)
    assert counter.counts()["flexion"] == 0


def test_rom_tracker_and_array():
    tracker = RomTracker()
    for a in (-20.0, 5.0, 35.0, 0.0):
        tracker.update(a)
    summary = tracker.summary()
    assert summary["max_flexion_deg"] == pytest.approx(35.0)
    assert summary["max_extension_deg"] == pytest.approx(20.0)
    arr = rom_from_array(np.array([-20.0, 5.0, 35.0, 0.0]))
    assert arr["max_flexion_deg"] == pytest.approx(35.0)


# ------------------------------------------------------------ smoothness
def test_sparc_prefers_smooth_movement():
    speed = np.abs(np.gradient(min_jerk(150, 40.0), 1 / FS))
    t = np.arange(150) / FS
    jerky = speed * (1 + 0.6 * np.sin(2 * np.pi * 6 * t))
    smooth_value = sparc(speed, FS)
    jerky_value = sparc(np.abs(jerky), FS)
    assert -1.8 < smooth_value < -1.3                 # literature value for minimum jerk ~ -1.4..-1.6
    assert jerky_value < smooth_value
    assert velocity_peaks(speed) == 1
    assert velocity_peaks(np.abs(jerky)) > 1


# ------------------------------------------------------------ stability
def test_find_holds_detects_still_periods():
    angle, velocity = wrist_cycles(2, 40.0)
    t = np.arange(angle.size) / FS
    rng = np.random.default_rng(3)
    noisy = angle + rng.normal(0, 0.05, angle.size)
    holds = find_holds(t, noisy, velocity, FS)
    assert len(holds) >= 4                       # rest + plateau per cycle, final rest
    summary = summarise_holds(holds)
    assert summary["holds"] == len(holds)
    assert summary["angle_sd_deg"] < 0.2
    assert summary["away_from_neutral"]["holds"] >= 2
    assert all(h["duration_s"] >= 0.3 for h in holds)


# ------------------------------------------------------------ spectrum / correlation
def test_spectrum_finds_6hz_oscillation():
    t = np.arange(0, 30, 1 / FS)
    angle = 1.5 * np.sin(2 * np.pi * 6.0 * t)
    velocity = np.gradient(angle, 1 / FS)
    result = analyse_spectrum(t, velocity, FS)
    band = result["band"]
    assert band["distinct_peak"] is True
    assert band["peak_hz"] == pytest.approx(6.0, abs=0.05)
    assert band["angle_amplitude_deg"] == pytest.approx(1.5, rel=0.1)


def test_spectrum_no_distinct_peak_for_noise():
    rng = np.random.default_rng(4)
    t = np.arange(0, 30, 1 / FS)
    result = analyse_spectrum(t, rng.normal(0, 1, t.size), FS)
    assert result["band"]["distinct_peak"] is False


def test_correlation_lag():
    t = np.arange(0, 30, 1 / FS)
    wrist = 30 * np.sin(2 * np.pi * 0.3 * t)
    grip = 30 * np.sin(2 * np.pi * 0.3 * (t - 0.2)) + 10
    result = analyse_correlation(t, wrist, grip, FS)
    assert result["available"]
    assert abs(result["lag_s"]) == pytest.approx(0.2, abs=0.02)
    assert result["r_peak"] > 0.95
    flat = analyse_correlation(t, wrist, np.zeros_like(t), FS)
    assert flat["available"] is False


# ------------------------------------------------------------ offline + validation
def test_offline_combined_matches_ground_truth(combined):
    val = combined["validation"]
    assert val is not None and val["samples_compared"] > 5000
    assert val["angle_rmse_deg"] < 2.0
    reps = combined["repetitions"]
    assert reps["flexion"] == val["true_flexion_reps"]
    assert reps["extension"] == val["true_extension_reps"]
    assert reps["grip"] >= 1
    assert combined["rom"]["max_flexion_deg"] == pytest.approx(val["true_max_flexion_deg"], abs=3.0)
    corr = combined["correlation"]
    assert corr["available"] and abs(corr["lag_s"]) == pytest.approx(0.15, abs=0.05)
    assert combined["smoothness"]["sparc_mean"] is not None
    assert len(combined["series"]["t"]) == len(combined["series"]["wrist_angle_deg"])


def test_offline_tremor_detected(tremor):
    result, info = tremor
    band = result["spectrum"]["band"]
    params = result["validation"]["scenario_parameters"]
    assert params["tremor_enabled"]
    assert band["distinct_peak"]
    assert band["peak_hz"] == pytest.approx(params["tremor_frequency_hz"], abs=0.1)
    assert band["angle_amplitude_deg"] == pytest.approx(params["tremor_amplitude_deg"], rel=0.25)


def test_offline_rejects_too_short_input():
    with pytest.raises(AnalysisError):
        analyse_lines([("not json", None)] * 10)


# ------------------------------------------------------------ live engine
def test_live_engine_snapshot(store):
    info = generate_dataset(store, get_scenario("combined_exercise"), 20.0, seed=3)
    from rehabsense.processing.pipeline import ProcessingPipeline
    from rehabsense.protocol.parser import PacketParser
    from rehabsense.protocol.sequence import SequenceTracker
    from rehabsense.models import SensorPacket
    parser, tracker, pipeline = PacketParser(), SequenceTracker(), ProcessingPipeline()
    engine = LiveAnalysisEngine()
    for entry in store.iter_entries(info.id):
        packet = parser.parse(entry["line"])
        if not isinstance(packet, SensorPacket):
            continue
        seq = tracker.check(packet)
        if seq.accepted:
            engine.update(pipeline.process(packet, seq).to_dict())
    snap = engine.snapshot()
    assert snap["samples"] > 1500
    assert snap["repetitions"]["flexion"] >= 1 and snap["rom"]["max_flexion_deg"] > 20
    new = engine.pop_new_repetitions()
    assert len(new) >= 2 and engine.pop_new_repetitions() == []
