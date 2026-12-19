"""
Opens the dashboard in the default web browser as soon as the server answers.

Started in the background by run_server.bat. It polls /api/health for up to
30 seconds, so the browser never opens on an "unable to connect" page.
Set the environment variable REHABSENSE_NO_BROWSER=1 to disable it.
"""

from __future__ import annotations

import os
import sys
import time
import urllib.request
import webbrowser

URL = "http://127.0.0.1:8000"
TIMEOUT_S = 30.0


def main() -> int:
    if os.environ.get("REHABSENSE_NO_BROWSER") == "1":
        return 0
    deadline = time.monotonic() + TIMEOUT_S
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{URL}/api/health", timeout=1) as response:
                if response.status == 200:
                    webbrowser.open(URL)
                    return 0
        except OSError:
            pass
        time.sleep(0.5)
    return 1


if __name__ == "__main__":
    sys.exit(main())
