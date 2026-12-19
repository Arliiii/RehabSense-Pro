"""Tests for the motion model, scenarios, data generator and SimulatedSource."""

import asyncio
import math

import pytest

from rehabsense.models import DeviceInfo, LogLine, SensorPacket
from rehabsense.processing.orientation import accel_tilt_deg
from rehabsense.protocol.parser import PacketParser, ParseError
from rehabsense.protocol.sequence import SequenceStatus, SequenceTracker
from rehabsense.sources.generator import SensorDataGenerator
from rehabsense.sources.motion_model import MotionModel, MotionParameters, minimum_jerk
from rehabsense.sources.scenarios import SCENARIOS, customise_scenario, get_scenario, list_scenarios
from rehabsense.sources.simulated import SimulatedSource

parser = PacketParser()


def test_minimum_jerk_boundaries():
    assert minimum_jerk(0.0) == (0.0, 0.0, 0.0)
    s, ds, dds = minimum_jerk(1.0)
    assert s == pytest.approx(1.0) and ds == pytest.approx(0.0) and dds == pytest.approx(0.0)
    assert minimum_jerk(0.5)[0] == pytest.approx(0.5)


def test_motion_model_reaches_flexion_and_extension():
    model = MotionModel(MotionParameters(flexion_deg=45, extension_deg=35, grip_enabled=False))
    angles = [model.truth(i / 100).wrist_angle_deg for i in range(int(model.wrist.period * 100))]
    assert max(angles) == pytest.approx(45, abs=0.1)
    assert min(angles) == pytest.approx(-35, abs=0.1)


def test_ideal_accelerometer_matches_tilt_at_rest():
    model = MotionModel(MotionParameters())
    for angle in (-30.0, 0.0, 20.0, 45.0):
        state = model.truth(0.0).__class__(angle, 0.0, 0.0, 0.0)   # static pose
        accel, _ = model.ideal_imu(state)
        _, pitch = accel_tilt_deg(*accel)
        assert pitch == pytest.approx(angle, abs=1e-9)
        assert math.dist(accel, (0, 0, 0)) == pytest.approx(9.80665)


@pytest.mark.parametrize("key", list(SCENARIOS))
def test_every_scenario_produces_valid_packets(key):
    generator = SensorDataGenerator(get_scenario(key), seed=7)
    for _ in range(300):
        packet = generator.next_sample().packet
        assert isinstance(parser.parse(generator.encode(packet)), SensorPacket), packet


def test_same_seed_gives_identical_data():
    a = SensorDataGenerator(get_scenario("tremor_like_oscillation"), seed=123)
    b = SensorDataGenerator(get_scenario("tremor_like_oscillation"), seed=123)
    c = SensorDataGenerator(get_scenario("tremor_like_oscillation"), seed=124)
    lines_a = [a.encode(a.next_sample().packet) for _ in range(200)]
    lines_b = [b.encode(b.next_sample().packet) for _ in range(200)]
    lines_c = [c.encode(c.next_sample().packet) for _ in range(200)]
    assert lines_a == lines_b
    assert lines_a != lines_c


def test_timestamps_and_sequence_are_nominal():
    generator = SensorDataGenerator(get_scenario("combined_exercise"))
    tracker = SequenceTracker()
    for _ in range(500):
        packet = parser.parse(generator.encode(generator.next_sample().packet))
        result = tracker.check(packet)
        assert result.status in (SequenceStatus.FIRST, SequenceStatus.OK)
        assert not result.timing_warning
    assert tracker.stats()["link_quality_pct"] == 100.0


def test_grip_lag_ground_truth():
    params = MotionParameters(grip_follows_wrist=True, grip_lag_s=0.15)
    model = MotionModel(params)
    # Grip force at time t equals the un-delayed grip trajectory at t - lag.
    for t in (0.5, 1.0, 1.7):
        assert model.truth(t).grip_force_n == pytest.approx(model.grip.evaluate(t - 0.15)[0])


def test_fault_injection_is_detected_by_protocol_layer():
    generator = SensorDataGenerator(get_scenario("faulty_link"), seed=3)
    tracker = SequenceTracker()
    corrupt = 0
    for _ in range(5000):
        for line in generator.next_lines():
            result = parser.parse(line)
            if isinstance(result, ParseError):
                corrupt += 1
            elif isinstance(result, SensorPacket):
                tracker.check(result)
    faults = generator.fault_counts
    stats = tracker.stats()
    assert faults["dropped"] > 0 and faults["corrupted"] > 0 and faults["duplicated"] > 0
    assert corrupt == faults["corrupted"]
    assert stats["duplicates"] == faults["duplicated"]
    # Every dropped or corrupted sample shows up as a lost sequence number
    # (except a fault on the very last sample, which has no successor).
    assert faults["dropped"] + faults["corrupted"] - stats["lost"] in (0, 1)


