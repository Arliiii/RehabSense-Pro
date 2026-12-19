"""Pydantic request models for the REST API (validated automatically by FastAPI)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class StartAcquisitionRequest(BaseModel):
    mode: Literal["simulation", "replay", "hardware"] = "simulation"

    # --- Simulation options (mode = "simulation") ---
    scenario: str | None = Field(default=None, description="Scenario key, see /api/simulation/scenarios")
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    speed: float | None = Field(default=None, ge=0.2, le=3.0, description="Movement speed factor")
    grip_intensity: float | None = Field(default=None, ge=0.0, le=1.0)
    flexion_deg: float | None = Field(default=None, ge=0.0, le=80.0)
    extension_deg: float | None = Field(default=None, ge=0.0, le=70.0)
    hold_time_s: float | None = Field(default=None, ge=0.0, le=5.0)
    rest_time_s: float | None = Field(default=None, ge=0.0, le=10.0)
    noise_scale: float | None = Field(default=None, ge=0.0, le=5.0, description="0 = noise-free")
    tremor_enabled: bool | None = None
    tremor_frequency_hz: float | None = Field(default=None, ge=1.0, le=20.0)
    tremor_amplitude_deg: float | None = Field(default=None, ge=0.0, le=10.0)

    # --- Replay options (mode = "replay") ---
    recording_id: str | None = None
    replay_speed: float = Field(default=1.0, ge=0.25, le=8.0)
    loop: bool = False

    # --- Hardware options (mode = "hardware", Phase 11) ---
    port: str | None = Field(default=None, max_length=200,
                             description="COM port (e.g. COM3) or pyserial URL (socket://127.0.0.1:7777)")
    baud_rate: int | None = Field(default=None, ge=9600, le=3000000)
    reset_on_connect: bool | None = None
    transport: Literal["serial", "wifi"] = Field(default="serial", description="USB serial or WiFi (TCP)")
    wifi_mode: Literal["connect", "listen"] = Field(
        default="connect", description="connect: PC connects to the ESP32; listen: ESP32 connects to the PC")
    host: str | None = Field(default=None, max_length=253,
                             description="WiFi connect mode: ESP32 IP address or rehabsense.local")
    tcp_port: int | None = Field(default=None, ge=1, le=65535)

    def simulation_overrides(self) -> dict:
        keys = ("speed", "grip_intensity", "flexion_deg", "extension_deg", "hold_time_s",
                "rest_time_s", "noise_scale", "tremor_enabled", "tremor_frequency_hz",
                "tremor_amplitude_deg")
        return {key: getattr(self, key) for key in keys if getattr(self, key) is not None}


class StartRecordingRequest(BaseModel):
    label: str | None = Field(default=None, max_length=60,
                              description="Optional label; letters, digits, '_' and '-' are kept")


class GenerateDatasetRequest(BaseModel):
    scenario: str = "combined_exercise"
    seconds: float = Field(default=60.0, gt=0, le=600)
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    label: str | None = Field(default=None, max_length=60)


class CalibrationRequest(BaseModel):
    kind: Literal["rest", "max_grip"] = "rest"
    duration_s: float | None = Field(default=None, ge=1.0, le=15.0)


class ProbeRequest(BaseModel):
    port: str = Field(default="", max_length=200)
    baud_rate: int | None = Field(default=None, ge=9600, le=3000000)
    seconds: float | None = Field(default=None, ge=0.5, le=10.0)
    reset_on_connect: bool = False
    transport: Literal["serial", "wifi"] = "serial"
    wifi_mode: Literal["connect", "listen"] = "connect"
    host: str | None = Field(default=None, max_length=253)
    tcp_port: int | None = Field(default=None, ge=1, le=65535)


class SubjectCreate(BaseModel):
    code: str = Field(min_length=1, max_length=20, description="Pseudonymous code, e.g. S001")
    display_name: str = Field(default="", max_length=80)
    notes: str = Field(default="", max_length=500)


class SubjectUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=500)


class SessionStart(BaseModel):
    subject_code: str = Field(min_length=1, max_length=20)
    exercise: str = Field(default="Combined wrist + grip", max_length=60)
    notes: str = Field(default="", max_length=1000)


class AnalyseRecordingRequest(BaseModel):
    recording_id: str = Field(min_length=1, max_length=200)
    subject_code: str | None = Field(default=None, max_length=20)
    exercise: str = Field(default="Combined wrist + grip", max_length=60)
    notes: str = Field(default="", max_length=1000)
