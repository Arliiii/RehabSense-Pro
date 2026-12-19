"""Shared test set-up.

All data written by the application during tests (database, recordings, logs)
goes to a temporary folder, never to the project's data\\ folder. The
environment variable must be set before rehabsense.config is imported.
"""

import os
import tempfile

_TEST_DATA_DIR = tempfile.mkdtemp(prefix="rehabsense_test_")
os.environ["REHABSENSE_DATA_DIR"] = _TEST_DATA_DIR
