"""End-to-end tests for recording, replay and dataset endpoints."""

import time

import pytest
from fastapi.testclient import TestClient

from rehabsense.main import create_app
from rehabsense.storage.recordings import RecordingStore


@pytest.fixture()
def client(tmp_path):
    with TestClient(create_app()) as test_client:
        # Use a temporary folder so tests never touch data\recordings.
        test_client.app.state.acquisition.recordings = RecordingStore(tmp_path)
        yield test_client


def wait_for(predicate, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_record_live_stream(client):
    started = client.post("/api/recordings/start", json={"label": "api test"}).json()
    assert started["active"] and started["id"].endswith("_api_test")
    assert client.post("/api/recordings/start", json={}).status_code == 409   # already recording
    time.sleep(1.0)
    stopped = client.post("/api/recordings/stop").json()
    assert stopped["active"] is False
    info = client.get(f"/api/recordings/{started['id']}").json()
    assert info["complete"] and info["entries"] >= 80 and info["is_simulated"] and info["has_truth"]
    assert client.post("/api/recordings/stop").status_code == 409             # nothing to stop


def test_recording_requires_running_source(client):
    client.post("/api/acquisition/stop")
    assert client.post("/api/recordings/start", json={}).status_code == 409


def test_stopping_acquisition_closes_recording(client):
    rec_id = client.post("/api/recordings/start", json={}).json()["id"]
    time.sleep(0.3)
    client.post("/api/acquisition/stop")
    info = client.get(f"/api/recordings/{rec_id}").json()
    assert info["complete"] and info["end_reason"] == "acquisition_stopped"


def test_generate_replay_download_delete(client):
    info = client.post("/api/recordings/generate",
                       json={"scenario": "combined_exercise", "seconds": 2, "seed": 3}).json()
    rec_id = info["id"]
    assert info["duration_s"] == pytest.approx(1.99) and info["has_truth"]
    assert [r["id"] for r in client.get("/api/recordings").json()] == [rec_id]

    status = client.post("/api/acquisition/start",
                         json={"mode": "replay", "recording_id": rec_id, "replay_speed": 8}).json()
    assert status["mode"] == "replay" and status["is_simulated"]
    assert client.delete(f"/api/recordings/{rec_id}").status_code == 409       # in use

    assert wait_for(lambda: client.get("/api/acquisition/status").json()["link_state"] == "finished")
    final = client.get("/api/acquisition/status").json()
    assert final["sequence"]["accepted"] == 200 and final["source"]["progress_pct"] == 100.0

    download = client.get(f"/api/recordings/{rec_id}/download")
    assert download.status_code == 200 and download.text.startswith('{"type":"header"')
    assert rec_id in download.headers["content-disposition"]

    assert client.delete(f"/api/recordings/{rec_id}").json() == {"deleted": rec_id}
    assert client.get(f"/api/recordings/{rec_id}").status_code == 404


def test_replay_errors(client):
    assert client.post("/api/acquisition/start", json={"mode": "replay"}).status_code == 400
    missing = client.post("/api/acquisition/start",
                          json={"mode": "replay", "recording_id": "20990101_000000_none"})
    assert missing.status_code == 404
    assert client.get("/api/recordings/..%2Fsecret").status_code == 404
    assert client.post("/api/recordings/generate", json={"seconds": 9999}).status_code == 422
    assert client.post("/api/recordings/generate", json={"scenario": "nope"}).status_code == 400


def test_custom_simulation_parameters(client):
    status = client.post("/api/acquisition/start", json={
        "scenario": "flexion_extension_slow", "flexion_deg": 30, "extension_deg": 20,
        "hold_time_s": 1.0, "noise_scale": 0.5}).json()
    assert status["running"]
    assert client.post("/api/acquisition/start", json={"flexion_deg": 95}).status_code == 422
    params = client.get("/api/simulation/parameters").json()
    assert params["flexion_deg"] == {"min": 0.0, "max": 80.0}


def test_config_endpoint(client):
    body = client.get("/api/config").json()
    assert body["config"]["sampling"]["sample_rate_hz"] == 100.0
    assert body["config"]["recording"]["max_duration_s"] > 0
    assert body["paths"]["log_file"].endswith("rehabsense.log")
