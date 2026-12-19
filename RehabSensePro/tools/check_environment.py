"""
Environment check for RehabSense Pro (Windows 10/11, Python 3.12 / 3.13).

Run from the project root:
    .venv\\Scripts\\python.exe tools\\check_environment.py
or, with the virtual environment active:
    python tools\\check_environment.py

Checks:
    1. Python version (3.12 or 3.13, 64-bit) and virtual environment
    2. Required packages and their versions
    3. Project structure (all required files present)
    4. Project configuration (values are consistent)
    5. Every rehabsense module can be imported
    6. TCP port 8000 is free for the server
    7. Serial (COM) ports visible to the system (information only)

Output is plain ASCII so it displays correctly in every Windows console code page.
Exit code 0 = everything OK, 1 = at least one problem.
"""

from __future__ import annotations

import importlib
import importlib.metadata
import pkgutil
import socket
import struct
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

SUPPORTED_PYTHON = ((3, 12), (3, 13))

# distribution name -> import name
REQUIRED_PACKAGES = {
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "numpy": "numpy",
    "scipy": "scipy",
    "pyserial": "serial",
    "fpdf2": "fpdf",
    "pillow": "PIL",
    "fonttools": "fontTools",
    "websockets": "websockets",
    "pytest": "pytest",
    "httpx2": "httpx2",
}

REQUIRED_FILES = [
    "requirements.txt", "requirements-dev.txt", "pytest.ini",
    "setup.bat", "run_server.bat", "run_tests.bat", "README.md", "README_TR.md", "PHASE2_TR.md", "PHASE3_TR.md",
    "docs/ARCHITECTURE.md", "docs/PROTOCOL.md",
    "rehabsense/__init__.py", "rehabsense/main.py", "rehabsense/config.py", "rehabsense/models.py",
    "rehabsense/api/routes_system.py", "rehabsense/api/routes_acquisition.py",
    "rehabsense/api/websocket.py", "rehabsense/api/schemas.py",
    "rehabsense/protocol/schema.py", "rehabsense/protocol/parser.py", "rehabsense/protocol/sequence.py",
    "rehabsense/sources/base.py", "rehabsense/sources/motion_model.py",
    "rehabsense/sources/scenarios.py", "rehabsense/sources/generator.py",
    "rehabsense/sources/simulated.py", "rehabsense/sources/replay.py", "rehabsense/sources/dataset.py",
    "rehabsense/storage/recordings.py", "rehabsense/logging_setup.py",
    "rehabsense/api/routes_recordings.py", "docs/RECORDING_FORMAT.md",
    "rehabsense/processing/buffers.py", "rehabsense/processing/filters.py",
    "rehabsense/processing/orientation.py", "rehabsense/processing/pipeline.py",
    "rehabsense/core/acquisition.py", "rehabsense/core/broadcaster.py",
    "frontend/index.html", "frontend/css/theme.css", "frontend/css/layout.css",
    "frontend/css/components.css", "frontend/js/main.js", "frontend/js/api.js",
    "frontend/js/ws.js", "frontend/js/components/live-plot.js",
    "tools/open_browser.py", "tools/stream_console.py", "tools/generate_dataset.py",
    "tools/ws_monitor.py", "docs/WEBSOCKET_API.md",
    # Complete system (Phases 4-12)
    "COMPLETE_TR.md", "docs/ANALYSIS_METHODS.md", "docs/VALIDATION.md",
    "rehabsense/processing/calibration.py",
    "rehabsense/analysis/engine.py", "rehabsense/analysis/offline.py",
    "rehabsense/analysis/repetitions.py", "rehabsense/analysis/smoothness.py",
    "rehabsense/analysis/spectrum.py", "rehabsense/analysis/correlation.py",
    "rehabsense/analysis/stability.py", "rehabsense/analysis/rom.py", "rehabsense/analysis/signals.py",
    "rehabsense/sources/serial_source.py", "rehabsense/storage/database.py",
    "rehabsense/core/sessions.py", "rehabsense/reports/pdf_report.py",
    "rehabsense/reports/fonts/DejaVuSans.ttf", "rehabsense/reports/fonts/DejaVuSans-Bold.ttf",
    "rehabsense/api/routes_analysis.py", "rehabsense/api/routes_hardware.py",
    "rehabsense/api/routes_sessions.py",
    "frontend/css/pages.css", "frontend/js/bus.js", "frontend/js/components/hand3d.js",
    "frontend/vendor/chart.umd.min.js", "frontend/vendor/three/three.module.js",
    "frontend/vendor/three/three.core.js",
    "firmware/RehabSense_ESP32/RehabSense_ESP32.ino", "firmware/README.md",
    "tools/fake_esp32.py", "tools/validate_algorithms.py",
    # WiFi link (v1.1)
    "WIFI_TR.md", "wifi_firewall.bat", "rehabsense/sources/wifi_source.py",
]


class Report:
    def __init__(self) -> None:
        self.problems = 0
        self.warnings = 0

    def ok(self, text: str) -> None:
        print(f"  [ OK ] {text}")

    def fail(self, text: str) -> None:
        self.problems += 1
        print(f"  [FAIL] {text}")

    def warn(self, text: str) -> None:
        self.warnings += 1
        print(f"  [WARN] {text}")

    @staticmethod
    def section(title: str) -> None:
        print(f"\n{title}")


