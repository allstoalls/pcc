"""Boundary and ownership tests for the opt-in Linux host preload route."""
import json
import os
import sys
from pathlib import Path

import pytest

from pcc.frontends.python import worker_process_host_preload as preload
from pcc.frontends.python import worker_process_pool as pool
from pcc.frontends.python import pipeline_frontend_workers as workers

# The host starts its workers with fork.
POSIX_HOST = pytest.mark.pcc_gate(platforms=("linux", "darwin"))


def _manifest(tmp_path, assigned=(0,), **kwargs):
    path = tmp_path / "worker.manifest"
    workers.write_worker_manifest(
        str(path), str(tmp_path / "result.tsv"), str(tmp_path),
        str(tmp_path / "exports"), str(tmp_path / "ast"),
        [str(tmp_path / "a.py"), str(tmp_path / "b.py")], ["a", "b"],
        list(assigned), entry_module="a", sibling_inits=(),
        ir_scaffold_mode="on", verbose=False, **kwargs,
    )
    return [sys.executable, "-m", "pcc", preload._WORKER, str(path)]


def test_manifest_boundary(tmp_path):
    assert preload._worker_spec(_manifest(tmp_path))
    assert not preload._worker_spec(_manifest(tmp_path, (0, 1)))
    assert not preload._worker_spec(_manifest(tmp_path)[1:])
    assert not preload._worker_spec([sys.executable, "-m", "pcc", preload._WORKER, "missing"])


def test_private_graph_is_checked_before_a_worker_can_be_preloaded(tmp_path, monkeypatch):
    monkeypatch.setattr(workers, "_SHARED_TABLE_MIN_CHARS", 1)
    argv = _manifest(tmp_path, _batch=workers.WorkerManifestBatch())
    assert preload._worker_spec(argv)
    table, = tmp_path.glob("*.table")
    table.write_bytes(b"invalid")
    assert not preload._worker_spec(argv)


def test_host_import_excluded_from_native_closure():
    from pcc.frontends.python.pipeline_dependency_closure import _package_import_targets
    source = Path(pool.__file__)
    root = source.parents[3]
    names = [name for _, name in _package_import_targets(str(source), pool.__name__, root_dir=str(root))]
    assert preload.__name__ not in names


def test_unsupported_routes_are_not_started(monkeypatch):
    monkeypatch.setenv(preload.ENABLE_ENV, "1")
    monkeypatch.setenv("PCC_WORKER_TREE_STATE_PATH", "/not-an-actual-guard")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_SIDECAR", "1")
    monkeypatch.setattr(pool, "_command_spec", lambda _: pytest.fail("must not inspect unsupported commands"))
    assert not preload.try_run(["x"], [{}], 6, 6 * 1024**3, [], "", None)
    monkeypatch.delenv("PCC_DIRECT_INDEXED_SIDECAR")
    assert not preload.try_run(["x"], [{"handoff_request": "q"}], 6, 6 * 1024**3, [], "", None)
    assert not preload.try_run(["x"], [{}], 6, 6 * 1024**3, [], "", {})
    monkeypatch.delenv("PCC_WORKER_TREE_STATE_PATH")
    assert not preload.try_run(["x"], [{}], 6, 6 * 1024**3, [], "", None)


@pytest.mark.pcc_gate(platforms=("linux",))  # try_run admits only the Linux host route
def test_private_transport_preserves_budget_and_observation_types(tmp_path, monkeypatch):
    from pcc.frontends.python.worker_process_fork_server import compiler_environment

    monkeypatch.setenv(preload.ENABLE_ENV, "1")
    monkeypatch.setenv("PCC_WORKER_TREE_STATE_PATH", "/same-guard")
    for name in ("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "PCC_DIRECT_INDEXED_KERNEL_EMIT",
                 "PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND",
                 "PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK",
                 "PCC_DIRECT_INDEXED_NATIVE_OBJECT"):
        monkeypatch.setenv(name, "1")
    argv = _manifest(tmp_path)
    env = ["PYTHONPATH=/exact/compiler", "PCC_PY_FRONTEND_JOBS=1"]
    monkeypatch.setattr(pool, "_command_spec", lambda _: (argv, env))
    obs = [("class", [1, 2], 123, ("model", 456))]
    tasks = [{"class": "class", "inputs": [1, 2], "report_path": "private"}]

    def broker(command, *, env, check):
        # The child compiles with this compiler, whatever directory it starts in.
        assert check and env == compiler_environment({"PYTHONPATH": "/exact/compiler", "PCC_PY_FRONTEND_JOBS": "1"})
        assert env["PYTHONSAFEPATH"] == "1" and env["PYTHONPATH"].endswith(":/exact/compiler")
        request = json.loads(Path(command[-2]).read_text())
        assert request["width"] == 6 and request["tree_budget"] == 6 * 1024**3
        assert request["coordinator_env"]["PCC_WORKER_TREE_STATE_PATH"] == "/same-guard"
        assert request["commands"] == ["exact command"]
        assert request["tasks"] == tasks
        Path(command[-1]).write_text(json.dumps({"observations": request["observations"], "tasks": request["tasks"]}))

    monkeypatch.setattr(preload.subprocess, "run", broker)
    assert preload.try_run(["exact command"], tasks, 6, 6 * 1024**3, obs, "", None)
    assert obs == [("class", [1, 2], 123, ("model", 456))]


@POSIX_HOST
def test_forked_child_poll_reaps_exact_pid():
    pid = os.fork()
    if pid == 0:
        os._exit(23)
    worker = preload._ForkedProcess(pid)
    assert worker.wait(timeout=3) == 23
    assert worker.poll() == 23
    with pytest.raises(ChildProcessError):
        os.waitpid(pid, os.WNOHANG)
