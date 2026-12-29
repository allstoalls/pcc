"""A test that stops ``uv run`` leaves none of its processes behind."""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests import uv_process_tree

ROOT = Path(__file__).resolve().parents[1]
# The compiler starts its workers like this: a server, and processes of its own.
PROGRAM = '''
import os, subprocess, sys, time
depth = int(sys.argv[2])
if depth:
    subprocess.Popen([sys.executable, __file__, sys.argv[1], str(depth - 1)], start_new_session=depth == 1)
with open(os.path.join(sys.argv[1], str(depth)), "w") as stream:
    stream.write(str(os.getpid()))
time.sleep(600)
'''


def _alive(pid):
    state = subprocess.run(["ps", "-o", "state=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith("Z")


def _started(directory, count):
    texts = [path.read_text() for path in directory.iterdir()]
    return [int(text) for text in texts if text] if len(texts) == count and all(texts) else []


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_a_timeout_of_uv_run_stops_the_whole_process_tree(tmp_path):
    program = tmp_path / "program.py"
    program.write_text(PROGRAM)
    for timeout in (5, 20, 60):  # A busy machine needs longer to start them all.
        pids = tmp_path / str(timeout)
        pids.mkdir()
        with pytest.raises(subprocess.TimeoutExpired):
            subprocess.run(["uv", "run", "--frozen", "--no-sync", "python", str(program), str(pids), "2"],
                           cwd=ROOT, capture_output=True, timeout=timeout)
        started = _started(pids, 3)
        if started:
            break
    assert started, "the processes did not start"
    deadline = time.monotonic() + 10
    while any(map(_alive, started)) and time.monotonic() < deadline:
        time.sleep(0.05)
    left = [pid for pid in started if _alive(pid)]
    for pid in left:
        os.kill(pid, signal.SIGKILL)
    assert left == []


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_other_commands_are_killed_as_before(monkeypatch):
    monkeypatch.setattr(uv_process_tree, "_descendants", lambda pid: pytest.fail("not a uv command"))
    with pytest.raises(subprocess.TimeoutExpired):
        subprocess.run([sys.executable, "-c", "import time; time.sleep(600)"], timeout=0.2)
