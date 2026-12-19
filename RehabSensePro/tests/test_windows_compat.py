"""
Static Windows-compatibility checks that run on any operating system.

They protect against the most common problems when a project is moved to
Windows: batch files with LF line endings or non-ASCII characters, text files
in the wrong encoding, file access without an explicit encoding (Windows uses
a locale code page such as cp1254 by default), and hard-coded POSIX paths.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BATCH_FILES = sorted(ROOT.glob("*.bat"))
TEXT_SUFFIXES = {".py", ".md", ".txt", ".ini", ".html", ".css", ".js", ".bat"}
SKIP_DIRS = {".venv", "data", "__pycache__", ".pytest_cache", ".git"}


def project_files(suffixes):
    for path in ROOT.rglob("*"):
        if path.is_file() and path.suffix in suffixes and not SKIP_DIRS & set(path.parts):
            yield path


def test_expected_batch_files_exist():
    names = {p.name for p in BATCH_FILES}
    assert {"setup.bat", "run_server.bat", "run_tests.bat"} <= names


@pytest.mark.parametrize("path", BATCH_FILES, ids=lambda p: p.name)
def test_batch_files_use_crlf_and_ascii(path):
    data = path.read_bytes()
    data.decode("ascii")                                   # cmd.exe misreads UTF-8 text
    assert b"\n" in data
    assert data.count(b"\n") == data.count(b"\r\n"), "every line must end with CRLF"


@pytest.mark.parametrize("path", BATCH_FILES, ids=lambda p: p.name)
def test_batch_goto_targets_exist(path):
    text = path.read_text(encoding="ascii")
    labels = {m.lower() for m in re.findall(r"^:(\w+)", text, flags=re.MULTILINE)}
    targets = {m.lower() for m in re.findall(r"goto\s+:?(\w+)", text, flags=re.IGNORECASE)}
    targets.discard("eof")
    assert targets <= labels, f"missing labels: {targets - labels}"


@pytest.mark.parametrize("path", BATCH_FILES, ids=lambda p: p.name)
def test_batch_parentheses_balanced(path):
    # Parentheses inside quotes and rem lines are ignored, everything else must balance.
    depth = 0
    for line in path.read_text(encoding="ascii").splitlines():
        stripped = line.strip().lower()
        if stripped.startswith("rem") or stripped.startswith("::") or stripped.startswith("echo"):
            continue
        unquoted = re.sub(r'"[^"]*"', "", line)
        depth += unquoted.count("(") - unquoted.count(")")
        assert depth >= 0, f"unexpected ')' in: {line}"
    assert depth == 0


def test_all_text_files_are_utf8():
    for path in project_files(TEXT_SUFFIXES):
        path.read_bytes().decode("utf-8")


def test_python_file_access_declares_encoding():
    # Built-in open() and Path.read_text/write_text must name an encoding (or use binary mode).
    pattern = re.compile(r"(?<![\w.])open\(([^)]*)\)|\.(?:read_text|write_text)\(([^)]*)\)")
    for path in project_files({".py"}):
        if path.name == "test_windows_compat.py":
            continue
        for match in pattern.finditer(path.read_text(encoding="utf-8")):
            args = match.group(1) if match.group(1) is not None else match.group(2)
            if "encoding" not in args and "b'" not in args and 'b"' not in args:
                pytest.fail(f"{path.relative_to(ROOT)}: file access without encoding: {match.group(0)}")


def test_no_hard_coded_posix_paths_in_code():
    forbidden = re.compile(r"['\"](/home/|/tmp/|/usr/|/mnt/|~/)")
    for path in project_files({".py", ".js", ".html"}):
        text = path.read_text(encoding="utf-8")
        assert not forbidden.search(text), f"POSIX path in {path.relative_to(ROOT)}"


def test_console_output_of_tools_is_ascii():
    # Turkish Windows consoles use code page 857/1254; keep tool output ASCII-only.
    for name in ("check_environment.py", "stream_console.py", "open_browser.py", "generate_dataset.py", "ws_monitor.py",
                 "fake_esp32.py", "validate_algorithms.py"):
        source = (ROOT / "tools" / name).read_text(encoding="utf-8")
        for literal in re.findall(r'print\((.*)\)', source):
            assert literal.isascii(), f"non-ASCII print in tools/{name}: {literal}"
