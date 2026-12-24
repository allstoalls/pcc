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


def test_native_subprocess_timeout_kills_child_process_group(tmp_path: Path):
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

    env = os.environ.copy()
    env.pop("LC_ALL", None)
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

    started = time.monotonic()
    run = subprocess.run(
        [str(executable)],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
        env=env,
    )
    elapsed = time.monotonic() - started

    assert run.returncode != 0
    assert elapsed < 4.0
    assert "timed out after 1 seconds" in run.stderr
    time.sleep(0.25)
    assert not leaked_marker.exists(), "timed-out subprocess group survived"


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
