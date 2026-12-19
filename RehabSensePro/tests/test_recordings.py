"""Tests for recording files, the recording store, ReplaySource and dataset generation."""

import asyncio
import json

import pytest

from rehabsense.models import SensorPacket
from rehabsense.processing.pipeline import ProcessingPipeline
from rehabsense.protocol.parser import PacketParser
from rehabsense.protocol.sequence import SequenceStatus, SequenceTracker
from rehabsense.sources.base import SourceState
from rehabsense.sources.dataset import generate_dataset
from rehabsense.sources.generator import SensorDataGenerator
from rehabsense.sources.replay import ReplaySource
from rehabsense.sources.scenarios import get_scenario
from rehabsense.storage.recordings import RecordingError, RecordingStore, sanitise_label


@pytest.fixture()
def store(tmp_path):
    return RecordingStore(tmp_path / "recordings")


def test_sanitise_label_is_windows_safe():
    assert sanitise_label("Test kayıt 1") == "Test_kay_t_1"
    assert sanitise_label('a<b>:c"/d\\e|f?g*') == "a_b_c_d_e_f_g"
    assert sanitise_label("") == ""
    assert len(sanitise_label("x" * 100)) == 40


def test_writer_creates_header_entries_and_footer(store):
    writer = store.create_writer({"name": "simulation", "is_simulated": True, "scenario": "rest"},
                                 sample_rate_hz=100.0, protocol_version=1, app_version="test",
                                 label="unit")
    writer.write("boot text", 0.0)
    writer.write('{"a":1}', 0.01, {"t": 0.0, "wrist_angle_deg": 1.0})
    writer.close("stopped_by_user")

    lines = writer.path.read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["type"] == "header"
    assert json.loads(lines[-1])["type"] == "footer"
    info = store.get(writer.id)
    assert info.entries == 2 and info.complete and info.has_truth
    assert info.is_simulated and info.scenario == "rest" and info.end_reason == "stopped_by_user"
    assert writer.id.endswith("_simulation_rest_unit")


def test_incomplete_recording_is_still_readable(store):
    writer = store.create_writer({"name": "simulation"}, sample_rate_hz=100.0,
                                 protocol_version=1, app_version="test")
    for i in range(10):
        writer.write(f"line {i}", i / 100)
    writer.flush()
    writer._file.write('{"t": 0.2, "line": "half-writ')   # simulate a crash mid-line
    writer._file.flush()
    info = store.get(writer.id)
    assert not info.complete and info.entries == 10 and info.duration_s == pytest.approx(0.09)
    writer._file.close()


@pytest.mark.parametrize("bad_id", ["../secret", "..\\\\windows", "a/b", "", "x" * 200, "C:evil"])
def test_invalid_ids_are_rejected(store, bad_id):
    with pytest.raises(RecordingError):
        store.path_for(bad_id)


def test_list_get_delete(store):
    info = generate_dataset(store, get_scenario("rest_calibration"), seconds=1, seed=1)
    assert [r.id for r in store.list()] == [info.id]
    store.delete(info.id)
    assert store.list() == []
    with pytest.raises(RecordingError):
        store.get(info.id)


def test_non_recording_files_are_ignored(store):
    (store.directory / "notes.jsonl").write_text('{"hello": 1}\n', encoding="utf-8")
    assert store.list() == []


def test_generated_dataset_matches_live_generator(store):
    info = generate_dataset(store, get_scenario("combined_exercise"), seconds=5, seed=11)
    assert info.entries == 2 + 500 and info.has_truth and info.complete
    reference = SensorDataGenerator(get_scenario("combined_exercise"), seed=11)
    expected = [reference.encode(reference.next_sample().packet) for _ in range(500)]
    recorded = [e["line"] for e in store.iter_entries(info.id)][2:]
    assert recorded == expected


def test_dataset_rejects_bad_duration(store):
    with pytest.raises(ValueError):
        generate_dataset(store, get_scenario("rest_calibration"), seconds=0)


def _replay(store, info, speed=8.0, loop=False, timeout=10.0, stop_after=None):
    async def run():
        source = ReplaySource(store, info, speed=speed, loop=loop)
        lines = []

        async def consume():
            async for raw in source.lines():
                lines.append(raw)
                if stop_after and len(lines) >= stop_after:
                    await source.stop()

        await asyncio.wait_for(consume(), timeout=timeout)
        return source, lines

    return asyncio.run(run())


def test_replay_reproduces_processing_exactly(store):
    info = generate_dataset(store, get_scenario("tremor_like_oscillation"), seconds=3, seed=5)
    source, lines = _replay(store, info, speed=8.0)
    assert source.state is SourceState.FINISHED and source.progress_pct == 100.0
    assert source.is_simulated

    def process(texts):
        parser, tracker, pipeline = PacketParser(), SequenceTracker(), ProcessingPipeline()
        out = []
        for text in texts:
            packet = parser.parse(text)
            if isinstance(packet, SensorPacket):
                out.append(pipeline.process(packet, tracker.check(packet)).to_dict())
        return out

    direct = [e["line"] for e in store.iter_entries(info.id)]
    assert process([raw.text for raw in lines]) == process(direct)
    assert lines[5].truth is not None


def test_replay_speed_controls_duration(store):
    info = generate_dataset(store, get_scenario("rest_calibration"), seconds=2, seed=1)

    async def timed(speed):
        loop = asyncio.get_running_loop()
        start = loop.time()
        source = ReplaySource(store, info, speed=speed)
        async for _ in source.lines():
            pass
        return loop.time() - start

    fast = asyncio.run(timed(4.0))
    assert 0.35 <= fast <= 1.2, fast   # 2 s of data at 4x = 0.5 s


def test_replay_loop_restarts_as_new_segment(store):
    info = generate_dataset(store, get_scenario("rest_calibration"), seconds=1, seed=1)
    source, lines = _replay(store, info, speed=8.0, loop=True, stop_after=info.entries * 2 + 10)
    assert source.loops_completed >= 2
    tracker, parser = SequenceTracker(), PacketParser()
    statuses = [tracker.check(p).status for p in (parser.parse(r.text) for r in lines)
                if isinstance(p, SensorPacket)]
    assert SequenceStatus.RESET in statuses


def test_replay_of_missing_recording_fails(store):
    with pytest.raises(RecordingError):
        store.get("20990101_000000_missing")
