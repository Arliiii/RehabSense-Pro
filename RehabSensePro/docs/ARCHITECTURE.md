# RehabSense Pro — Software Architecture

## 1. Layers

```
Sources ──RawLine──▶ Protocol ──SensorPacket──▶ Processing ──ProcessedSample──▶ Core ──▶ API ──▶ Dashboard
(simulation,         (parse, validate,          (calibration, filters,          (acquisition,  (REST,   (HTML/CSS/JS,
 replay,              sequence & time check)     complementary filter)            sessions,      WS)      12 pages,
 ESP32 USB/WiFi)                                        │                        broadcaster)            3D hand)
                                                        ▼                            │
                                               Analysis (ROM, reps, SPARC,           ▼
                                               holds, spectrum, correlation)  Storage (recordings .jsonl,
                                                                              SQLite) ─▶ Reports (PDF)
```

| Package | Responsibility | Depends on |
|---|---|---|
| `rehabsense.sources` | Produce raw text lines. `SensorSource` is the only interface. | `models`, `config`, `protocol.schema` |
| `rehabsense.protocol` | Parse/validate lines, sequence and timestamp integrity | `models`, `config` |
| `rehabsense.processing` | Calibration, filters, complementary filter, per-sample pipeline; no I/O | `models`, `config`, `protocol` |
| `rehabsense.analysis` | ROM, repetitions, SPARC, holds, spectrum, cross-correlation; live engine and offline analysis | `processing`, `protocol`, `config` |
| `rehabsense.storage` | Recording files (`.jsonl`), SQLite database (subjects, sessions) | `models`, `config` |
| `rehabsense.reports` | PDF session report (fpdf2, embedded DejaVu fonts) | `config` |
| `rehabsense.core` | Wire source → protocol → processing → analysis → WebSocket, recorder, sessions | all of the above |
| `rehabsense.api` | FastAPI REST + WebSocket endpoints | `core`, `sources`, `storage`, `reports` |
| `frontend/` | Static dashboard (ES modules, no build step; vendored Chart.js and three.js) | REST + WebSocket only |
| `firmware/` | ESP32 Arduino sketch (protocol v1 sender) | `docs/PROTOCOL.md` |

## 2. Key design rules

1. Simulation and hardware sources both emit **JSON text lines** that pass through the
   same `PacketParser`. Processing never knows where data came from.
2. Processing code is pure (no FastAPI, no serial, no database) and unit-tested.
3. The device timestamp is the time base for DSP; host time is used for statistics only.
4. The simulator knows the ground truth (true angle, grip lag, oscillation frequency),
   which is used to validate the algorithms numerically.
5. Simulated data is labelled everywhere (dashboard banner and badge, `is_simulated`
   in every status message; `sessions.is_simulated` in the database and a SIMULATED DATA banner in the PDF).
6. All parameters live in `rehabsense/config.py`. None of them is a clinical threshold.
7. Windows first: CRLF/ASCII batch files, explicit UTF-8 file encoding, ASCII console
   output, catch-up scheduling instead of 10 ms sleeps (Windows timer ≈ 15.6 ms).

## 3. Data flow (Phase 1)

```
SimulatedSource ─ JSON line ─▶ PacketParser ─▶ SequenceTracker ─▶ ProcessingPipeline
   (100 Hz, seed,               (9 rules,        (gap, duplicate,    (Butterworth LP 15 Hz,
    fault injection)             NaN reject)      reset, jitter)      tilt, |a|, |w|, FSR %)
                                                                          │
AcquisitionManager ── every 40 ms ── {"type":"samples"} ──▶ Broadcaster ──▶ /ws/live ──▶ dashboard plots
                   └─ every 1 s  ── {"type":"status"}  ──▶ (rate, link quality, errors)
```

## 4. Recording and replay (Phase 2)

```
any source ──RawLine(text, host_time, truth)──▶ AcquisitionManager ──▶ PacketParser ...
                                                     │ (if recording)
                                                     ▼
                                   data\recordings\<id>.jsonl  (docs/RECORDING_FORMAT.md)
                                                     │
                     ReplaySource ◀──────────────────┘   (same parser + pipeline as live data)
```

- Raw lines are recorded (including corrupted and log lines), never processed values,
  so improved algorithms can re-analyse old recordings.
- The simulator attaches ground truth to every data line; it is stored in the recording
  and used for numerical validation of the algorithms in Phases 5–8.
- `generate_dataset()` writes simulator datasets offline (60 s in well under a second).
- Replay is paced by the recorded arrival time (0.25×–8×), optionally looped; each loop
  appears as a device reset (new segment).

## 5. Real-time communication (Phase 3)

```
AcquisitionManager ──broadcast(msg)──▶ Broadcaster ──▶ client A queue ─▶ sender task ─▶ WebSocket A
                                        │ channel filter  client B queue ─▶ sender task ─▶ WebSocket B
                                        │ per-client decimation (100/50/25/10 Hz)
                                        └ heartbeat every 5 s
```

