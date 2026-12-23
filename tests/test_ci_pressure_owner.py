"""CI owner contracts, never a substitute for the six native pressure cases."""

from contextlib import contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from scripts import ci_bootstrap_partition as partition
from scripts import ci_pytest_markers as gate


def test_pressure_owner_collects_exactly_six_tests():
    nodes = [node + "@gc_pressure_native" for node in partition.PRESSURE_NODES]
    assert partition.partition_inventory(nodes, nodes, "pressure") == (nodes, nodes, [])
    for bad in (nodes[:-1], nodes + nodes[:1], nodes + ["tests/extra.py::test_extra"]):
        with pytest.raises(ValueError):
            partition.partition_inventory(bad, bad, "pressure")


def test_pressure_job_uses_one_windows_job_object(tmp_path, monkeypatch):
    from scripts import ci_windows_test_temp as temp_owner
    from scripts import platform_process_watchdog

    calls = []
    def run(command, **options):
        calls.append(command)
        assert options["timeout"] == 3600 and options["rss_limit"] == 17179869184
        assert options["env"]["PCC_WORKER_TREE_BUDGET_BYTES"] == "17179869184"
        assert command[:3] == [sys.executable, str(temp_owner.ROOT / "scripts/ci_windows_test_temp.py"), "pressure"]
        assert Path(command[3]).is_dir() and command[5] == "--"
        assert command[6:] == gate.execution_command(tmp_path, "integration", "pressure")
        receipt = tmp_path / "windows-test-temp/receipt.json"
        assert command[4] == str(receipt)
        receipt.parent.mkdir()
        receipt.write_text(json.dumps({"status": "PASS", "policy": "pressure", "scopes": ["pressure"]}))
        return {"command": command, "peak_tree_rss": 100, "seconds": 0.2}
    monkeypatch.setattr(platform_process_watchdog, "run", run)
    gate.run_guarded(tmp_path, "integration", {}, "windows-x86_64", partition="pressure")
    assert len(calls) == 1


def test_pressure_tests_use_only_the_archive_of_their_owner(tmp_path):
    env = {"PCC_RUNTIME_ARCHIVE": "ordinary.a", "PCC_THREADED_RUNTIME_ARCHIVE": "ordinary.a",
           "PCC_TEST_COMPILER": "pcc1", "PCC_MARKER_REPORT_DIR": "outer"}
    before = dict(env)
    pressure = gate.pressure_test_environment(tmp_path, env)
    assert env == before
    archive = str(tmp_path / "runtime/libpy_runtime_pcc_py.a")
    assert pressure == dict(
        PCC_TEST_COMPILER="pcc1", PCC_RUNTIME_ARCHIVE=archive, PCC_THREADED_RUNTIME_ARCHIVE=archive,
        PCC_MARKER_REPORT_DIR=str(tmp_path), PCC_TEST_COMPILER_LOG=str(tmp_path / "pcc1-routing.jsonl"),
        PCC_RUNTIME_GC_STRESS_EVERY="3", PCC_GC_PRESSURE_NATIVE="1", PCC_TEST_COMPILER_HASH_INPUTS="1")


