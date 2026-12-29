"""Each directory is listed once, however many of its files a run names."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
# No Python starts on Windows without this one.
SYSTEM = {name: os.environ[name] for name in ("SYSTEMROOT",) if name in os.environ}

COUNTER = """
import pytest

listed = []

class Counting(pytest.Dir):
    def collect(self):
        listed.append(self.path.name)
        yield from super().collect()

def pytest_collect_directory(path, parent):
    return Counting.from_parent(parent, path=path)

def pytest_terminal_summary(terminalreporter):
    terminalreporter.write_line("listed " + ",".join(sorted(listed)))
"""


def _collected(directory, hook, *names):
    (directory / "conftest.py").write_text(hook, encoding="utf-8")
    (directory / "counter.py").write_text(COUNTER, encoding="utf-8")
    (directory / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    group = directory / "group"
    group.mkdir()
    for name in ("test_a.py", "test_b.py", "test_c.py"):
        (group / name).write_text("def test_first(): pass\ndef test_second(): pass\n", encoding="utf-8")
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "counter", "--collect-only", "-q", "-p", "no:cacheprovider", *names],
        cwd=directory, env={"PYTHONPATH": str(directory), "PATH": "", **SYSTEM}, capture_output=True, text=True, timeout=30,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    return [line for line in lines if "::" in line], next(line for line in lines if line.startswith("listed "))


def test_files_named_on_the_command_line_list_their_directory_once(tmp_path):
    source = (ROOT / "conftest.py").read_text(encoding="utf-8")
    start = source.index("@pytest.hookimpl(wrapper=True)\ndef pytest_collect_directory")
    hook = "import pytest\n\n" + source[start:source.index("\ndef pytest_sessionfinish", start)]
    names = ["group/test_c.py", "group/test_a.py::test_second", "group/test_b.py"]
    for name in ("plain", "once"):
        (tmp_path / name).mkdir()
    plain, plain_listed = _collected(tmp_path / "plain", "", *names)
    once, once_listed = _collected(tmp_path / "once", hook, *names)
    # The same tests in the same order.
    assert once == plain == [
        "group/test_c.py::test_first", "group/test_c.py::test_second", "group/test_a.py::test_second",
        "group/test_b.py::test_first", "group/test_b.py::test_second",
    ]
    assert plain_listed.count("group") > 1
    assert once_listed.count("group") == 1
