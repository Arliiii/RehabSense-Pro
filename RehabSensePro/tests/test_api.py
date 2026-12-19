"""API smoke tests: the server starts, the API answers and the dashboard is served."""

from fastapi.testclient import TestClient

from rehabsense.main import app

client = TestClient(app)


def test_health_endpoint():
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app"] == "RehabSense Pro"


def test_info_endpoint_reports_configuration():
    body = client.get("/api/info").json()
    assert body["default_mode"] == "simulation"
    assert body["operating_modes"] == ["simulation", "hardware"]
    assert body["sample_rate_hz"] == 100.0
    assert body["serial_baud_rate"] == 460800
    assert "numpy" in body["runtime"]


def test_protocol_endpoint_lists_all_fields():
    body = client.get("/api/protocol").json()
    names = [field["name"] for field in body["fields"]]
    assert names == ["timestamp_ms", "sequence", "accel_x", "accel_y", "accel_z",
                     "gyro_x", "gyro_y", "gyro_z", "fsr_raw"]


def test_dashboard_is_served():
    response = client.get("/")
    assert response.status_code == 200
    assert "RehabSense Pro" in response.text