def test_explicit_pressure_build_does_not_mutate_test_or_worker_environment():
    original = {"PCC_RUNTIME_ARCHIVE": "ordinary", "PCC_THREADED_RUNTIME_ARCHIVE": "ordinary",
                "PCC_TEST_COMPILER": "pcc1", "PCC_PLATFORM_TEST_COMPILER": "pcc1",
                "PCC_CURRENT_PCC1": "pcc1", "PCC_REQUIRE_CURRENT_PCC1": "1",
                "PCC_TEST_COMPILER_LOG": "native.jsonl", "PCC_TEST_COMPILER_STRICT": "1",
                "PCC_TEST_COMPILER_ROUTED": "1", "PCC_TEST_COMPILER_HASH_INPUTS": "1",
                "PCC_TEST_NO_NATIVE_PROVISIONING": "1",
                "PCC_WORKER_TREE_BUDGET_BYTES": "2147483648", "PCC_RUNTIME_BUILD_JOBS": "2",
                "PCC_WORKER_DEADLINE_MONOTONIC": "123.0"}
    before = dict(original)
    build = gate.pressure_build_environment(original)
    assert original == before
    assert build["PCC_TEST_NO_NATIVE_PROVISIONING"] == "0"
    assert build["PCC_RUNTIME_GC_STRESS_EVERY"] == "3" and build["PCC_NO_AUTO_PCC1"] == "1"
    assert not any(name in build for name in ("PCC_RUNTIME_ARCHIVE", "PCC_THREADED_RUNTIME_ARCHIVE",
                   "PCC_TEST_COMPILER", "PCC_CURRENT_PCC1", "PCC_PLATFORM_TEST_COMPILER",
                   "PCC_TEST_COMPILER_LOG", "PCC_TEST_COMPILER_STRICT", "PCC_TEST_COMPILER_ROUTED"))
    assert "PCC_TEST_COMPILER_HASH_INPUTS" not in build
    for name in ("PCC_RUNTIME_BUILD_JOBS", "PCC_WORKER_TREE_BUDGET_BYTES", "PCC_WORKER_DEADLINE_MONOTONIC"):
        assert build[name] == original[name]