- One bounded queue and one sender task per client: a slow or frozen client loses its
  own oldest messages and never blocks acquisition or other clients.
- Per-client sequence numbers make message loss visible in the dashboard.
- Latency is measured in two parts: server pipeline latency (`latency_ms`) and network
  round-trip time (ping/pong). Full specification: `docs/WEBSOCKET_API.md`.

## 6. Analysis, sessions and hardware (Phases 4–12)

```
ProcessedSample ─▶ LiveAnalysisEngine (30 s history) ── every 1 s ── {"type":"analysis"} ─▶ dashboard pages
              └──▶ RepetitionCounter ── {"type":"events","kind":"repetition"} ─▶ event log, 3D hand

Session start ─▶ recording (.jsonl, calibration in header)
Session stop  ─▶ offline analysis of the recording (same algorithms) ─▶ SQLite ─▶ history, trend, PDF
```

- Methods and parameters: `docs/ANALYSIS_METHODS.md`. Ground-truth results: `docs/VALIDATION.md`.
- Hardware mode: `SerialSource` reads the COM port in a background thread (pyserial),
  hands lines to asyncio with `call_soon_threadsafe`, reconnects every 2 s and keeps
  DTR/RTS released so that opening the port does not reset the ESP32. pyserial URLs
  (`socket://`, `loop://`) are accepted, which is how `tools/fake_esp32.py` and the
  tests exercise the full hardware path without a board.
- WiFi (v1.1): `WifiSource` (`sources/wifi_source.py`) reuses the SerialSource reader
  thread with a TCP socket adapter. Default: the PC connects to the ESP32's TCP server
  (port 3333, no firewall rule); alternative: the PC listens on 5005 and the ESP32
  connects. No data for 3 s → reconnect. Same lines, same parser (`docs/PROTOCOL.md` §3b).
- A device whose hello message says `"simulated": true` (the fake ESP32) keeps all data
  labelled SIMULATED.

## 7. Measurement limitations

- One MPU6050 measures the orientation of the hand segment, not the wrist joint angle.
  ROM is valid only with a defined sensor mounting position and a fixed forearm.
- Rotation about the gravity axis (yaw) is gyro-only and drifts (no magnetometer).
- Accelerometer tilt is disturbed by linear acceleration during fast movement
  (the complementary filter reduces this; it does not remove it).
- FSR406 values are relative pressure unless calibrated against known forces.
- FFT reports oscillation frequency components, not neurological diagnoses.
- Cross-correlation estimates a temporal relationship between signals, not a
  clinically validated coordination score.

## 8. Simulator model

Sensor on the back of the hand, forearm fixed palm-down; `+x` fingertips, `+y` thumb
side, `+z` out of the dorsum. Flexion (+) / extension (−) is rotation about `y`.

- Wrist angle: periodic minimum-jerk segments `s(τ) = 10τ³ − 15τ⁴ + 6τ⁵`.
- Accelerometer: `a_x = −g·sin θ − r·ω²`, `a_y = 0`, `a_z = g·cos θ − r·α` (+ noise).
- Gyroscope: `gyro_y = dθ/dt` (+ constant random bias + noise).
- Optional tremor-like term `A·sin(2πft)` added to θ.
- FSR: saturating divider response `ADC = rest + span·F / (F + F½)` (+ noise).
- Fault injection: dropped, truncated (corrupted) and duplicated lines, device timestamp
  jitter, simulated device reboot (sequence and clock restart, boot lines re-sent).
- Noise level scaling (`noise_scale`, 0 = noise-free for exact algorithm tests).

## 9. Development phases

1. Project setup and architecture — **Windows foundation incl. simulator, processing
   foundation and WebSocket streaming (delivered)**
2. Python backend and sensor simulator — **recording, replay, offline datasets with
   ground truth, configurable movement, reset/jitter faults, log file (delivered)**
3. Real-time communication using WebSockets — **per-client queues, backpressure,
   display-rate control, heartbeat, latency/RTT measurement, connection monitor (delivered)**
4. Professional frontend dashboard — **12 pages, sidebar navigation (delivered, v1.0)**
5. Sensor visualization and data processing — **calibration, complementary filter (delivered)**
6. ROM, repetition counting and movement stability — **(delivered)**
7. FFT and tremor-like oscillation analysis — **Welch PSD, 3–12 Hz band (delivered)**
8. Cross-correlation and coordination analysis — **(delivered)**
9. 3D hand visualization — **three.js, driven by the measured angles (delivered)**
10. Database, session history and PDF reports — **SQLite, trends, fpdf2 (delivered)**
11. ESP32 hardware integration — **serial source, port probe, firmware, fake ESP32
    (delivered; not yet tested with a real board)**
12. Testing and final improvements — **analysis, hardware-path and session tests,
    validation tool (delivered)**
