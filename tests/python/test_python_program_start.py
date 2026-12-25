"""How the pcc command starts the program that it compiled.

The program ran as a child of the command with a deadline of 300 seconds, so a
service was stopped after five minutes. A SIGTERM for the command left the
program running.
"""
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest

pytestmark = pytest.mark.pcc_gate(platforms=("linux", "darwin"))  # Windows has no execv

ROOT = Path(__file__).resolve().parents[2]
START = "import sys\nfrom pcc.driver import python_program\nsys.exit(python_program.{how}(sys.argv[1:]))\n"
PROGRAM = """
import os, signal, sys, time

signal.signal(signal.SIGTERM, lambda number, frame: sys.exit(5))
print(os.getpid(), flush=True)
while True:
    time.sleep(0.05)
"""


def _start(how, *command):
    return subprocess.Popen([sys.executable, "-c", START.format(how=how), *command], cwd=ROOT,
                            stdout=subprocess.PIPE, text=True)


@pytest.mark.parametrize("how", ["become", "run"])
def test_a_signal_for_the_command_reaches_the_program(how):
    command = _start(how, sys.executable, "-c", PROGRAM)
    program = int(command.stdout.readline())
    assert (program == command.pid) == (how == "become")
    command.send_signal(signal.SIGTERM)
    assert command.wait(timeout=20) == 5
    command.stdout.close()
    with pytest.raises(ProcessLookupError):
        os.kill(program, 0)


@pytest.mark.parametrize("how, status", [("become", -signal.SIGKILL), ("run", 128 + signal.SIGKILL)])
def test_the_command_ends_as_the_program_does(how, status):
    command = _start(how, sys.executable, "-c", "import os\nos.kill(os.getpid(), 9)")
    assert command.wait(timeout=20) == status
    command.stdout.close()
    assert _start(how, sys.executable, "-c", "raise SystemExit(3)").wait(timeout=20) == 3


@pytest.mark.integration
@pytest.mark.parametrize("cached", [True, False], ids=["run-cache", "scratch"])
def test_native_command_runs_a_service_until_it_is_stopped(
    cached, tmp_path, native_pcc1_compiler, pcc_runtime_archive,
):
    service = tmp_path / "service.py"
    service.write_text(PROGRAM.lstrip(), encoding="utf-8")
    env = dict(os.environ, PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive),
               PCC_PY_RUN_CACHE_DIR=str(tmp_path / "run-cache"),
               PCC_DISABLE_PY_RUN_CACHE="" if cached else "1",
               PCC_BOOTSTRAP_SUBPROCESS_TIMEOUT_SECONDS="1")
    command = subprocess.Popen([str(native_pcc1_compiler), str(service)], env=env, cwd=tmp_path,
                               stdout=subprocess.PIPE, text=True)
    program = int(command.stdout.readline())
    time.sleep(1.5)  # past the deadline of the command's own steps
    assert command.poll() is None
    command.terminate()
    assert command.wait(timeout=20) == 5
    command.stdout.close()
    with pytest.raises(ProcessLookupError):
        os.kill(program, 0)