def test_marker_rejects_inherited_pressure_hashing_before_any_admission(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", {"PCC_TEST_COMPILER_HASH_INPUTS": "1"})
    args = SimpleNamespace(marker="integration", partition="bootstrap", in_place=True,
                           platform="linux-x86_64", out=tmp_path / "report")
    with pytest.raises(ValueError, match="inherited pressure configuration"):
        gate.run(args)


def _routing_rows(compiler, runtime):
    from tests import pcc1_route
    from tests.python.test_gc_pressure_native import PROGRAM

    compiler.write_bytes(b"inert compiler fixture, never executed")
    runtime.parent.mkdir(parents=True, exist_ok=True)
    runtime.write_bytes(b"inert runtime fixture, never executed")
    directory = compiler.parent / "tmp/fixture"
    directory.mkdir(parents=True, exist_ok=True)
    source, helper, output = (directory / name for name in ("pressure.py", "guards.o", "pressure"))
    source.write_text(PROGRAM)
    helper.write_bytes(b"inert guard object")
    output.write_bytes(b"inert output, never executed")
    identity = {"route": "native", "kind": "compile_python", "compiler": str(compiler),
                "runtime_archive": str(runtime), "invocation": "123:0",
                "test": partition.PRESSURE_NODES[0] + " (setup)",
                "inputs": pcc1_route._compile_inputs(compiler, runtime, source, [helper]),
                "output_path": str(output)}
    return [dict(identity, event="attempt"), dict(identity, event="complete", outcome="passed", returncode=0,
                inputs_after=deepcopy(identity["inputs"]), output=pcc1_route._file_identity(output))]


def test_pressure_routing_requires_exact_completed_native_compile(tmp_path):
    path, compiler, runtime = tmp_path / "pcc1-routing.jsonl", tmp_path / "pcc1", tmp_path / "pressure.a"
    rows = _routing_rows(compiler, runtime)
    def write(value):
        path.write_text("".join(json.dumps(row) + "\n" for row in value))
    write(rows)
    assert gate.verify_pressure_routing(path, compiler, runtime, fixture_root=tmp_path / "tmp")["status"] == "PASS"
    corruptions = [rows[:1], rows + rows, [rows[0], dict(rows[1], outcome="failed")],
                   [rows[0], dict(rows[1], invocation="other")],
                   [rows[0], dict(rows[1], runtime_archive="ordinary.a")],
                   [rows[0], dict(rows[1], route="host")]]
    for bad in corruptions:
        write(bad)
        with pytest.raises(ValueError):
            gate.verify_pressure_routing(path, compiler, runtime, fixture_root=tmp_path / "tmp")
    for key in ("compiler", "runtime", "source"):
        bad = deepcopy(rows)
        bad[1]["inputs_after"][key]["sha256"] = "0" * 64
        write(bad)
        with pytest.raises(ValueError, match="inputs changed"):
            gate.verify_pressure_routing(path, compiler, runtime, fixture_root=tmp_path / "tmp")
    for item in (rows[0]["inputs"]["source"], rows[0]["inputs"]["objects"][0], rows[1]["output"]):
        write(rows)
        file = Path(item["path"])
        before = file.read_bytes()
        file.write_bytes(before + b"changed")
        with pytest.raises(ValueError, match="bytes changed"):
            gate.verify_pressure_routing(path, compiler, runtime, fixture_root=tmp_path / "tmp")
        file.write_bytes(before)
    bad = deepcopy(rows)
    bad[1]["output"]["path"] = str(tmp_path / "outside")
    write(bad)
    with pytest.raises(ValueError, match="output identity"):
        gate.verify_pressure_routing(path, compiler, runtime, fixture_root=tmp_path / "tmp")


def test_optional_native_input_identity_does_not_reject_missing_negative_input(tmp_path):
    from tests import pcc1_route

    missing = tmp_path / "missing"
    row = pcc1_route._compile_inputs(missing, missing, missing, [missing])
    assert row["source"] == {"path": str(missing), "sha256": None}
    assert row["objects"] == [row["source"]]


@pytest.mark.parametrize("failure", [None, "source-commit", "source-hash", "source-missing",
                                    "source-dirty", "lease", "platform", "manifest-digest",
                                    "lock", "build", "provenance", "tests", "mutate"])
def test_pressure_owner_keeps_build_and_tests_inside_existing_lock(tmp_path, monkeypatch, failure):
    """Only inert files and subprocess seams; no PCC compilation in this contract."""
    from scripts import bootstrap_platform, file_lock
    from tests import runtime_fixture_provenance

    root, directory = tmp_path / "repo", tmp_path / "report"
    root.mkdir()
    directory.mkdir()
    compiler, original_runtime = root / "pcc1", root / "ordinary.a"
    compiler.write_bytes(b"inert compiler")
    original_runtime.write_bytes(b"ordinary runtime must survive")
    original_bytes = original_runtime.read_bytes()
    manifest_source = {"commit": "a" * 40, "source_sha256": "b" * 64, "clean_commit": True}
    source = dict(manifest_source, source_file_count=1588,
                  source_scope="compiler-runtime-headers-build-harness-v1")
    lease = {"repository": "allstoalls/pcc", "run_id": 123, "run_attempt": 1}
    manifest = {"source": manifest_source, "producer": lease, "platform": "linux-x86_64", "target": "host-target",
                "paths": {"compiler": "pcc1", "runtime": "ordinary.a"},
                "files": {p.name: {"sha256": gate.digest(p)} for p in (compiler, original_runtime)}}
    if failure == "source-commit":
        manifest_source["commit"] = "c" * 40
    elif failure == "source-hash":
        manifest_source["source_sha256"] = "c" * 64
    elif failure == "source-missing":
        del manifest_source["source_sha256"]
    elif failure == "source-dirty":
        source["clean_commit"] = False
    elif failure == "lease":
        manifest["producer"] = dict(lease, run_attempt=2)
    elif failure == "platform":
        manifest["platform"] = "linux-aarch64"
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest))
    runtime = directory / "runtime/libpy_runtime_pcc_py.a"
    env = {"PCC_CI_STAGE1_MANIFEST": str(path), "PCC_CI_STAGE1_MANIFEST_SHA256": gate.digest(path),
           "PCC_TEST_COMPILER": str(compiler), "PCC_RUNTIME_ARCHIVE": str(runtime),
           "PCC_THREADED_RUNTIME_ARCHIVE": str(runtime), "PCC_RUNTIME_GC_STRESS_EVERY": "3",
           "PCC_GC_PRESSURE_NATIVE": "1", "PCC_TEST_NO_NATIVE_PROVISIONING": "1",
           "PCC_RUNTIME_BUILD_JOBS": "2", "PCC_WORKER_TREE_BUDGET_BYTES": "2147483648"}
    monkeypatch.setattr(os, "environ", env)
    if failure == "manifest-digest":
        path.write_text(json.dumps(dict(manifest, claim="changed bytes, same identity")))
    monkeypatch.setattr(gate, "ROOT", root)
    monkeypatch.setattr(bootstrap_platform, "source_identity", lambda: source)
    monkeypatch.setattr(gate, "host_platform", lambda: "linux-x86_64")
    monkeypatch.setattr(gate, "workflow_lease", lambda: lease)
    held, calls = [], []
    @contextmanager
    def lock(lock_path, *, blocking):
        assert lock_path == root / "build/.pcc-performance.lock" and blocking is False
        if failure == "lock":
            raise OSError("lock busy")
        held.append(True)
        try:
            yield
        finally:
            held.pop()
    monkeypatch.setattr(file_lock, "exclusive_file_lock", lock)
    def run(command, **options):
        assert held and "timeout" not in options
        calls.append(command)
        if "pcc.frontends.python.owned_runtime_build" in command:
            assert command[command.index("--target") + 1] == manifest["target"]
            assert command[command.index("--runtime-dir") + 1] == str(root / "pcc/runtime")
            assert options["env"]["PCC_TEST_NO_NATIVE_PROVISIONING"] == "0"
            assert options["env"]["PCC_RUNTIME_BUILD_JOBS"] == "2"
            assert options["env"]["PCC_WORKER_TREE_BUDGET_BYTES"] == "2147483648"
            if failure == "build":
                raise subprocess.CalledProcessError(1, command)
            runtime.parent.mkdir()
            runtime.write_bytes(b"inert pressure archive")
            Path(str(runtime) + ".provenance.json").write_text('{"contract_fixture": true}')
            Path(str(runtime) + ".capi_syms").write_text("symbols\n")
        else:
            assert command[-1] == partition.PRESSURE_MODULE and "-x" in command
            assert options["env"] == env and env["PCC_TEST_NO_NATIVE_PROVISIONING"] == "1"
            if failure == "tests":
                raise subprocess.CalledProcessError(1, command)
            if failure == "mutate":
                runtime.write_bytes(b"changed archive")
    monkeypatch.setattr(gate.subprocess, "run", run)
    checks = []
    def verify(archive, *, threads):
        assert held and threads is True and archive == runtime
        checks.append(archive)
        if failure == "provenance":
            raise ValueError("wrong pressure build configuration")
        return runtime, {"contract_fixture": True}
    monkeypatch.setattr(runtime_fixture_provenance, "_verified_test_runtime_archive", verify)
    monkeypatch.setattr(gate, "summarize", lambda *a: {"status": "PASS", "selected_count": 6})
    def verify_routing(path, admitted_compiler, admitted_runtime, *, fixture_root):
        assert held and path == directory / "pcc1-routing.jsonl"
        assert admitted_compiler == compiler and admitted_runtime == runtime
        assert fixture_root == gate.fixture_directory(directory)
        return {"status": "PASS"}
    monkeypatch.setattr(gate, "verify_pressure_routing", verify_routing)
    if failure:
        with pytest.raises((OSError, ValueError, subprocess.CalledProcessError)):
            gate.execute_pressure_owner(directory)
    else:
        gate.execute_pressure_owner(directory)
    receipt = json.loads((directory / "receipt.json").read_text())
    assert receipt["status"] == ("FAIL" if failure else "PASS")
    assert original_runtime.read_bytes() == original_bytes and not held
    assert receipt["source"] == source  # The full receipt is never projected away.
    if failure in ("source-commit", "source-hash", "source-missing", "source-dirty",
                   "lease", "platform", "manifest-digest"):
        assert receipt["build"] == receipt["tests"] == "UNRUN"
        assert not calls and not checks and not runtime.parent.exists()
    if failure == "lock":
        assert receipt["build"] == receipt["tests"] == "UNRUN"
        assert not calls and not checks
    elif failure in ("build", "provenance"):
        assert receipt["build"] == "FAIL" and receipt["tests"] == "UNRUN"
        assert len(calls) == 1
    elif failure in ("tests", "mutate"):
        assert receipt["build"] == "PASS" and receipt["tests"] == "FAIL"
        assert len(calls) == 2
    if failure is None:
        assert len(calls) == len(checks) == 2
        assert receipt["build"] == receipt["tests"] == "PASS"
        assert receipt["provenance"] == {"contract_fixture": True}


