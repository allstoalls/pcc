"""scripts/research/run_bounded_host_pytest.py: the bounded host pytest launcher."""

from __future__ import annotations

import signal
import subprocess
import sys

import pytest

from scripts.file_lock import exclusive_file_lock
from scripts.research import run_bounded_host_pytest as launcher


@pytest.mark.parametrize("env, argv, message", [
    ({}, ["tests/x.py"], "PCC_RESEARCH_PYTHON"),
    ({"PCC_RESEARCH_PYTHON": "/py"}, ["tests/x.py"], "PCC_RESEARCH_LOCK"),
    ({"PCC_RESEARCH_PYTHON": "py", "PCC_RESEARCH_LOCK": "/lock"}, ["tests/x.py"], "absolute"),
    ({"PCC_RESEARCH_PYTHON": sys.executable, "PCC_RESEARCH_LOCK": __file__}, [], "explicit host-only test paths"),
], ids=["no-python", "no-lock", "relative", "no-tests"])
def test_refuses_incomplete_settings(monkeypatch, capsys, env, argv, message):
    for name in ("PCC_RESEARCH_PYTHON", "PCC_RESEARCH_LOCK"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(subprocess, "Popen", pytest.fail)
    assert launcher.main(argv) == 2
    assert message in capsys.readouterr().err


def test_command_keeps_pytest_x_and_lowers_the_address_space_limit():
    command = launcher.command("/py", ["-vv", "tests/x.py"])
    assert command[:7] == ["uv", "run", "--offline", "--no-project", "--python", "/py", "/py"]
    assert command[7] == "-c" and command[-2:] == ["-vv", "tests/x.py"]
    assert 'sys.argv = ["pytest", "-x", *sys.argv[1:]]' in command[8]
    assert "min(limits)" in command[8]
    environment = launcher.environment({"PATH": "/bin"})
    assert environment == {"PATH": "/bin", "MALLOC_ARENA_MAX": "2", "UV_PYTHON_DOWNLOADS": "never"}


class _Process:
    def __init__(self, waits):
        self.waits = list(waits)
        self.signals = []

    def wait(self, timeout=None):
        outcome = self.waits.pop(0)
        if outcome is None:
            raise subprocess.TimeoutExpired("pytest", timeout)
        return outcome

    def send_signal(self, value):
        self.signals.append(value)

    def kill(self):
        self.signals.append("kill")


@pytest.fixture
def settings(tmp_path, monkeypatch):
    lock = tmp_path / "research.lock"
    monkeypatch.setenv("PCC_RESEARCH_PYTHON", sys.executable)
    monkeypatch.setenv("PCC_RESEARCH_LOCK", str(lock))
    return lock


@pytest.mark.parametrize("waits, status, signals", [
    ([3], 3, []),
    ([None, 0], 124, [signal.SIGTERM]),
    ([None, None, -9], 124, [signal.SIGTERM, "kill"]),
], ids=["pytest-status", "terminated", "killed"])
def test_returns_pytest_status_or_the_timeout_status(settings, monkeypatch, waits, status, signals):
    process = _Process(waits)
    started = []

    def popen(command, env):
        started.append((command, env))
        return process

    monkeypatch.setattr(subprocess, "Popen", popen)
    assert launcher.main(["tests/x.py"]) == status
    assert process.signals == signals
    assert started[0][0][-1] == "tests/x.py" and started[0][1]["MALLOC_ARENA_MAX"] == "2"


def test_a_held_lock_exits_without_running(settings, monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", pytest.fail)
    with exclusive_file_lock(settings):
        assert launcher.main(["tests/x.py"]) == 1


def test_launch_error_propagates_and_releases_the_lock(settings, monkeypatch):
    def missing_command(*args, **kwargs):
        raise FileNotFoundError("uv missing")

    monkeypatch.setattr(subprocess, "Popen", missing_command)
    with pytest.raises(FileNotFoundError, match="uv missing"):
        launcher.main(["tests/x.py"])
    with exclusive_file_lock(settings, blocking=False):
        pass
