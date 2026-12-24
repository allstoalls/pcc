"""The host pool that forks its workers from one loaded compiler."""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

from pcc.frontends.python import worker_process_host_fork as host_fork
from pcc.frontends.python import worker_process_pool as pool

pytestmark = pytest.mark.skipif(os.name != "posix", reason="needs fork")


def _command(manifest):
    return [sys.executable, "-m", "pcc", "--pcc-python-multi-codegen-worker", str(manifest)]


def test_failing_worker_is_named_and_the_others_end(tmp_path, capfd):
    environment = [name + "=" + value for name, value in os.environ.items()]
    specs = [(_command(tmp_path / name), environment) for name in ("first", "second", "third")]
    result = host_fork.try_pool(specs, 1)
    assert (result >> 32, result & 0xFFFFFFFF) == (1, 1)
    assert "first" in capfd.readouterr().err


def test_worker_runs_with_the_commands_environment(tmp_path, monkeypatch, capfd):
    monkeypatch.setenv("PCC_DEBUG_WORKER_RERAISE", "0")
    commands = ["PCC_DEBUG_WORKER_RERAISE=1 " + " ".join(_command(tmp_path / name)) for name in ("a", "b")]
    with pytest.raises(subprocess.CalledProcessError) as failure:
        pool.run_worker_processes(commands, 2)
    assert failure.value.cmd in commands
    assert "Traceback" in capfd.readouterr().err


@pytest.mark.parametrize("change", ["one", "other program", "other environment", "off"])
def test_other_pools_start_interpreters(tmp_path, monkeypatch, change):
    environment = ["A=1"]
    specs = [(_command(tmp_path / "a"), environment), (_command(tmp_path / "b"), environment)]
    if change == "one":
        specs.pop()
    elif change == "other program":
        specs[1] = (["/bin/echo", "b"], environment)
    elif change == "other environment":
        specs[1] = (specs[1][0], ["A=2"])
    else:
        monkeypatch.setenv("PCC_HOST_FORK_WORKERS", "0")
    assert host_fork.try_pool(specs, 2) is None