@pytest.mark.xdist_group(name="ci_marker_pytest_fixtures")
def test_real_six_workers_run_the_pressure_tests_and_strict_summary(tmp_path):
    """Execute miniature pytest bodies, not compiler/runtime/native proof."""
    corpus, out = tmp_path / "corpus", tmp_path / "report"
    out.mkdir()
    pressure = corpus / partition.PRESSURE_MODULE
    pressure.parent.mkdir(parents=True)
    (corpus / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\naddopts = "-n 6 --dist=loadgroup"\n'
        'markers = ["integration: native group"]\n')
    pressure.write_text(
        'import os, pytest\n@pytest.mark.integration\n@pytest.mark.xdist_group("gc_pressure_native")\n'
        '@pytest.mark.parametrize("backend,tracing", [(0,0),(1,0),(2,0),(3,0),(4,0),(4,1)])\n'
        'def test_pressure_executes_at_legal_gates_on_every_collector(backend, tracing):\n'
        '    assert os.environ["PCC_GC_PRESSURE_NATIVE"] == "1"\n')
    env = gate.pressure_test_environment(out, dict(os.environ, PYTHONPATH=str(gate.ROOT),
                                                   PCC_MARKER_PARTITION="pressure"))
    env.pop("PYTEST_ADDOPTS", None)
    result = subprocess.run(gate.marker_command(out, "integration", "pressure"), cwd=corpus, env=env,
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "created: 6/6 workers" in result.stdout and "LoadGroupScheduling" in result.stdout

    def summarize():
        return gate.summarize(out, "integration", "pressure")

    assert summarize()["status"] == "PASS" and summarize()["selected_count"] == 6
    live = out / "live.jsonl"
    events = [json.loads(line) for line in live.read_text().splitlines()]
    index = next(index for index, row in enumerate(events) if row["event"] == "report" and row["when"] == "call")
    def write_events(rows):
        live.write_text("".join(json.dumps(row) + "\n" for row in rows))
    for changes in ({"outcome": "skipped"}, {"wasxfail": "expected failure"}):
        rows = deepcopy(events)
        rows[index].update(changes)
        write_events(rows)
        assert summarize()["status"] == "PASS_WITH_GAPS"
    write_events(events[:index] + events[index + 1:])
    assert summarize()["status"] == "PASS_WITH_GAPS"
    for rows in (events[:-1] + [events[index], events[-1]],
                 [row for row in events if row["event"] != "report"]):
        write_events(rows)
        with pytest.raises(ValueError):
            summarize()
    write_events(events)
    inventory = out / "inventory-gw0.json"
    original = inventory.read_text()
    inventory.write_text("{}")
    with pytest.raises(ValueError, match="worker selection differs"):
        summarize()
    inventory.write_text(original)
    inventory.unlink()
    with pytest.raises(ValueError, match="all six worker inventories"):
        summarize()