def check_python(r: Report) -> None:
    r.section("1) Python")
    version = sys.version_info[:2]
    text = f"Python {sys.version.split()[0]} ({struct.calcsize('P') * 8}-bit) at {sys.executable}"
    if version in SUPPORTED_PYTHON:
        r.ok(text)
    else:
        r.fail(text + " -> install Python 3.12 or 3.13 (64-bit) from python.org")
    if struct.calcsize("P") != 8:
        r.fail("32-bit Python detected; NumPy/SciPy need 64-bit Python")
    if sys.prefix != sys.base_prefix:
        r.ok(f"virtual environment active ({sys.prefix})")
    else:
        r.warn("not running inside the .venv virtual environment (run setup.bat)")


def check_packages(r: Report) -> None:
    r.section("2) Packages")
    for dist, module_name in REQUIRED_PACKAGES.items():
        try:
            importlib.import_module(module_name)
            version = importlib.metadata.version(dist)
            r.ok(f"{dist:<11} {version}")
        except Exception as exc:  # noqa: BLE001
            r.fail(f"{dist:<11} missing or broken ({type(exc).__name__}) -> run setup.bat")


def check_structure(r: Report) -> None:
    r.section("3) Project structure")
    missing = [f for f in REQUIRED_FILES if not (PROJECT_ROOT / f).is_file()]
    if missing:
        for f in missing:
            r.fail(f"missing file: {f}")
    else:
        r.ok(f"all {len(REQUIRED_FILES)} required files present in {PROJECT_ROOT}")


def check_configuration(r: Report) -> None:
    r.section("4) Configuration")
    try:
        from rehabsense import config
        from rehabsense.sources.scenarios import SCENARIOS
    except Exception as exc:  # noqa: BLE001
        r.fail(f"cannot load rehabsense.config: {exc}")
        return

    cfg = config.CONFIG
    checks = [
        (cfg.sampling.sample_rate_hz > 0, f"sample rate {cfg.sampling.sample_rate_hz} Hz"),
        (0 < cfg.processing.lowpass_cutoff_hz < cfg.sampling.nyquist_hz,
         f"low-pass cut-off {cfg.processing.lowpass_cutoff_hz} Hz < Nyquist {cfg.sampling.nyquist_hz} Hz"),
        (cfg.serial.baud_rate >= 230400, f"serial baud rate {cfg.serial.baud_rate}"),
        (config.DEFAULT_MODE in config.OPERATING_MODES, f"default mode '{config.DEFAULT_MODE}'"),
        (cfg.simulation.default_scenario in SCENARIOS,
         f"default scenario '{cfg.simulation.default_scenario}'"),
        (config.FRONTEND_DIR.is_dir(), f"frontend folder {config.FRONTEND_DIR}"),
        (1 <= cfg.server.port <= 65535, f"server {cfg.server.host}:{cfg.server.port}"),
    ]
    for passed, text in checks:
        (r.ok if passed else r.fail)(text)

    for folder in (config.DATA_DIR, config.RECORDINGS_DIR, config.LOGS_DIR):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            probe = folder / ".write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            r.ok(f"folder writable ({folder})")
        except OSError as exc:
            r.fail(f"folder not writable: {folder}: {exc}")


def check_imports(r: Report) -> None:
    r.section("5) Application modules")
    import rehabsense

    failed = []
    count = 0
    for info in pkgutil.walk_packages(rehabsense.__path__, prefix="rehabsense."):
        count += 1
        try:
            importlib.import_module(info.name)
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{info.name}: {type(exc).__name__}: {exc}")
    for line in failed:
        r.fail(line)
    if not failed:
        r.ok(f"{count} modules imported successfully")


def port_is_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def check_port(r: Report) -> None:
    r.section("6) Network port")
    from rehabsense.config import CONFIG

    host, port = CONFIG.server.host, CONFIG.server.port
    if port_is_free(host, port):
        r.ok(f"port {port} on {host} is free")
    else:
        r.warn(f"port {port} is in use (is RehabSense Pro already running? close that window first)")


def check_serial_ports(r: Report) -> None:
    r.section("7) Serial ports (information only, hardware not required)")
    try:
        from serial.tools import list_ports

        ports = list(list_ports.comports())
        if not ports:
            print("  [INFO] no COM ports found (normal without the ESP32)")
        for port in ports:
            print(f"  [INFO] {port.device}: {port.description}")
    except Exception as exc:  # noqa: BLE001
        r.warn(f"could not list serial ports: {exc}")


def main() -> int:
    if "--port-only" in sys.argv:
        from rehabsense.config import CONFIG

        return 0 if port_is_free(CONFIG.server.host, CONFIG.server.port) else 1

    print("=" * 64)
    print(" RehabSense Pro - environment check")
    print("=" * 64)
    report = Report()
    check_python(report)
    check_packages(report)
    check_structure(report)
    check_configuration(report)
    check_imports(report)
    check_port(report)
    check_serial_ports(report)

    print("\n" + "=" * 64)
    if report.problems:
        print(f" RESULT: {report.problems} PROBLEM(S) FOUND - see [FAIL] lines above")
    else:
        suffix = f" ({report.warnings} warning(s))" if report.warnings else ""
        print(f" RESULT: ENVIRONMENT OK{suffix}")
    print("=" * 64)
    return 1 if report.problems else 0


if __name__ == "__main__":
    sys.exit(main())
