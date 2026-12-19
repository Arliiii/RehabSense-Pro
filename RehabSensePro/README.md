# RehabSense Pro — Intelligent Hand and Wrist Rehabilitation System

Wearable sensor-based rehabilitation monitoring and analysis platform
(ESP32 + MPU6050 + FSR406). University engineering project.

> **Disclaimer:** RehabSense Pro is an engineering assessment tool. It is not a
> clinically validated medical or diagnostic device. Simulated data is always
> labelled as simulated.

**Turkish installation guide:** [README_TR.md](README_TR.md)

## Status — v1.1.0, complete system (Phases 1–12) + WiFi link

| Area | Features |
|---|---|
| Acquisition | Simulator (9 scenarios, fault injection), replay of recordings, **ESP32 hardware mode over WiFi (TCP) or USB** (auto-reconnect, connection test) |
| Processing | Rest and max-grip calibration, gyro bias removal, complementary filter, 15 Hz low-pass |
| Analysis | ROM, flexion/extension/grip repetitions, SPARC smoothness, hold stability, Welch spectrum with 3–12 Hz oscillation band, wrist–grip cross-correlation |
| Dashboard | 12 pages: overview, live signals, 3D hand, wrist & ROM, grip, spectrum, coordination, sessions & reports, history & trends, recordings, calibration, hardware, system |
| Sessions | Pseudonymous subjects, measurement sessions recorded and analysed automatically, SQLite history and trends, **PDF reports** |
| Hardware | `firmware/RehabSense_ESP32` Arduino sketch (WiFi server/client or USB), `tools\fake_esp32.py` to test hardware mode without a board, `wifi_firewall.bat` |
| Quality | 188 automated tests, `tools\validate_algorithms.py` ground-truth validation ([docs/VALIDATION.md](docs/VALIDATION.md)) |

Turkish guide to every feature and how to test it: **[COMPLETE_TR.md](COMPLETE_TR.md)**.
WiFi setup and how to evaluate the measured data (Turkish): **[WIFI_TR.md](WIFI_TR.md)**.

**Not yet verified:** real Windows execution (developed and tested on Linux with Python
3.12 and 3.13), a real ESP32/COM port, the firmware on a board, and accuracy on a human
wrist, and WiFi on a real network. See [docs/VALIDATION.md](docs/VALIDATION.md).

## Requirements

Windows 10/11 · Python 3.12 or 3.13 (64-bit) · Visual Studio Code · Command Prompt

## Quick start

1. Extract the ZIP so that `setup.bat` is at `C:\Projects\RehabSensePro\setup.bat`.
2. Double-click `setup.bat` (creates `.venv`, installs dependencies, checks, tests).
3. Double-click `run_server.bat` and open http://127.0.0.1:8000.

| Script | Purpose |
|---|---|
| `setup.bat` | Find Python, create `.venv`, install packages, check environment, run tests |
| `run_server.bat` | Start the server (add `--reload` for development) and open the browser |
| `run_tests.bat` | Run all automated tests (`--no-pause` inside a terminal) |
| `wifi_firewall.bat` | Allow TCP 5005 for WiFi mode "ESP32 connects to PC" (run as administrator) |
| `tools\check_environment.py` | Python, packages, structure, configuration, imports, port |
| `tools\stream_console.py` | Show the simulated stream in the terminal |
| `tools\generate_dataset.py` | Write simulated datasets to `data\recordings` |
| `tools\ws_monitor.py` | WebSocket load and latency test |
| `tools\fake_esp32.py` | Simulated ESP32: TCP server on 7777 (USB `socket://` or WiFi connect test), `--connect HOST:PORT` (WiFi listen test) or a virtual COM port |
| `tools\validate_algorithms.py` | Compare analysis results with simulator ground truth |

## API

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Liveness check |
| GET | `/api/info` | Configuration and library versions |
| GET | `/api/protocol` | Sensor packet schema |
| GET | `/api/simulation/scenarios` | Available simulation scenarios |
| GET | `/api/acquisition/status` | Stream state, rates, link statistics, latest sample |
| GET | `/api/simulation/parameters` | Customisable movement parameters and ranges |
| GET | `/api/config` | All configuration values and data paths |
| POST | `/api/acquisition/start` | Start `simulation`, `replay` or `hardware` (USB: `port`, `baud_rate`; WiFi: `transport:"wifi"`, `wifi_mode`, `host`, `tcp_port`) |
| POST | `/api/acquisition/stop` | Stop acquisition |
| GET | `/api/recordings` | List recordings |
| POST | `/api/recordings/start` · `/stop` | Record the live stream |
| POST | `/api/recordings/generate` | Generate a simulated dataset instantly |
| GET | `/api/recordings/{id}` · `/download` | Metadata · download the `.jsonl` file |
| DELETE | `/api/recordings/{id}` | Delete a recording |
| GET | `/api/analysis` · POST `/api/analysis/reset` | Live analysis snapshot · reset |
| GET/POST | `/api/calibration` · `/start` · `/cancel` · `/reset` | Rest / max-grip calibration |
| GET/POST | `/api/subjects` · `/{id}` · `/{id}/trend` | Subjects and their history |
| POST | `/api/sessions/start` · `/stop` · `/analyse` | Measurement sessions |
| GET | `/api/sessions` · `/{id}` · `/{id}/report.pdf` | Session results and PDF report |
| GET/POST | `/api/hardware/ports` · `/probe` · `/info` · `/network` | Serial ports, connection test (USB or WiFi), firmware info, PC IP addresses |
| WS | `/ws/live` | Live `status`, `samples`, `events` and `analysis` messages |

Interactive API documentation: http://127.0.0.1:8000/docs

## Documentation

- `docs/ARCHITECTURE.md` — layers, design rules, data flow, simulator model, phases
- `docs/PROTOCOL.md` — ESP32 ↔ software communication protocol (for the hardware developer)
- `docs/RECORDING_FORMAT.md` — recording file format
- `docs/WEBSOCKET_API.md` — WebSocket messages and client options
- `docs/ANALYSIS_METHODS.md` — every algorithm and parameter
- `docs/VALIDATION.md` — ground-truth results and what is not validated
- `firmware/README.md` — wiring, flashing and mounting the ESP32 sensor

Third-party files: Chart.js 4.6.3 and three.js r187 (MIT, `frontend/vendor/`),
DejaVu fonts (free licence, `rehabsense/reports/fonts/`).
