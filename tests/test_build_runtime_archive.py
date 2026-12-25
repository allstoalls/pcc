"""The guarded archive build decides without building whether it has to run."""

from __future__ import annotations

import pytest

from scripts import build_runtime_archive as tool

ARCHIVE = "/checkout/libpy_runtime_pcc_py.a"


@pytest.fixture
def host(monkeypatch, tmp_path):
    """A host whose build only records its command and yields an archive on exit 0."""
    state = {"archives": [""], "exit": 0, "commands": []}

    def call(command, **options):
        state["commands"].append((command, options))
        if state["exit"] == 0:
            state["archives"].append(ARCHIVE)
        return state["exit"]

    monkeypatch.setattr(tool, "current_archive", lambda: state["archives"][-1])
    monkeypatch.setattr(tool, "host_shortage", lambda: "")
    monkeypatch.setattr(tool, "performance_lock_path", lambda _root: tmp_path / "lock")
    monkeypatch.setattr(tool.subprocess, "call", call)
    return state


def test_current_archive_is_not_rebuilt(host, tmp_path, capsys):
    host["archives"].append(ARCHIVE)
    assert tool.main(["--out", str(tmp_path / "logs")]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == ARCHIVE
    assert host["commands"] == [] and not (tmp_path / "logs").exists()


def test_build_is_guarded_and_replaces_its_old_logs(host, tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("PCC_TEST_NO_NATIVE_PROVISIONING", "1")
    logs = tmp_path / "logs"
    logs.mkdir()
    for name in tool.LOGS:
        (logs / name).write_text("old")
    assert tool.main(["--out", str(logs), "--max-rss-gib", "2"]) == 0
    [(command, options)] = host["commands"]
    assert "--no-performance-lock" in command
    assert command[command.index("--max-tree-rss-bytes") + 1] == str(2 * 1024**3)
    assert "PCC_TEST_NO_NATIVE_PROVISIONING" not in options["env"]
    assert list(logs.iterdir()) == []
    assert capsys.readouterr().out.splitlines()[-1] == ARCHIVE


def test_failed_build_returns_its_status(host, tmp_path, capsys):
    host["exit"] = 7
    assert tool.main(["--out", str(tmp_path / "logs")]) == 7
    assert "stderr.log" in capsys.readouterr().err


def test_vnode_shortage_stops_before_the_lock(host, tmp_path, monkeypatch):
    monkeypatch.setattr(tool, "host_shortage", lambda: "too many")
    assert tool.main(["--out", str(tmp_path / "logs")]) == 1
    assert host["commands"] == [] and not (tmp_path / "lock").exists()


def test_vnode_limit_is_three_quarters_in_use():
    assert tool.vnode_shortage("900\n151\n1000\n") == ""
    assert "750 of 1000" in tool.vnode_shortage("900\n150\n1000\n")


def test_logs_stay_out_of_the_repository(host):
    with pytest.raises(SystemExit):
        tool.main(["--out", str(tool.ROOT / "build" / "logs")])


def test_lookup_forbids_a_build():
    given = {"PCC_RUNTIME_ARCHIVE": "/other.a", "PCC_RUNTIME_DIR": "/other"}
    env = tool.build_environment(given, allow_build=False)
    assert env == {"PYTHONPATH": str(tool.ROOT), "PCC_TEST_NO_NATIVE_PROVISIONING": "1"}
