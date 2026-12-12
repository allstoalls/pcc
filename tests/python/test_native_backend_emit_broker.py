"""Guarded legacy native emit uses bound actual inputs, not a fixed 1 GiB floor."""
import hashlib
import shlex

import pytest

from pcc.frontends.python import pipeline_frontend_workers as workers
from pcc.frontends.python import pipeline_self_backend_config as config
from pcc.frontends.python import pipeline_self_backend_emit as emit
from pcc.frontends.python import worker_resource_plan as resource


def _manifest(tmp_path, index, size, lane="small"):
    ir = tmp_path / f"{index}.ll"
    ir.write_bytes(b"x" * size)
    result = tmp_path / f"{index}.result"
    obj = tmp_path / f"{index}.pco"
    path = tmp_path / f"self_backend_emit_{lane}_{index}.manifest"
    path.write_text(
        "pcc.self_backend.emit_batch.v1\n" + str(ir) + "\n"
        + str(result) + "\n" + str(obj) + "\n\n"
    )
    command = shlex.join(["/owned/pcc1", "--pcc-self-backend-emit-batch-worker", str(path)])
    return command, path, ir


def test_native_emit_inventory_and_guarded_width(tmp_path, monkeypatch):
    monkeypatch.setenv(workers.WORKER_TREE_BUDGET_ENV, str(1024**3))
    monkeypatch.setattr(workers, "own_worker_prefixes", lambda: [["/owned/pcc1"]])
    monkeypatch.setattr(workers, "native_backend_emit_broker_enabled", lambda: True)
    monkeypatch.setattr(config, "native_backend_emit_broker_enabled", lambda: True)
    first, first_path, first_ir = _manifest(tmp_path, 0, 39)
    second, second_path, second_ir = _manifest(tmp_path, 1, 81)
    tasks = workers.resource_tasks_for_commands([first, second])
    assert [task["inputs"] for task in tasks] == [[39], [81]]
    assert tasks[0]["class"] == tasks[1]["class"]
    assert not tasks[0].get("calibrate_before_peers")
    assert tasks[1]["calibrate_before_peers"]
    assert tasks[0]["report_path"] == str(first_path) + ".rss"
    assert tasks[1]["source_identity"] == (
        hashlib.sha256(second_path.read_bytes()).hexdigest()
        + "|" + hashlib.sha256(second_ir.read_bytes()).hexdigest()
    )
    assert config.compiled_native_safe_jobs(8) == 2
    monkeypatch.setattr(config, "native_backend_emit_broker_enabled", lambda: False)
    monkeypatch.setattr(workers, "_coordinator_rss_bytes", lambda: 128 * 1024**2)
    with pytest.raises(workers.FrontendWorkerContractError, match="leaves no child memory"):
        config.compiled_native_safe_jobs(8)
    monkeypatch.setattr(workers, "native_backend_emit_broker_enabled", lambda: False)
    assert workers.resource_tasks_for_commands([first, second]) is None


def test_guarded_broker_width_is_what_the_budget_pays_for(monkeypatch):
    # The broker admits by live RSS, so the worker class only sets a ceiling:
    # a 10 GiB guard holds the CPU width, not the proven width 2 it once got.
    monkeypatch.setattr(config, "native_backend_emit_broker_enabled", lambda: True)
    monkeypatch.setattr(workers, "_coordinator_rss_bytes", lambda: 600 * 1024**2)
    gib = 1024**3
    for budget, selected, width in (
        (10 * gib, 8, 8),   # (10 - 1) GiB / 512 MiB = 18 workers
        (10 * gib, 3, 3),   # never wider than the CPU/item width
        (3 * gib, 8, 4),    # 2 GiB beside the 1 GiB coordinator floor
        (2 * gib, 8, 2),
        (gib, 8, 2),        # no room for one modeled worker: proven width
    ):
        monkeypatch.setenv(workers.WORKER_TREE_BUDGET_ENV, str(budget))
        assert config.compiled_native_safe_jobs(selected) == width, budget
    # A coordinator larger than the floor is charged at its live RSS.
    monkeypatch.setattr(workers, "_coordinator_rss_bytes", lambda: 5 * gib)
    monkeypatch.setenv(workers.WORKER_TREE_BUDGET_ENV, str(10 * gib))
    assert config.compiled_native_safe_jobs(16) == 9
    # Without RSS observation the proven width stays.
    monkeypatch.setattr(workers, "_coordinator_rss_bytes", lambda: 0)
    assert config.compiled_native_safe_jobs(8) == 2


