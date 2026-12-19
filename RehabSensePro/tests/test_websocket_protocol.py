"""Tests for the /ws/live client command protocol (Phase 3)."""

import time

import pytest
from fastapi.testclient import TestClient

from rehabsense.main import create_app


@pytest.fixture()
def client():
    with TestClient(create_app()) as test_client:
        yield test_client


def receive_until(ws, predicate, limit=400):
    for _ in range(limit):
        message = ws.receive_json()
        if predicate(message):
            return message
    raise AssertionError("expected message not received")


def test_hello_is_first_message(client):
    with client.websocket_connect("/ws/live") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello" and hello["version"] == 1
        assert hello["rates_hz"] == [100, 50, 25, 10]
        assert hello["seq"] == 1


def test_json_ping_returns_client_time(client):
    with client.websocket_connect("/ws/live") as ws:
        ws.send_json({"cmd": "ping", "id": 5, "client_time": 1234.5, "last_rtt_ms": 3.2})
        pong = receive_until(ws, lambda m: m["type"] == "pong")
        assert pong["id"] == 5 and pong["client_time"] == 1234.5
        connections = client.get("/api/connections").json()
        assert connections["clients"] == 1
        assert connections["connections"][0]["last_rtt_ms"] == 3.2


def test_set_rate_reduces_samples(client):
    with client.websocket_connect("/ws/live") as ws:
        ws.send_json({"cmd": "set_rate", "hz": 25})
        ack = receive_until(ws, lambda m: m["type"] == "ack")
        assert ack["rate_hz"] == 25
        collected = []
        while len(collected) < 30:
            message = receive_until(ws, lambda m: m["type"] == "samples")
            collected.extend(message["samples"])
        steps = [round(b["t"] - a["t"], 2) for a, b in zip(collected, collected[1:])]
        assert steps.count(0.04) >= len(steps) - 2       # 25 Hz = every 4th sample


def test_invalid_commands_return_errors(client):
    with client.websocket_connect("/ws/live") as ws:
        ws.send_text("not json")
        assert receive_until(ws, lambda m: m["type"] == "error")
        ws.send_json({"cmd": "set_rate", "hz": 33})
        assert "hz must be one of" in receive_until(ws, lambda m: m["type"] == "error")["message"]
        ws.send_json({"cmd": "subscribe", "channels": ["video"]})
        assert receive_until(ws, lambda m: m["type"] == "error")["cmd"] == "subscribe"
        ws.send_json({"cmd": "explode"})
        assert "unknown command" in receive_until(ws, lambda m: m["type"] == "error")["message"]


def test_subscribe_to_status_only(client):
    with client.websocket_connect("/ws/live") as ws:
        ws.send_json({"cmd": "subscribe", "channels": ["status"]})
        receive_until(ws, lambda m: m["type"] == "ack")
        time.sleep(0.3)
        types = {ws.receive_json()["type"] for _ in range(3)}
        assert "samples" not in types


def test_get_status_and_sequence_has_no_gaps(client):
    with client.websocket_connect("/ws/live") as ws:
        ws.send_json({"cmd": "get_status"})
        seqs = []
        for _ in range(60):
            seqs.append(ws.receive_json()["seq"])
        assert seqs == list(range(seqs[0], seqs[0] + 60))


def test_samples_carry_server_latency(client):
    with client.websocket_connect("/ws/live") as ws:
        message = receive_until(ws, lambda m: m["type"] == "samples")
        assert 0 <= message["latency_ms"]["newest"] <= message["latency_ms"]["oldest"] < 1000
        status = client.get("/api/acquisition/status").json()
        assert status["pipeline_latency_ms"] is not None


def test_plain_text_ping_still_supported(client):
    with client.websocket_connect("/ws/live") as ws:
        ws.send_text("ping")
        assert receive_until(ws, lambda m: m["type"] == "pong")
