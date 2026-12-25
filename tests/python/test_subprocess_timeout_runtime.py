from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from pcc1_gate import repo_root

import pytest

import pcc.stdlib.subprocess as pcc_subprocess


REPO_ROOT = repo_root()


def test_timeout_carries_the_command_and_the_limit():
    with pytest.raises(pcc_subprocess.TimeoutExpired) as raised:
        pcc_subprocess.run([sys.executable, "-c", "import time; time.sleep(10)"], check=True, timeout=0.2)
    assert raised.value.cmd == [sys.executable, "-c", "import time; time.sleep(10)"]
    assert raised.value.timeout == 0.2


@pytest.mark.integration
def test_native_subprocess_timeout_kills_the_child(
        tmp_path: Path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "timeout_probe.py"
    executable = tmp_path / "timeout_probe"
    leaked_marker = tmp_path / "leaked.txt"
    source.write_text(
        "import subprocess\n"
        "subprocess.run([\"/bin/sh\", \"-c\", "
        "\"sleep 5; printf leaked > \\\"$1\\\"\", \"sh\", "
        + repr(str(leaked_marker))
        + "], check=True, timeout=1)\n",
        encoding="utf-8",
    )
    python_program_compiler(str(source), str(executable), backend="self", ir_scaffold_mode="on",
                            runtime_archive=str(pcc_runtime_archive))
    env = os.environ.copy()
    env.pop("LC_ALL", None)

    # The shell's own sleep outlives it, as under CPython, and would hold a
    # pipe open until it ends.
    errors = tmp_path / "errors.txt"
    started = time.monotonic()
    with errors.open("w", encoding="utf-8") as stream:
        run = subprocess.run([str(executable)], check=False, stdout=stream, stderr=stream, timeout=10, env=env)
    elapsed = time.monotonic() - started

    assert run.returncode != 0
    assert elapsed < 4.0
    assert "timed out after 1 seconds" in errors.read_text(encoding="utf-8")
    time.sleep(max(0.0, 5.5 - elapsed))
    assert not leaked_marker.exists(), "the timed-out shell went on"


def test_native_subprocess_timeout_passes_owned_environment_to_child(tmp_path: Path):
    source = tmp_path / "owned_child_env_probe.py"
    executable = tmp_path / "owned_child_env_probe"
    source.write_text(
        "import os\n"
        "import subprocess\n"
        "os.environ['PCC_OWNED_CHILD_VALUE'] = 'from-owned-table'\n"
        "subprocess.run([\"/bin/sh\", \"-c\", "
        "\"test \\\"$PCC_OWNED_CHILD_VALUE\\\" = from-owned-table\"], "
        "check=True, timeout=2)\n",
        encoding="utf-8",
    )

    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env.pop("PCC_OWNED_CHILD_VALUE", None)
    build = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(source),
            "-o",
            str(executable),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
    )
    assert build.returncode == 0, build.stderr

    run = subprocess.run(
        [str(executable)],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
        env=env,
    )
    assert run.returncode == 0, run.stdout + run.stderr
