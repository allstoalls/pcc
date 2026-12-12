"""The qualification watchdog samples its owned process tree on Linux and Darwin."""

from __future__ import annotations

import subprocess
import sys
from types import SimpleNamespace

import pytest

from scripts import darwin_libproc
from scripts import platform_process_watchdog as watchdog


def _fake_libproc(monkeypatch, processes):
    """processes: pid -> (ppid, start, rss or None for an exited task, path)."""
    reads = []

    def bsd_info(pid):
        reads.append(("bsd", pid))
        if pid not in processes:
            return None
        parent, start, _rss, _path = processes[pid]
        return SimpleNamespace(ppid=parent, start_sec=start, start_usec=7)

    def task_info(pid):
        reads.append(("task", pid))
        rss = processes[pid][2]
        return None if rss is None else SimpleNamespace(resident_size=rss)

    monkeypatch.setattr(watchdog, "darwin_libproc", SimpleNamespace(
        all_pids=lambda: sorted(processes),
        bsd_info=bsd_info,
        task_info=task_info,
        executable_path=lambda pid: processes[pid][3],
    ))
    return reads


def test_darwin_sample_owns_descendants_and_reads_tasks_only_for_them(monkeypatch):
    reads = _fake_libproc(monkeypatch, {
        1: (0, 1, 50, "/sbin/launchd"),
        10: (1, 100, 4096, "/owned/pcc1"),
        11: (10, 110, 8192, "/owned/worker"),
        12: (11, 120, 1024, "/owned/grandchild"),
        20: (1, 200, 999, "/other/process"),
    })
    known = {}
    rows = sorted(watchdog.darwin_sample(10, known))
    assert rows == [
        (10, 4096, "/owned/pcc1"),
        (11, 8192, "/owned/worker"),
        (12, 1024, "/owned/grandchild"),
    ]
    assert known == {10: 100_000_007, 11: 110_000_007, 12: 120_000_007}
    assert sorted(pid for kind, pid in reads if kind == "task") == [10, 11, 12]


def test_darwin_sample_rejects_reused_pids_and_keeps_reparented_orphans(monkeypatch):
    processes = {
        10: (1, 100, 4096, "/owned/pcc1"),
        11: (10, 110, 8192, "/owned/worker"),
        12: (10, 120, 2048, "/owned/other-worker"),
    }
    _fake_libproc(monkeypatch, processes)
    known = {}
    watchdog.darwin_sample(10, known)
    # The worker exited and its pid now names an unrelated process; the
    # other worker was orphaned to launchd but keeps its start identity.
    processes[11] = (1, 999, 7777, "/unrelated")
    processes[12] = (1, 120, 2048, "/owned/other-worker")
    del processes[10]
    assert watchdog.darwin_sample(10, known) == [(12, 2048, "/owned/other-worker")]


def test_darwin_sample_skips_a_task_that_exits_between_reads(monkeypatch):
    _fake_libproc(monkeypatch, {
        10: (1, 100, 4096, "/owned/pcc1"),
        11: (10, 110, None, "/owned/exited"),
    })
    assert watchdog.darwin_sample(10, {}) == [(10, 4096, "/owned/pcc1")]


def test_tree_sample_selects_the_host_kernel_interface(monkeypatch):
    calls = []
    monkeypatch.setattr(watchdog, "darwin_sample",
                        lambda root, known: calls.append(("darwin", root)) or [])
    monkeypatch.setattr(watchdog, "linux_sample",
                        lambda root, known, cpu_observations=None:
                        calls.append(("linux", root, cpu_observations)) or [])
    monkeypatch.setattr(watchdog.sys, "platform", "darwin")
    watchdog._tree_sample(5, {})
    with pytest.raises(RuntimeError, match="CPU time is not sampled"):
        watchdog._tree_sample(5, {}, cpu_observations=[])
    monkeypatch.setattr(watchdog.sys, "platform", "linux")
    watchdog._tree_sample(6, {}, cpu_observations=[])
    monkeypatch.setattr(watchdog.sys, "platform", "freebsd14")
    with pytest.raises(RuntimeError, match="no process-tree sampler for freebsd14"):
        watchdog._tree_sample(7, {})
    assert calls == [("darwin", 5), ("linux", 6, [])]


def test_darwin_structures_match_the_xnu_abi():
    import ctypes

    assert ctypes.sizeof(darwin_libproc.BsdInfo) == 136
    assert ctypes.sizeof(darwin_libproc.TaskInfo) == 96


_TREE_CHILD = (
    "import subprocess, sys; "
    "grandchild = subprocess.Popen([sys.executable, '-c', "
    "'import sys; sys.stdin.read()'], stdin=subprocess.PIPE); "
    "print(grandchild.pid, flush=True); sys.stdin.read(); "
    "grandchild.stdin.close(); grandchild.wait()"
)


@pytest.mark.pcc_gate(platforms=("darwin", "linux"))
def test_tree_sample_reads_a_live_tree_on_this_host():
    child = subprocess.Popen(
        [sys.executable, "-c", _TREE_CHILD],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    try:
        grandchild = int(child.stdout.readline())
        known = {}
        rows = {pid: (rss, image) for pid, rss, image in watchdog._tree_sample(child.pid, known)}
        assert set(rows) == {child.pid, grandchild}
        for rss, image in rows.values():
            assert rss > 1024 * 1024
            assert "python" in image.rsplit("/", 1)[-1].lower()
        assert set(known) == {child.pid, grandchild}
    finally:
        child.stdin.close()
        child.wait(timeout=30)


@pytest.mark.pcc_gate(platforms=("darwin", "linux"))
def test_native_run_refuses_a_python_child_on_this_host(tmp_path):
    with pytest.raises(RuntimeError, match="external execution owners"):
        watchdog.run(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            cwd=tmp_path, env={}, log_path=tmp_path / "native.log",
            timeout=60, rss_limit=1 << 40, native=True,
        )
    rows = (tmp_path / "native.resources.jsonl").read_text().splitlines()
    assert rows, "the guard sampled before refusing"


@pytest.mark.pcc_gate(platforms=("darwin", "linux"))
def test_run_records_tree_rss_on_this_host(tmp_path):
    result = watchdog.run(
        [sys.executable, "-c", "import time; time.sleep(1.0)"],
        cwd=tmp_path, env={}, log_path=tmp_path / "ordinary.log",
        timeout=60, rss_limit=1 << 40,
    )
    assert result["peak_tree_rss"] > 1024 * 1024
