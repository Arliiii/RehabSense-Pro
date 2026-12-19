"""End-to-end tests: acquisition control API and the /ws/live WebSocket."""

import time

import pytest
from fastapi.testclient import TestClient

from rehabsense.main import create_app


@pytest.fixture()
def client():
    # "with" runs the application lifespan (start-up and shutdown),
    # which starts the simulation automatically.
    with TestClient(create_app()) as test_client:
        yield test_client


def receive_until(websocket, message_type: str, limit: int = 200) -> dict:
    for _ in range(limit):
        message = websocket.receive_json()
        if message["type"] == message_type:
            return message
    raise AssertionError(f"no '{message_type}' message received")


def test_simulation_auto_starts(client):
    time.sleep(0.5)
    status = client.get("/api/acquisition/status").json()
    assert status["running"] is True
    assert status["mode"] == "simulation"
    assert status["is_simulated"] is True
    assert status["sequence"]["accepted"] > 0


def test_websocket_streams_status_and_samples(client):
    with client.websocket_connect("/ws/live") as websocket:
        hello = websocket.receive_json()
        assert hello["type"] == "hello" and hello["protocol"] == "rehabsense-ws"
        status = websocket.receive_json()
        assert status["type"] == "status"
        samples = receive_until(websocket, "samples")["samples"]
        assert samples and {"t", "pitch_deg", "gyro_y", "fsr_pct"} <= set(samples[0])
        websocket.send_text("ping")
        receive_until(websocket, "pong")


def test_start_with_options_and_stop(client):
    response = client.post("/api/acquisition/start", json={
        "mode": "simulation", "scenario": "faulty_link", "seed": 9,
        "speed": 1.5, "grip_intensity": 0.4, "tremor_enabled": True})
    assert response.status_code == 200
    assert response.json()["source"]["scenario"] == "faulty_link"
    time.sleep(1.5)
    status = client.get("/api/acquisition/status").json()
    assert status["source"]["seed"] == 9
    assert status["sequence"]["accepted"] > 100

    stopped = client.post("/api/acquisition/stop").json()
    assert stopped["running"] is False and stopped["link_state"] == "stopped"


def test_invalid_requests_are_rejected(client):
    assert client.post("/api/acquisition/start",
                       json={"scenario": "nope"}).status_code == 400
    assert client.post("/api/acquisition/start",
                       json={"speed": 99}).status_code == 422
    hardware = client.post("/api/acquisition/start", json={"mode": "hardware"})
    assert hardware.status_code == 400
    assert "serial port" in hardware.json()["detail"]


def test_scenarios_endpoint(client):
    keys = [s["key"] for s in client.get("/api/simulation/scenarios").json()]
    assert "combined_exercise" in keys and "faulty_link" in keys


def test_api_docs_available(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200