def test_native_emit_rejects_foreign_or_reused_paths_and_keeps_oversized_lane(tmp_path, monkeypatch):
    monkeypatch.setattr(workers, "own_worker_prefixes", lambda: [["/owned/pcc1"]])
    monkeypatch.setattr(workers, "native_backend_emit_broker_enabled", lambda: True)
    command, path, _ = _manifest(tmp_path, 0, 39)
    with pytest.raises(workers.FrontendWorkerContractError, match="owner mismatch"):
        workers.resource_tasks_for_commands([command.replace("/owned/pcc1", "/foreign")])
    with pytest.raises(workers.FrontendWorkerContractError, match="not private"):
        workers.resource_tasks_for_commands([command, command])
    oversized, _, _ = _manifest(tmp_path, 1, 39, "oversized")
    assert workers.resource_tasks_for_commands([oversized]) is None
    with pytest.raises(workers.FrontendWorkerContractError, match="mixed native emit size lanes"):
        workers.resource_tasks_for_commands([command, oversized])
    path.write_text("invalid\n")
    with pytest.raises(workers.FrontendWorkerContractError, match="one manifest"):
        workers.resource_tasks_for_commands([command])


def test_emit_worker_publishes_only_owned_report_phases(tmp_path, monkeypatch):
    _, path, _ = _manifest(tmp_path, 0, 39)
    phases = []
    monkeypatch.setattr(resource, "publish_worker_resource", phases.append)
    monkeypatch.setenv(resource.RESOURCE_REPORT_ENV, str(path) + ".rss")
    def run(status):
        return emit.run_emit_batch_worker(
            str(path), manifest_version="pcc.self_backend.emit_batch.v1",
            emit_worker=lambda *_: status,
        )
    assert run(0) == 0
    assert phases == ["manifest", "complete"]
    phases.clear()
    assert run(1) == 1
    assert phases == ["manifest"]
    phases.clear()
    monkeypatch.setenv(resource.RESOURCE_REPORT_ENV, str(tmp_path / "parent.rss"))
    assert run(0) == 0
    assert phases == []
    monkeypatch.delenv(resource.RESOURCE_REPORT_ENV)
    assert run(0) == 0
    assert phases == []

def test_safe_manifest_lane_is_not_reclassified_by_utf8_file_size(tmp_path, monkeypatch):
    monkeypatch.setattr(workers, "own_worker_prefixes", lambda: [["/owned/pcc1"]])
    monkeypatch.setattr(workers, "native_backend_emit_broker_enabled", lambda: True)
    command, _, ir = _manifest(tmp_path, 0, 1)
    # The coordinator's lane is based on the original IR text length, which
    # can differ from encoded artifact bytes. Admission must count bytes but
    # cannot bypass the guarded pool just because the encoding is wider.
    ir.write_bytes(("界" * 800_000).encode("utf-8"))
    tasks = workers.resource_tasks_for_commands([command])
    assert tasks[0]["inputs"] == [2_400_000]
    assert tasks[0]["calibrate_before_peers"]


def test_guarded_broker_never_reenters_a_resource_owned_worker(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(workers, "sys", SimpleNamespace(
        implementation=SimpleNamespace(name="pcc")
    ))
    monkeypatch.setattr(workers, "own_worker_prefixes", lambda: [["/owned/pcc1"]])
    monkeypatch.setenv(workers.WORKER_TREE_BUDGET_ENV, str(1024**3))
    monkeypatch.setenv("PCC_WORKER_TREE_STATE_PATH", "/private/guard-state")
    monkeypatch.delenv(resource.RESOURCE_REPORT_ENV, raising=False)
    assert workers.native_backend_emit_broker_enabled()
    monkeypatch.setenv(resource.RESOURCE_REPORT_ENV, "/private/parent-report")
    assert not workers.native_backend_emit_broker_enabled()
    monkeypatch.delenv(resource.RESOURCE_REPORT_ENV)
    monkeypatch.delenv("PCC_WORKER_TREE_STATE_PATH")
    assert not workers.native_backend_emit_broker_enabled()