def test_startup_lines_are_log_and_hello():
    generator = SensorDataGenerator(get_scenario("rest_calibration"), seed=5)
    log, hello = generator.startup_lines()
    assert isinstance(parser.parse(log), LogLine)
    info = parser.parse(hello)
    assert isinstance(info, DeviceInfo) and info.extra["simulated"] is True


def test_customise_scenario_overrides_parameters():
    base = get_scenario("combined_exercise")
    custom = customise_scenario(base, speed=2.0, grip_intensity=0.3, tremor_enabled=True)
    assert custom.motion.speed == 2.0 and custom.motion.grip_intensity == 0.3
    assert custom.motion.tremor_enabled and not base.motion.tremor_enabled


def test_unknown_scenario_raises():
    with pytest.raises(ValueError):
        get_scenario("does_not_exist")


def test_list_scenarios_has_metadata():
    items = list_scenarios()
    assert {"key", "title", "description"} <= set(items[0])
    assert any(item["faults"] for item in items)


def test_simulated_source_streams_at_target_rate():
    async def run() -> int:
        source = SimulatedSource(get_scenario("combined_exercise"), seed=1)
        count = 0

        async def consume():
            nonlocal count
            async for raw in source.lines():
                if isinstance(parser.parse(raw.text), SensorPacket):
                    count += 1

        task = asyncio.create_task(consume())
        await asyncio.sleep(1.0)
        await source.stop()
        await asyncio.wait_for(task, timeout=2)
        return count

    count = asyncio.run(run())
    assert 85 <= count <= 115, f"expected about 100 samples in 1 s, got {count}"


# ---------------------------------------------------------------- Phase 2
def test_device_reset_injection_restarts_sequence():
    generator = SensorDataGenerator(get_scenario("device_reset"), seed=1)
    tracker = SequenceTracker()
    infos = 0
    for _ in range(int(32 * 100)):                    # 32 s, reset interval 15 s
        for line in generator.next_lines():
            result = parser.parse(line)
            if isinstance(result, SensorPacket):
                tracker.check(result)
            elif isinstance(result, DeviceInfo):
                infos += 1
    assert generator.fault_counts["resets"] == 2
    assert tracker.stats()["resets"] == 2 and infos == 2
    assert tracker.stats()["lost"] == 0


def test_motion_continues_across_device_reset():
    generator = SensorDataGenerator(get_scenario("device_reset"), seed=1)
    samples = [generator.next_sample() for _ in range(100)]
    assert samples[-1].time_s == pytest.approx(0.99)


def test_timing_jitter_produces_timing_warnings():
    generator = SensorDataGenerator(get_scenario("unstable_timing"), seed=2)
    tracker = SequenceTracker()
    for _ in range(2000):
        for line in generator.next_lines():
            tracker.check(parser.parse(line))
    stats = tracker.stats()
    assert stats["timing_warnings"] > 0 and stats["lost"] == 0 and stats["resets"] == 0


def test_noise_scale_zero_gives_noise_free_rest_signal():
    scenario = customise_scenario(get_scenario("rest_calibration"), noise_scale=0.0)
    generator = SensorDataGenerator(scenario, seed=4)
    packets = [generator.next_sample().packet for _ in range(50)]
    assert {p["accel_z"] for p in packets} == {9.807}
    assert {p["accel_x"] for p in packets} == {0.0}


def test_custom_amplitudes_are_respected():
    scenario = customise_scenario(get_scenario("flexion_extension_slow"),
                                  flexion_deg=20, extension_deg=10, noise_scale=0)
    model = MotionModel(scenario.motion)
    angles = [model.truth(i / 100).wrist_angle_deg for i in range(int(model.wrist.period * 100))]
    assert max(angles) == pytest.approx(20, abs=0.1) and min(angles) == pytest.approx(-10, abs=0.1)


@pytest.mark.parametrize("overrides", [{"flexion_deg": 120}, {"noise_scale": -1}, {"unknown": 1}])
def test_invalid_customisation_is_rejected(overrides):
    with pytest.raises(ValueError):
        customise_scenario(get_scenario("combined_exercise"), **overrides)


def test_ground_truth_is_attached_to_data_lines():
    generator = SensorDataGenerator(get_scenario("combined_exercise"), seed=1)
    for _ in range(100):
        pairs = generator.next_raw()
    line, truth = pairs[0]
    assert set(truth) == {"t", "wrist_angle_deg", "wrist_velocity_dps", "grip_force_n"}
    assert truth["t"] == pytest.approx(0.99)
