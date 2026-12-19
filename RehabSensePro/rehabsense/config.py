"""
Central configuration for RehabSense Pro.

All tunable engineering parameters live here so that no "magic numbers" are
scattered through the code. Values are grouped into small frozen dataclasses.

NOTE: Every numeric value in this file is an engineering/software parameter.
None of them is a clinical threshold.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
FRONTEND_DIR: Path = PROJECT_ROOT / "frontend"
# REHABSENSE_DATA_DIR may point somewhere else (the automated tests use a temporary folder
# so they never touch your recordings or database).
DATA_DIR: Path = Path(os.environ.get("REHABSENSE_DATA_DIR") or (PROJECT_ROOT / "data"))
RECORDINGS_DIR: Path = DATA_DIR / "recordings"
REPORTS_DIR: Path = DATA_DIR / "reports"
FONTS_DIR: Path = PROJECT_ROOT / "rehabsense" / "reports" / "fonts"
FIRMWARE_DIR: Path = PROJECT_ROOT / "firmware"
LOGS_DIR: Path = DATA_DIR / "logs"
LOG_FILE: Path = LOGS_DIR / "rehabsense.log"
DATABASE_PATH: Path = DATA_DIR / "rehabsense.db"

# --------------------------------------------------------------------------
# Application identity
# --------------------------------------------------------------------------
APP_NAME: str = "RehabSense Pro"
APP_VERSION: str = "1.1.0"
APP_PHASE: str = "Complete system (Phases 1-12)"

OPERATING_MODES: tuple[str, ...] = ("simulation", "hardware")
DEFAULT_MODE: str = "simulation"


@dataclass(frozen=True)
class SamplingConfig:
    """Sampling settings shared by the simulator and the ESP32 firmware."""

    sample_rate_hz: float = 100.0

    @property
    def sample_period_ms(self) -> float:
        return 1000.0 / self.sample_rate_hz

    @property
    def nyquist_hz(self) -> float:
        return self.sample_rate_hz / 2.0


@dataclass(frozen=True)
class SerialConfig:
    """USB serial link settings (hardware mode). See docs/PROTOCOL.md section 3."""

    baud_rate: int = 460800
    read_timeout_s: float = 0.1
    stall_timeout_s: float = 1.0          # no packet for this long -> "stalled"
    reconnect_interval_s: float = 2.0     # retry period after a disconnect
    reset_on_connect: bool = False        # pulse EN (via RTS) to restart the ESP32 when connecting
    queue_size: int = 5000                # lines buffered between the reader thread and asyncio
    probe_seconds: float = 3.0            # duration of the "test connection" probe


@dataclass(frozen=True)
class WifiConfig:
    """WiFi (TCP) link settings (hardware mode). See docs/PROTOCOL.md section 3b."""

    esp32_port: int = 3333                # "connect" mode: TCP server port on the ESP32
    esp32_hostname: str = "rehabsense.local"   # mDNS name announced by the firmware
    listen_host: str = "0.0.0.0"          # "listen" mode: PC accepts the ESP32 on all interfaces
    listen_port: int = 5005               # "listen" mode: TCP port on the PC (firewall rule!)
    connect_timeout_s: float = 3.0
    accept_timeout_s: float = 1.5         # listen mode: how long one accept() waits
    stall_reconnect_s: float = 3.0        # no bytes for this long -> drop and reconnect
    probe_wait_s: float = 10.0            # listen-mode test: wait this long for the ESP32


@dataclass(frozen=True)
class ProtocolConfig:
    """Packet validation and stream-integrity settings. See docs/PROTOCOL.md."""

    max_line_bytes: int = 512
    max_interpolated_gap: int = 5         # gaps <= this many samples may be interpolated
    timestamp_tolerance_ms: float = 5.0   # allowed deviation from the nominal sample period


@dataclass(frozen=True)
class SimulationConfig:
    """Simulation-mode defaults."""

    auto_start: bool = True                    # start streaming when the server starts
    default_scenario: str = "combined_exercise"


@dataclass(frozen=True)
class ProcessingConfig:
    """Signal-processing foundation settings."""

    lowpass_cutoff_hz: float = 15.0       # removes sensor noise, keeps wrist motion
    buffer_seconds: float = 10.0          # history kept for window analysis


@dataclass(frozen=True)
class SensorMountingConfig:
    """Maps sensor (board) axes to the anatomical wrist movement.

    Default mounting (docs/ARCHITECTURE.md): MPU6050 on the back of the hand,
    +x towards the fingertips, +y towards the thumb side, +z out of the back of
    the hand. Wrist flexion/extension is then a rotation about the board y axis
    and equals the accelerometer pitch angle. If the real board is mounted
    differently, change these two values instead of the firmware.
    """

    flexion_gyro_axis: str = "y"          # board gyro axis measuring flexion/extension rate
    flexion_sign: float = 1.0             # +1 or -1 so that flexion is positive


@dataclass(frozen=True)
class CalibrationConfig:
    """Calibration procedure settings (engineering values, not clinical)."""

    rest_duration_s: float = 3.0          # hold still this long
    max_grip_duration_s: float = 4.0      # squeeze as hard as comfortable within this window
    max_gyro_std_dps: float = 2.0         # more variation than this = "movement detected"
    max_accel_std_ms2: float = 0.25
    min_grip_span_pct: float = 5.0        # max grip must exceed rest by at least this (% ADC)


@dataclass(frozen=True)
class AnalysisConfig:
    """Windowed analysis settings. All values are signal-processing parameters,
    chosen for 100 Hz data; none of them is a clinical threshold."""

    complementary_time_constant_s: float = 0.5   # crossover 1/(2*pi*tau) ~ 0.32 Hz
    window_s: float = 10.0                 # live FFT / correlation window
    history_s: float = 30.0                # samples kept for live analysis
    update_interval_s: float = 1.0         # live analysis message period
    # Repetition detection (hysteresis around the neutral position)
    rep_start_deg: float = 10.0            # excursion starts when |angle| exceeds this
    rep_end_deg: float = 5.0               # ... and ends when |angle| falls below this
    rep_min_peak_deg: float = 15.0         # smaller excursions are ignored as noise/drift
    rep_min_duration_s: float = 0.3
    grip_start_pct: float = 15.0           # grip repetition hysteresis (% of grip scale)
    grip_end_pct: float = 8.0
    grip_min_peak_pct: float = 20.0
    hold_velocity_dps: float = 10.0        # |velocity| below this = holding still
    hold_min_duration_s: float = 0.3
    # Spectrum
    spectrum_segment: int = 512            # Welch segment length (5.12 s, 0.195 Hz resolution)
    oscillation_band_hz: tuple[float, float] = (3.0, 12.0)   # analysis band, NOT a diagnosis
    spectrum_max_hz: float = 20.0
    oscillation_min_peak_ratio: float = 10.0       # peak / band median, detection criterion
    oscillation_min_amplitude_deg: float = 0.25    # harmonics of fast voluntary movement reach ~0.12 deg (simulator)
    # Cross-correlation
    max_lag_s: float = 1.0
    correlation_min_sd: float = 1.0       # deg / %: less variation = "signal does not change"
    # SPARC smoothness (Balasubramanian et al. 2015 recommended parameters)
    sparc_cutoff_hz: float = 10.0
    sparc_amplitude_threshold: float = 0.05
    sparc_padding_level: int = 4


@dataclass(frozen=True)
class BroadcastConfig:
    """Live data push to the dashboard over WebSocket."""

    batch_interval_s: float = 0.04        # samples are sent in batches (~25 messages/s)
    status_interval_s: float = 1.0        # link/status message period
    max_batch_samples: int = 50
    client_queue_size: int = 100          # per-client message queue (~4 s of batches)
    heartbeat_interval_s: float = 5.0     # keep-alive message, also when idle
    allowed_rates_hz: tuple[float, ...] = (100, 50, 25, 10)   # display rates a client may choose


@dataclass(frozen=True)
class RecordingConfig:
    """Stream recording settings (data/recordings/*.jsonl)."""

    max_duration_s: float = 1800.0        # safety limit: 30 min (~36 MB at 100 Hz)


@dataclass(frozen=True)
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8000


@dataclass(frozen=True)
class AppConfig:
    sampling: SamplingConfig = field(default_factory=SamplingConfig)
    serial: SerialConfig = field(default_factory=SerialConfig)
    wifi: WifiConfig = field(default_factory=WifiConfig)
    protocol: ProtocolConfig = field(default_factory=ProtocolConfig)
    simulation: SimulationConfig = field(default_factory=SimulationConfig)
    processing: ProcessingConfig = field(default_factory=ProcessingConfig)
    mounting: SensorMountingConfig = field(default_factory=SensorMountingConfig)
    calibration: CalibrationConfig = field(default_factory=CalibrationConfig)
    analysis: AnalysisConfig = field(default_factory=AnalysisConfig)
    broadcast: BroadcastConfig = field(default_factory=BroadcastConfig)
    recording: RecordingConfig = field(default_factory=RecordingConfig)
    server: ServerConfig = field(default_factory=ServerConfig)


# Single shared configuration instance used across the application.
CONFIG = AppConfig()
