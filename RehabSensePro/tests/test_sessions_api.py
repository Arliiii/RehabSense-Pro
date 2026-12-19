"""End-to-end tests for subjects, measurement sessions, history and PDF reports (Phase 10)."""

import time
import uuid

import pytest
from fastapi.testclient import TestClient

from rehabsense.main import create_app
from rehabsense.storage.database import Database, DatabaseError


def code() -> str:
    return "T" + uuid.uuid4().hex[:6].upper()


@pytest.fixture()
def client():
    with TestClient(create_app()) as test_client:
        yield test_client


# ------------------------------------------------------------ database
def test_database_subjects_and_sessions(tmp_path):
    db = Database(tmp_path / "test.db")
    subject = db.create_subject("S001", "Test", "note")
    assert subject["code"] == "S001" and subject["session_count"] == 0
    with pytest.raises(DatabaseError):
        db.create_subject("S001")                       # duplicate code
    with pytest.raises(DatabaseError):
        db.create_subject("bad code with spaces!")
    assert db.get_or_create_subject("S001")["id"] == subject["id"]

    session = db.create_session(subject_id=subject["id"], exercise="Flexion", notes="",
                                status="recording", started_at="2026-01-01T10:00:00",
                                source="simulation", is_simulated=True, scenario="combined_exercise",
                                recording_id="rec1")
    db.update_session(session["id"], status="completed", duration_s=12.5,
                      summary={"max_flexion_deg": 40.0}, metrics={"rom": {}})
    loaded = db.get_session(session["id"], include_metrics=True)
    assert loaded["status"] == "completed" and loaded["summary"]["max_flexion_deg"] == 40.0
    assert loaded["metrics"] == {"rom": {}}
    assert len(db.subject_trend(subject["id"])) == 1

    other = db.create_session(subject_id=subject["id"], exercise="x", notes="", status="recording",
                              started_at="2026-01-02T10:00:00", source="simulation",
                              is_simulated=True, scenario=None, recording_id="rec2")
    assert db.mark_interrupted() == 1
    interrupted = db.get_session(other["id"])
    assert interrupted["status"] == "failed" and "server stopped" in interrupted["error"]

    db.delete_session(session["id"])
    with pytest.raises(DatabaseError):
        db.get_session(session["id"])


# ------------------------------------------------------------ subjects API
def test_subject_crud(client):
    c = code()
    created = client.post("/api/subjects", json={"code": c, "display_name": "Demo"})
    assert created.status_code == 200, created.text
    sid = created.json()["id"]
    assert client.post("/api/subjects", json={"code": c}).status_code in (400, 409)
    updated = client.patch(f"/api/subjects/{sid}", json={"notes": "left hand"}).json()
    assert updated["notes"] == "left hand"
    assert any(s["code"] == c for s in client.get("/api/subjects").json())
    assert client.delete(f"/api/subjects/{sid}").status_code == 200
    assert client.get(f"/api/subjects/{sid}").status_code == 404


# ------------------------------------------------------------ sessions API
def test_session_lifecycle_and_pdf(client):
    assert client.post("/api/sessions/stop").status_code == 409        # nothing running
    c = code()
    started = client.post("/api/sessions/start", json={"subject_code": c, "exercise": "Combined wrist + grip"})
    assert started.status_code == 200, started.text
    session_id = started.json()["session_id"]
    assert client.get("/api/sessions/active").json()["active"] is True
    assert client.post("/api/sessions/start", json={"subject_code": c}).status_code == 409
    assert client.post("/api/analysis/reset").status_code == 409
    assert client.delete(f"/api/sessions/{session_id}").status_code == 409
    time.sleep(6.0)
    stopped = client.post("/api/sessions/stop")
    assert stopped.status_code == 200, stopped.text
    session = stopped.json()
    assert session["status"] == "completed", session
    assert session["is_simulated"] is True
    assert session["summary"]["duration_s"] > 4

    full = client.get(f"/api/sessions/{session_id}").json()
    assert "rom" in full["metrics"] and "repetitions" in full["metrics"]

    pdf = client.get(f"/api/sessions/{session_id}/report.pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF") and len(pdf.content) > 10_000

    subject_id = full["subject_id"]
    trend = client.get(f"/api/subjects/{subject_id}/trend").json()
    assert len(trend["sessions"]) == 1

    again = client.post(f"/api/sessions/{session_id}/reanalyse")
    assert again.status_code == 200 and again.json()["status"] == "completed"
    assert client.delete(f"/api/sessions/{session_id}").status_code == 200
    assert client.get(f"/api/sessions/{session_id}").status_code == 404


def test_analyse_generated_recording(client):
    rec = client.post("/api/recordings/generate",
                      json={"scenario": "tremor_like_oscillation", "seconds": 30, "seed": 11}).json()
    result = client.post("/api/sessions/analyse", json={"recording_id": rec["id"], "subject_code": code()})
    assert result.status_code == 200, result.text
    session = result.json()
    assert session["status"] == "completed"
    metrics = client.get(f"/api/sessions/{session['id']}").json()["metrics"]
    assert metrics["spectrum"]["band"]["distinct_peak"] is True
    assert metrics["validation"]["angle_rmse_deg"] < 3.0
    missing = client.post("/api/sessions/analyse", json={"recording_id": "does_not_exist"})
    assert missing.status_code == 404


def test_pdf_requires_completed_session(client):
    assert client.get("/api/sessions/999999/report.pdf").status_code == 404


def test_analysis_and_calibration_endpoints(client):
    settings = client.get("/api/analysis/settings").json()
    assert settings["analysis"]["window_s"] == 10.0
    # A resting hand is needed for the rest calibration.
    assert client.post("/api/acquisition/start",
                       json={"mode": "simulation", "scenario": "rest_calibration", "seed": 1}).status_code == 200
    time.sleep(1.5)
    snapshot = client.get("/api/analysis").json()
    assert "rom" in snapshot and "repetitions" in snapshot
    assert client.get("/api/calibration").json()["rest_calibrated"] is False
    start = client.post("/api/calibration/start", json={"kind": "rest", "duration_s": 1.0})
    assert start.status_code == 200, start.text
    deadline = time.time() + 6
    cal = {}
    while time.time() < deadline:
        cal = client.get("/api/calibration").json()
        if cal["in_progress"] is None:
            break
        time.sleep(0.2)
    assert cal["rest_calibrated"] is True, cal
    assert cal["source"] == "simulation"
    # Max-grip calibration fails when the sensor is not squeezed.
    client.post("/api/calibration/start", json={"kind": "max_grip", "duration_s": 1.0})
    deadline = time.time() + 6
    while time.time() < deadline:
        cal = client.get("/api/calibration").json()
        if cal["in_progress"] is None:
            break
        time.sleep(0.2)
    assert cal["grip_max_pct"] is None
    assert cal["message"]["ok"] is False and "weak" in cal["message"]["message"], cal
    reset = client.post("/api/calibration/reset")
    assert reset.status_code == 200
    assert client.get("/api/calibration").json()["rest_calibrated"] is False
