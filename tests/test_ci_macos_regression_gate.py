from __future__ import annotations

import gzip
import importlib.util
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from types import SimpleNamespace

import pytest

from tests.ci_validation_support import has_only_validation_plan_dependency


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "ci_macos_regression_gate", ROOT / "scripts/ci_macos_regression_gate.py",
)
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


def _reports(nodes):
    rows = [
        {"event": "start", "collect_only": False},
        {"event": "collected", "nodeids": nodes},
    ]
    rows += [{"event": "report", "nodeid": node, "when": when, "outcome": "passed"}
             for node in nodes for when in ("setup", "call", "teardown")]
    rows.append({"event": "finish", "exitstatus": 0,
                 "testscollected": len(nodes), "testsfailed": 0})
    return rows


def _write_reports(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def test_exact_passed_nodes_are_execution_evidence(tmp_path):
    nodes = ["sample.py::test_one", "sample.py::test_two[pcc0]"]
    path = tmp_path / "live.jsonl"
    _write_reports(path, _reports(nodes))
    assert gate.verify_execution_report(path, nodes) == nodes


@pytest.mark.parametrize("mutation", [
    "collect-only", "deselected", "missing-node", "skipped", "xfail",
    "no-call", "no-teardown", "no-finish", "failed-exit", "duplicate-call",
])
def test_incomplete_or_nonexecuted_gate_cannot_pass(tmp_path, mutation):
    nodes = ["sample.py::test_one"]
    rows = _reports(nodes)
    if mutation == "collect-only":
        rows[0]["collect_only"] = True
    elif mutation == "deselected":
        rows.insert(1, {"event": "deselected", "nodeids": nodes})
    elif mutation == "missing-node":
        rows[1]["nodeids"] = []
    elif mutation == "skipped":
        rows[3]["outcome"] = "skipped"
    elif mutation == "xfail":
        rows[3]["wasxfail"] = "expected failure"
    elif mutation == "no-call":
        del rows[3]
    elif mutation == "no-teardown":
        del rows[4]
    elif mutation == "no-finish":
        rows.pop()
    elif mutation == "failed-exit":
        rows[-1]["exitstatus"] = 1
    else:
        rows.insert(4, dict(rows[3]))
    path = tmp_path / "live.jsonl"
    _write_reports(path, rows)
    with pytest.raises(AssertionError):
        gate.verify_execution_report(path, nodes)


@pytest.mark.parametrize("ending", [b"\n", b"\r\n"], ids=["lf", "crlf"])
def test_receipts_are_complete_compressed_and_exclude_native_artifacts(tmp_path, ending):
    work = tmp_path / "work" / "root-joins"
    work.mkdir(parents=True)
    original = (b"an exact failure traceback" + ending) * 100
    (work / "target.stderr").write_bytes(original)
    (work / "junit.xml").write_text("<testsuites />")
    (work / "program.out").write_bytes(b"native binary")
    (work / "program.ll").write_text("compiler IR")
    (work / "program.codegen.json").write_text("large compiler intermediate")
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    (runtime / "libpy_runtime_pcc_py.a").write_bytes(b"archive")
    gate.collect_evidence(tmp_path)
    evidence = tmp_path / "evidence"
    assert gzip.decompress((evidence / "root-joins/target.stderr.gz").read_bytes()) == original
    index = json.loads((evidence / "index.json").read_text())
    assert index["status"] == "COMPLETE"
    assert {row["source"] for row in index["files"]} == {
        "root-joins/target.stderr", "root-joins/junit.xml",
    }
    assert {row["artifact"] for row in index["files"]} == {
        "root-joins/target.stderr.gz", "root-joins/junit.xml.gz",
    }
    for row in index["files"]:
        assert row["sha256"] == gate._sha256(tmp_path / "work" / row["source"])


def test_evidence_limit_is_explicit_and_fails_closed(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    (work / "target.stderr").write_text("failure must not be silently truncated")
    monkeypatch.setattr(gate, "EVIDENCE_LIMIT", 1)
    with pytest.raises(AssertionError, match="Evidence exceeded"):
        gate.collect_evidence(tmp_path)
    index = json.loads((tmp_path / "evidence/index.json").read_text())
    assert index["status"] == "LIMIT_EXCEEDED"
    assert index["files"][0]["status"] == "OMITTED_EVIDENCE_LIMIT"
    assert index["files"][0]["sha256"] == gate._sha256(work / "target.stderr")
    assert not list((tmp_path / "evidence").rglob("*.gz"))


def test_pytest_command_clears_marker_defaults_and_disables_xdist(tmp_path, monkeypatch):
    seen = []

    def command(arguments, directory, environment):
        seen.append(arguments)
        directory.mkdir(parents=True)
        _write_reports(directory / "live.jsonl", _reports(["test.py::test_native[pcc0]"]))
        return 0

    monkeypatch.setattr(gate, "_command", command)
    assert gate._pytest_gate("smoke", ["test.py::test_native[pcc0]"], tmp_path, {})
    args = seen[0]
    assert args[args.index("-o") + 1] == "addopts="
    assert "-x" in args and "-n0" in args
    assert "--collect-only" not in args and "-m" not in args[3:]


def _workflow_job(workflow, name):
    body = workflow.split("  " + name + ":\n", 1)[1]
    next_job = re.search(r"(?m)^  [A-Za-z0-9_-]+:\n", body)
    return body[:next_job.start()] if next_job else body


_MACOS_STAGE1_STEPS = {
    "build": "Build current pcc1",
    "find": "Verify bound find with the existing pcc0 and pcc1 runtime",
    "evidence": "Preserve macOS bootstrap evidence",
}


def _workflow_step(job, name):
    # Stop at every sibling step, including unnamed uses/run steps. A property
    # on the next step must never satisfy this step's contract.
    matches = re.findall(
        r"(?ms)^      - name: " + re.escape(name) + r"\n.*?(?=^      - |\Z)", job,
    )
    assert len(matches) == 1, name
    return matches[0]


def _workflow_step_scalar(step, key):
    values = re.findall(r"(?m)^        " + re.escape(key) + r": (.+)$", step)
    assert len(values) == 1, key
    return values[0]


def _workflow_step_env(step):
    blocks = re.findall(r"(?m)^        env:\n((?:          [^\n]*\n)+)", step)
    assert len(blocks) == 1
    return [line.strip() for line in blocks[0].splitlines()
            if not line.lstrip().startswith("#")]


def _assert_macos_stage1_step_contracts(stage1):
    steps = {key: _workflow_step(stage1, name)
             for key, name in _MACOS_STAGE1_STEPS.items()}
    build, find, evidence = (steps[key] for key in ("build", "find", "evidence"))
    assert _workflow_step_scalar(build, "id") == "mac_stage1"
    assert not re.search(r"(?m)^        if:", build)
    assert _workflow_step_env(build) == [
        'PCC_PROFILE_COORDINATOR_MEMORY: "1"',
        'PCC_HOST_INDEXED_PROCESS_SPLIT: "1"',
        'PCC_MACHO_LINK_PHASE_EVENTS: "1"',
        'PCC_MAC_STAGE1_PRIOR_V4_REQUESTED: "${{ github.event_name == \'push\' && github.ref == \'refs/heads/main\' && github.run_attempt == \'1\' && ((((contains(github.event.head_commit.message, \'[mac-stage1-prior-v4]\') && contains(github.event.head_commit.message, \'[mac-stage1-prior-v4-backend-only]\')) || (contains(github.event.head_commit.message, \'[mac-stage1-prior-adaptive]\') && (contains(github.event.head_commit.message, \'[mac-stage1-prior-v4]\') || contains(github.event.head_commit.message, \'[mac-stage1-prior-v4-backend-only]\')))) && \'conflict\') || (contains(github.event.head_commit.message, \'[mac-stage1-prior-adaptive]\') && \'adaptive\') || (contains(github.event.head_commit.message, \'[mac-stage1-prior-v4-backend-only]\') && \'backend-only\') || (contains(github.event.head_commit.message, \'[mac-stage1-prior-v4]\') && \'1\')) || \'0\' }}"',
    ]
    assert _workflow_step_scalar(build, "run") == (
        "uv run --frozen --no-sync python scripts/ci_worker_size_prior_gate.py "
        "--out-dir build/worker-prior-gate --phase stage1")
    assert "PCC_HOST_INDEXED_PROCESS_SPLIT" not in stage1.replace(build, "", 1)
    assert "PCC_MAC_STAGE1_PRIOR_V4_REQUESTED" not in stage1.replace(build, "", 1)
    assert "PCC_HOST_INDEXED_PRIOR_V4" not in stage1

    # Only the post-Stage1 find qualification declares threading. It reuses
    # the admitted threaded runtime; it must not change the build/job env.
    assert _workflow_step_scalar(find, "id") == "bound_find"
    assert _workflow_step_scalar(find, "if") == (
        "${{ !cancelled() && needs.validation-plan.outputs.legacy == 'true' && "
        "steps.mac_stage1.outcome == 'success' }}")
    assert _workflow_step_scalar(find, "timeout-minutes") == "6"
    assert _workflow_step_env(find) == [
        'PCC_TEST_NO_NATIVE_PROVISIONING: "1"',
        'PCC_NO_AUTO_PCC1: "1"',
        'PCC_WITH_THREADS: "1"',
        'PCC_REFCOUNT_KIND: "atomic"',
        'PCC_PYTEST_AUTO_CLEAN: "0"',
        'UV_PYTHON_DOWNLOADS: "never"',
    ]
    assert _workflow_step_scalar(find, "run") == (
        "uv run --frozen --no-sync python scripts/ci_native_find_protocol.py "
        "--out-dir build/worker-prior-gate")
    assert "PCC_WITH_THREADS" not in stage1.replace(find, "", 1)

    assert _workflow_step_scalar(evidence, "id") == "qualification_evidence"
    assert _workflow_step_scalar(evidence, "if") == "always()"
    assert _workflow_step_scalar(evidence, "uses") == "actions/upload-artifact@v6"
    prior = _workflow_step(stage1, "Verify the new pcc1 on native prior worker shapes")
    assert _workflow_step_scalar(prior, "if") == (
        "${{ !cancelled() && needs.validation-plan.outputs.legacy == 'true' && "
        "steps.mac_stage1.outcome == 'success' && steps.stage1_export.outcome == 'success' && "
        "steps.stage1_bundle.outcome == 'success' }}")
    wheel = _workflow_step(stage1, "Build, install, and execute the native wheel")
    assert _workflow_step_scalar(wheel, "if") == (
        "${{ !cancelled() && needs.validation-plan.outputs.legacy == 'true' && "
        "steps.native_prior.outcome == 'success' && "
        "steps.bound_find.outcome == 'success' && "
        "steps.qualification_evidence.outcome == 'success' }}")
    assert (stage1.index(build) < stage1.index(prior) < stage1.index(find)
            < stage1.index(evidence) < stage1.index(wheel))
    assert "continue-on-error" not in stage1


@pytest.mark.parametrize("step, old, new", [
    pytest.param("evidence", "        id: qualification_evidence\n", "", id="missing-evidence-id"),
    pytest.param("evidence", "id: qualification_evidence", "id: wrong", id="wrong-evidence-id"),
    pytest.param("evidence", "        if: always()\n", "", id="missing-evidence-if"),
    pytest.param("evidence", "if: always()", "if: success()", id="wrong-evidence-if"),
    pytest.param("evidence", "        if: always()", "      - uses: wrong/action@v1\n        if: always()",
                 id="evidence-if-on-next-step"),
    pytest.param("build", "        id: mac_stage1\n", "", id="missing-build-id"),
    pytest.param("build", "id: mac_stage1", "id: wrong", id="wrong-build-id"),
    pytest.param("build", "        env:\n", "", id="missing-build-env"),
    pytest.param("build", '          PCC_PROFILE_COORDINATOR_MEMORY: "1"\n', "",
                 id="missing-build-memory-profile"),
    pytest.param("build", 'PCC_PROFILE_COORDINATOR_MEMORY: "1"',
                 'PCC_PROFILE_COORDINATOR_MEMORY: "0"', id="disabled-build-memory-profile"),
    pytest.param("build", 'PCC_HOST_INDEXED_PROCESS_SPLIT: "1"',
                 'PCC_HOST_INDEXED_PROCESS_SPLIT: "0"', id="wrong-build-env"),
    pytest.param("build", '          PCC_MACHO_LINK_PHASE_EVENTS: "1"\n', "",
                 id="missing-build-env-entry"),
    pytest.param("build", "        env:\n", "      - name: Wrong owner\n        env:\n",
                 id="build-env-on-next-step"),
    pytest.param("build", "--phase stage1", "--phase pcc1", id="wrong-build-phase"),
    pytest.param("build", "github.event_name == 'push'", "github.event_name != 'push'", id="prior-not-push-only"),
    pytest.param("build", "github.ref == 'refs/heads/main'", "github.ref != 'refs/heads/main'", id="prior-not-main-only"),
    pytest.param("build", "github.run_attempt == '1'", "github.run_attempt == '2'", id="prior-rerun-enabled"),
    pytest.param("build", "[mac-stage1-prior-v4]') && '1'", "[other-tag]') && '1'", id="wrong-prior-tag"),
    pytest.param("build", "&& '1')) || '0'", "&& '1')) || '1'", id="prior-default-on"),
    pytest.param("build", "[mac-stage1-prior-adaptive]') && 'adaptive'", "[other-tag]') && 'adaptive'",
                 id="wrong-adaptive-tag"),
    pytest.param("build", "[mac-stage1-prior-adaptive]') && (contains", "[other-tag]') && (contains",
                 id="adaptive-combination-not-conflict"),
    pytest.param("find", "        id: bound_find\n", "", id="missing-find-id"),
    pytest.param("find", "steps.mac_stage1.outcome == 'success'", "steps.mac_stage1.outcome == 'failure'",
                 id="wrong-find-admission"),
    pytest.param("find", "        env:\n", "", id="missing-find-env"),
    pytest.param("find", 'PCC_WITH_THREADS: "1"', 'PCC_WITH_THREADS: "0"', id="disabled-find-threads"),
    pytest.param("find", '          PCC_WITH_THREADS: "1"\n', "", id="missing-find-threads"),
])
def test_macos_stage1_step_contract_rejects_misbound_properties(step, old, new):
    workflow = (ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    stage1 = _workflow_job(workflow, "pcc1-package-parity")
    _assert_macos_stage1_step_contracts(stage1)
    original = _workflow_step(stage1, _MACOS_STAGE1_STEPS[step])
    assert original.count(old) == 1
    changed = stage1.replace(original, original.replace(old, new, 1), 1)
    with pytest.raises(AssertionError):
        _assert_macos_stage1_step_contracts(changed)


@pytest.mark.parametrize("mutation", [
    "job-threads", "build-threads", "other-step-threads", "duplicate-evidence", "early-evidence",
])
def test_macos_stage1_step_contract_rejects_scope_or_order_changes(mutation):
    workflow = (ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    stage1 = _workflow_job(workflow, "pcc1-package-parity")
    _assert_macos_stage1_step_contracts(stage1)
    build = _workflow_step(stage1, _MACOS_STAGE1_STEPS["build"])
    evidence = _workflow_step(stage1, _MACOS_STAGE1_STEPS["evidence"])
    if mutation == "job-threads":
        changed = stage1.replace('    env:\n', '    env:\n      PCC_WITH_THREADS: "1"\n', 1)
    elif mutation == "build-threads":
        changed = stage1.replace(build, build.replace(
            '        env:\n', '        env:\n          PCC_WITH_THREADS: "1"\n', 1), 1)
    elif mutation == "other-step-threads":
        changed = stage1 + '      - name: Other owner\n        env:\n          PCC_WITH_THREADS: "1"\n'
    elif mutation == "duplicate-evidence":
        changed = stage1 + evidence
    else:
        changed = stage1.replace(evidence, "", 1).replace(build, evidence + build, 1)
    assert changed != stage1
    with pytest.raises(AssertionError):
        _assert_macos_stage1_step_contracts(changed)


def test_workflow_keeps_stage1_configuration_and_evidence_separate():
    workflow = (ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    smoke = _workflow_job(workflow, "macos-pcc0-regressions-core")
    root_joins = _workflow_job(workflow, "macos-pcc0-root-joins")
    combined = _workflow_job(workflow, "macos-pcc0-regressions")
    stage1 = _workflow_job(workflow, "pcc1-package-parity")
    assert "runs-on: macos-15" in smoke
    assert "timeout-minutes: 25" in smoke and "--timeout 1200" in smoke
    assert "--auto-tree-rss-ceiling-bytes 4294967296" in smoke
    assert "--min-tree-rss-bytes 2147483648" in smoke
    assert "--darwin-preflight-reserve-bytes 536870912" in smoke
    assert "path: build/macos-regressions/evidence/" in smoke
    assert "actions/download-artifact" not in smoke + root_joins + combined + stage1
    for job, directory, profile in (
        (smoke, "macos-regressions", "default-core"),
        (root_joins, "macos-root-joins", "root-joins"),
    ):
        assert "runs-on: macos-15" in job
        assert "timeout-minutes: 25" in job and "--timeout 1200" in job
        assert "--auto-tree-rss-ceiling-bytes 4294967296" in job
        assert "--min-tree-rss-bytes 2147483648" in job
        assert "--darwin-preflight-reserve-bytes 536870912" in job
        assert job.count("--out-dir build/" + directory + " --profile " + profile) == 2
        assert "path: build/" + directory + "/evidence/" in job
        assert "/runtime/" not in job and "continue-on-error" not in job
        assert has_only_validation_plan_dependency(job)
    assert "name: macOS arm64 focused pcc0 native regressions" in combined
    assert "needs: [validation-plan, macos-pcc0-regressions-core, macos-pcc0-root-joins]" in combined
    assert "PCC_MACOS_CORE_RESULT: ${{ needs.macos-pcc0-regressions-core.result }}" in combined
    assert "PCC_MACOS_ROOT_JOINS_RESULT: ${{ needs.macos-pcc0-root-joins.result }}" in combined
    assert "--out-dir build/macos-regressions-aggregate --aggregate" in combined
    assert "if: always()" in combined and "continue-on-error" not in combined
    assert "path: build/macos-regressions-aggregate/qualification.json" in combined
    assert "run_process_tree_sample.py" not in combined
    assert "timeout-minutes: 200" in stage1
    assert 'PCC_BOOTSTRAP_STAGE_TIMEOUT: "7200"' in stage1
    assert 'PCC_BOOTSTRAP_AUTO_TREE_RSS_CEILING_BYTES: "4294967296"' in stage1
    assert 'PCC_BOOTSTRAP_MIN_TREE_RSS_BYTES: "2147483648"' in stage1
    assert 'PCC_BOOTSTRAP_HOST_MEMORY_RESERVE_BYTES: "536870912"' in stage1
    assert "PCC_BOOTSTRAP_MAX_TREE_RSS_BYTES:" not in stage1
    _assert_macos_stage1_step_contracts(stage1)
    assert workflow.count("PCC_MAC_STAGE1_PRIOR_V4_REQUESTED:") == 1
    assert "PCC_HOST_INDEXED_PRIOR_V4:" not in workflow
    assert "ci_macos_regression_gate" not in stage1
    assert has_only_validation_plan_dependency(smoke)
    assert "--profile float-doc" not in smoke + stage1
    assert "build/macos-float-doc" not in smoke + stage1
    for path in (
        "tests/python/test_os_error_constructors.py",
        "tests/python/test_native_open_errno.py",
        "tests/python/test_native_open_pathlike.py",
        "tests/python/test_owned_fdopen_provider.py",
    ):
        assert workflow.count('      - "' + path + '"') == 2


def test_oserror_gate_names_all_pcc0_native_programs_in_default_profile():
    assert "oserror" in gate.PROFILES["default"]
    assert dict(gate.GATES)["oserror"] == (
        "tests/python/test_os_error_constructors.py::"
        "test_os_error_constructor_native_five_gc[pcc0]",
        "tests/python/test_native_open_errno.py::"
        "test_open_errno_native_five_gc[pcc0]",
        "tests/python/test_native_open_pathlike.py::"
        "test_native_open_accepts_pathlike_like_cpython",
    )


def test_oserror_gate_rejects_missing_pathlike_execution(tmp_path):
    nodes = dict(gate.GATES)["oserror"]
    path = tmp_path / "live.jsonl"
    _write_reports(path, _reports(list(nodes[:-1])))
    with pytest.raises(AssertionError):
        gate.verify_execution_report(path, nodes)


def test_root_join_gate_names_the_five_original_pcc0_witnesses(tmp_path):
    nodes = dict(gate.GATES)["root-joins"]
    assert nodes == tuple(gate.OWNERSHIP_NODE + "[pcc0-" + name + "]" for name in (
        "typed-list-unbox", "typed-loop-unbox", "typed-comprehension-unbox",
        "original-direct-payload", "original-valuebox",
    ))
    assert gate.PROFILES["root-joins"] == ("runtime-build", "root-joins")
    environment = {
        "GITHUB_SHA": "a" * 40, "GITHUB_RUN_ID": "123", "GITHUB_RUN_ATTEMPT": "2",
        "PCC_MACOS_CORE_RESULT": "success", "PCC_MACOS_ROOT_JOINS_RESULT": "success",
    }
    receipt = gate.aggregate_profiles(tmp_path / "pass", environment)
    assert receipt["status"] == "PASS"
    assert receipt["source_commit"] == "a" * 40 and receipt["run_attempt"] == "2"
    assert set(receipt["profiles"]) == {"macos-pcc0-regressions-core", "macos-pcc0-root-joins"}
    assert all(row["status"] == "PASS" for row in receipt["profiles"].values())
    for owner, key in (("macos-pcc0-regressions-core", "PCC_MACOS_CORE_RESULT"),
                       ("macos-pcc0-root-joins", "PCC_MACOS_ROOT_JOINS_RESULT")):
        for result in (None, "failure", "skipped", "cancelled"):
            bad = dict(environment)
            if result is None:
                del bad[key]
            else:
                bad[key] = result
            out = tmp_path / (owner + "-" + str(result))
            with pytest.raises(AssertionError, match="both independent Mac pcc0 profiles"):
                gate.aggregate_profiles(out, bad)
            receipt = json.loads((out / "qualification.json").read_text())
            assert receipt["status"] == "FAIL"
            assert receipt["profiles"][owner]["status"] == ("FAIL" if result == "failure" else "UNRUN")
    with pytest.raises(AssertionError, match="missing exact source/run/attempt"):
        gate.aggregate_profiles(tmp_path / "invalid-identity", dict(environment, GITHUB_SHA=""))
    receipt = json.loads((tmp_path / "invalid-identity/qualification.json").read_text())
    assert receipt["status"] == "FAIL"


def test_failed_gate_stops_before_runtime_build_and_marks_remaining_unrun(tmp_path, monkeypatch):
    monkeypatch.setattr(gate.sys, "platform", "darwin")
    monkeypatch.setattr(gate.platform, "machine", lambda: "arm64")
    monkeypatch.delenv("PCC_TEST_COMPILER", raising=False)
    calls = []

    def fail(name, nodes, out, environment):
        calls.append(name)
        raise AssertionError("original clock failure")

    monkeypatch.setattr(gate, "_pytest_gate", fail)
    with pytest.raises(AssertionError, match="original clock failure"):
        gate.run(tmp_path)
    assert calls == ["clock"]
    receipt = json.loads((tmp_path / "work/qualification.json").read_text())
    assert receipt["status"] == "FAIL"
    assert receipt["profile"] == "default"
    assert receipt["scope"] == "host pcc0 self/off emitted execution; Stage1 is a separate job"
    assert receipt["clock_scope"] == "real host/native clock epoch; simulated suspend; emitted native worker-state reader"
    assert set(receipt["gates"]) == set(gate.PROFILES["default"])
    assert receipt["gates"]["clock"]["status"] == "FAIL"
    assert all(row["status"] == "NOT_RUN" for name, row in receipt["gates"].items() if name != "clock")
    assert receipt["gates"]["root-joins"]["expected_nodes"] == list(dict(gate.GATES)["root-joins"])
    assert receipt["gates"]["oserror"]["expected_nodes"] == list(dict(gate.GATES)["oserror"])


def test_command_receipt_and_native_child_receive_the_same_guard_budget(tmp_path, monkeypatch):
    environment = {
        "PCC_WORKER_TREE_BUDGET_BYTES": str(5 * 1024**3 // 2),
        "PCC_WORKER_TREE_STATE_PATH": str(tmp_path / "supervisor.worker-rss.tsv"),
    }
    seen = []

    def child(command, **kwargs):
        seen.append(kwargs["env"])
        return gate.subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(gate.subprocess, "run", child)
    assert gate._command(["native-worker"], tmp_path / "native", environment) == 0
    receipt = json.loads((tmp_path / "native/command.json").read_text())
    assert seen == [environment]
    assert receipt["worker_memory_guard"] == environment


FLOAT_DOC_NODES = {
    "float-protocol": (
        "tests/python/test_native_float_protocol.py::"
        "test_float_protocol_native_five_gc[pcc0]",
    ),
    "class-docstrings": (
        "tests/python/test_native_class_docstrings.py::"
        "test_class_docstrings_native_five_gc[pcc0]",
    ),
    "float-callback-cleanup": (
        "tests/python/test_native_float_callback_movement.py::"
        "test_canonical_float_callback_cleanup[pcc0]",
    ),
}


def _mock_macos(monkeypatch):
    monkeypatch.setattr(gate.sys, "platform", "darwin")
    monkeypatch.setattr(gate.platform, "machine", lambda: "arm64")
    monkeypatch.delenv("PCC_TEST_COMPILER", raising=False)


def _mock_runtime_build(monkeypatch, calls):
    # No PCC import, compilation, runtime provisioning or native execution.
    def command(arguments, directory, environment):
        assert arguments[1:3] == ["-m", "pcc.frontends.python.owned_runtime_build"]
        assert environment["PCC_WITH_THREADS"] == "1"
        assert environment["PCC_REFCOUNT_KIND"] == "atomic"
        assert environment["PCC_RUNTIME_BUILD"] == "owned"
        calls.append("runtime-build")
        archive = Path(arguments[arguments.index("--output") + 1])
        archive.parent.mkdir(parents=True)
        archive.write_bytes(b"mock archive, never executable")
        Path(str(archive) + ".provenance.json").write_text("{}")
        Path(str(archive) + ".capi_syms").write_text("mock_symbol\n")
        return 0

    def verify(archive, *, threads):
        assert threads is True
        return archive, {
            "target_triple": "arm64-apple-darwin", "member_count": 1,
            "members": [{"runtime_build_config": {"threads": True, "refcount": "atomic"},
                         "codegen_checksum": "mock-codegen"}],
        }

    monkeypatch.setattr(gate, "_command", command)
    monkeypatch.setitem(gate.sys.modules, "tests.runtime_fixture_provenance",
                        SimpleNamespace(_verified_test_runtime_archive=verify))


def test_profiles_preserve_default_order_and_bind_only_three_float_doc_nodes(tmp_path, monkeypatch):
    assert gate.PROFILES == {
        "default": (
            "clock", "runtime-build", "gc-sweep", "oserror", "time", "native-worker-clock",
            "worker-handles", "root-joins",
        ),
        "default-core": (
            "clock", "runtime-build", "gc-sweep", "oserror", "time", "native-worker-clock",
            "worker-handles",
        ),
        "root-joins": ("runtime-build", "root-joins"),
        "float-doc": (
            "runtime-build", "float-protocol", "class-docstrings", "float-callback-cleanup",
        ),
        "indexed-split": (
            "indexed-worker-lifetime", "indexed-split", "indexed-handoff-closure",
        ),
    }
    assert {name: dict(gate.GATES)[name] for name in FLOAT_DOC_NODES} == FLOAT_DOC_NODES
    assert (gate.PROFILES["default-core"] + gate.PROFILES["root-joins"][1:]
            == gate.PROFILES["default"])
    _mock_macos(monkeypatch)
    for profile in ("default-core", "root-joins"):
        calls = []
        out = tmp_path / profile
        _mock_runtime_build(monkeypatch, calls)

        def execute(name, nodes, directory, environment):
            calls.append(name)
            assert nodes == dict(gate.GATES)[name]
            assert directory == out
            if name != "clock":
                archive = str(out / "runtime/libpy_runtime_pcc_py.a")
                assert environment["PCC_RUNTIME_ARCHIVE"] == archive
                assert environment["PCC_THREADED_RUNTIME_ARCHIVE"] == archive
                assert environment["PCC_TEST_NO_NATIVE_PROVISIONING"] == "1"
            return list(nodes)

        monkeypatch.setattr(gate, "_pytest_gate", execute)
        gate.run(out, profile)
        assert calls == list(gate.PROFILES[profile])
        receipt = json.loads((out / "work/qualification.json").read_text())
        assert receipt["status"] == "PASS" and receipt["profile"] == profile
        assert set(receipt["gates"]) == set(gate.PROFILES[profile])
        assert all(row["status"] == "PASS" for row in receipt["gates"].values())
        for name in gate.PROFILES[profile]:
            if name != "runtime-build":
                assert receipt["gates"][name]["executed_nodes"] == list(dict(gate.GATES)[name])
        runtime = json.loads((out / "work/runtime-build/runtime-identity.json").read_text())
        assert runtime["config"] == {"threads": True, "refcount": "atomic"}


def test_float_doc_profile_builds_own_runtime_and_executes_exact_nodes(tmp_path, monkeypatch):
    _mock_macos(monkeypatch)
    calls = []
    _mock_runtime_build(monkeypatch, calls)

    def execute(name, nodes, out, environment):
        calls.append(name)
        assert nodes == FLOAT_DOC_NODES[name]
        assert out == tmp_path
        archive = str(tmp_path / "runtime/libpy_runtime_pcc_py.a")
        assert environment["PCC_RUNTIME_ARCHIVE"] == archive
        assert environment["PCC_THREADED_RUNTIME_ARCHIVE"] == archive
        for key, value in {
            "PCC_WITH_THREADS": "1", "PCC_REFCOUNT_KIND": "atomic",
            "PCC_RUNTIME_BUILD": "owned", "PCC_RUNTIME_CC": "pcc",
            "PCC_RUNTIME_HIGH": "py", "PCC_PYTHON_IR_PASSES": "off",
            "PCC_SELF_LINK": "pcc", "PCC_SELF_OBJ": "pcc",
            "PCC_IR_TO_OBJ_EMITTER": "pcc", "PCC_NO_AUTO_PCC1": "1",
            "PCC_TEST_COMPILER_STRICT": "1", "PCC_TEST_NO_NATIVE_PROVISIONING": "1",
        }.items():
            assert environment[key] == value
        assert "LC_ALL" not in environment
        return list(nodes)

    monkeypatch.setattr(gate, "_pytest_gate", execute)
    gate.run(tmp_path, profile="float-doc")
    assert calls == list(gate.PROFILES["float-doc"])
    receipt = json.loads((tmp_path / "work/qualification.json").read_text())
    assert receipt["profile"] == "float-doc" and receipt["status"] == "PASS"
    assert set(receipt["gates"]) == set(gate.PROFILES["float-doc"])
    assert "clock_scope" not in receipt
    assert "without collector-selection telemetry" in receipt["collector_scope"]
    assert "direct and threaded single-collector execution with CPython" in receipt["collector_scope"]
    for name, nodes in FLOAT_DOC_NODES.items():
        assert receipt["gates"][name] == {
            "status": "PASS", "expected_nodes": list(nodes), "executed_nodes": list(nodes),
        }
    identity = json.loads((tmp_path / "work/runtime-build/runtime-identity.json").read_text())
    assert identity["config"] == {"threads": True, "refcount": "atomic"}
    assert identity["archive_sha256"] == gate._sha256(tmp_path / "runtime/libpy_runtime_pcc_py.a")


@pytest.mark.parametrize("failed", ("runtime-build", *FLOAT_DOC_NODES))
def test_float_doc_failure_marks_later_gates_not_run(tmp_path, monkeypatch, failed):
    _mock_macos(monkeypatch)
    calls = []
    _mock_runtime_build(monkeypatch, calls)
    if failed == "runtime-build":
        def fail_build(*args):
            calls.append("runtime-build")
            return 1
        monkeypatch.setattr(gate, "_command", fail_build)

    def execute(name, nodes, out, environment):
        calls.append(name)
        if name == failed:
            raise AssertionError("selected float/doc gate failed")
        return list(nodes)

    monkeypatch.setattr(gate, "_pytest_gate", execute)
    with pytest.raises(AssertionError):
        gate.run(tmp_path, profile="float-doc")
    order = list(gate.PROFILES["float-doc"])
    index = order.index(failed)
    assert calls == order[:index + 1]
    receipt = json.loads((tmp_path / "work/qualification.json").read_text())
    assert receipt["status"] == "FAIL"
    for position, name in enumerate(order):
        expected = "PASS" if position < index else "FAIL" if position == index else "NOT_RUN"
        assert receipt["gates"][name]["status"] == expected
        assert receipt["gates"][name]["expected_nodes"] == list(FLOAT_DOC_NODES.get(name, ()))
        if position >= index:
            assert "executed_nodes" not in receipt["gates"][name]


def test_unknown_profile_fails_before_platform_checks_or_any_work(tmp_path, monkeypatch):
    monkeypatch.setattr(gate.sys, "platform", "not-darwin")
    out = tmp_path / "must-not-exist"
    with pytest.raises(ValueError, match="unknown Mac regression profile"):
        gate.run(out, profile="unknown")
    assert not out.exists()


@pytest.mark.parametrize("collect", (False, True))
def test_cli_rejects_unknown_profile_before_run_or_collection(tmp_path, monkeypatch, collect):
    monkeypatch.setattr(gate, "run", lambda *args, **kwargs: pytest.fail("run was reached"))
    monkeypatch.setattr(gate, "collect_evidence", lambda *args: pytest.fail("collection was reached"))
    arguments = ["--out-dir", str(tmp_path / "absent"), "--profile", "unknown"]
    if collect:
        arguments.append("--collect-evidence")
    with pytest.raises(SystemExit) as error:
        gate.main(arguments)
    assert error.value.code == 2
    assert not (tmp_path / "absent").exists()


@pytest.mark.parametrize("profile", ("default", "float-doc", "indexed-split"))
def test_cli_selects_profile_without_changing_default(tmp_path, monkeypatch, profile):
    seen = []
    monkeypatch.setattr(gate, "run", lambda out, **kwargs: seen.append((out, kwargs)))
    arguments = ["--out-dir", str(tmp_path)]
    if profile != "default":
        arguments += ["--profile", profile]
    assert gate.main(arguments) == 0
    assert seen == [(tmp_path.resolve(), {"profile": profile})]
    if profile == "default":
        for extra in ("default-core", "root-joins"):
            assert gate.main(["--out-dir", str(tmp_path), "--profile", extra]) == 0
            assert seen[-1] == (tmp_path.resolve(), {"profile": extra})
        combined = []
        monkeypatch.setattr(gate, "aggregate_profiles", lambda out, env: combined.append((out, env)))
        assert gate.main(["--out-dir", str(tmp_path), "--aggregate"]) == 0
        assert combined == [(tmp_path.resolve(), gate.os.environ)]
        assert len(seen) == 3
        with pytest.raises(SystemExit) as error:
            gate.main(["--out-dir", str(tmp_path), "--aggregate", "--collect-evidence"])
        assert error.value.code == 2 and len(combined) == 1


def test_float_cleanup_receipt_is_collected_complete(tmp_path):
    work = tmp_path / "work/float-callback-cleanup/tests"
    work.mkdir(parents=True)
    original = json.dumps({
        "status": "PASS",
        "executions": [
            {"execution_mode": "direct", "status": "PASS"},
            {"execution_mode": "threaded", "status": "PASS"},
        ],
    }) + "\n"
    (work / "float-callback-cleanup.json").write_text(original)
    (work / "program.out").write_bytes(b"native binary must remain on runner")
    gate.collect_evidence(tmp_path)
    evidence = tmp_path / "evidence"
    path = evidence / "float-callback-cleanup/tests/float-callback-cleanup.json.gz"
    assert gzip.decompress(path.read_bytes()) == (work / "float-callback-cleanup.json").read_bytes()
    index = json.loads((evidence / "index.json").read_text())
    assert index["status"] == "COMPLETE"
    assert [row["source"] for row in index["files"]] == [
        "float-callback-cleanup/tests/float-callback-cleanup.json",
    ]


def test_float_doc_workflow_is_independent_bounded_and_triggered():
    workflow = (ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    job = _workflow_job(workflow, "macos-pcc0-float-doc-regressions")
    assert "runs-on: macos-15" in job
    assert "timeout-minutes: 25" in job and "--timeout 1200" in job
    assert "--auto-tree-rss-ceiling-bytes 4294967296" in job
    assert "--min-tree-rss-bytes 2147483648" in job
    assert "--darwin-preflight-reserve-bytes 536870912" in job
    assert job.count("--out-dir build/macos-float-doc --profile float-doc") == 2
    assert "path: build/macos-float-doc/evidence/" in job
    assert "name: macos-pcc0-float-doc-receipts" in job
    assert "retention-days: 7" in job and "compression-level: 0" in job
    assert job.count("if: always()") == 2
    assert has_only_validation_plan_dependency(job) and "actions/download-artifact" not in job
    assert "env -u LC_ALL" not in job
    assert "build/macos-regressions" not in job and "build/bootstrap" not in job
    assert "--profile float-doc" not in _workflow_job(workflow, "macos-pcc0-regressions")
    assert "--profile float-doc" not in _workflow_job(workflow, "pcc1-package-parity")
    for name in FLOAT_DOC_NODES:
        path = FLOAT_DOC_NODES[name][0].split("::", 1)[0]
        assert workflow.count('      - "' + path + '"') == 2


INDEXED_SPLIT_NODES = {
    "indexed-worker-lifetime": (
        "tests/python/test_worker_resource_plan.py::"
        "test_failure_retires_running_peers_and_does_not_launch_tail",
        "tests/python/test_worker_resource_plan.py::"
        "test_progressive_retry_drains_peers_then_restores_concurrency[fresh-parent]",
        "tests/python/test_worker_resource_plan.py::"
        "test_progressive_retry_drains_peers_then_restores_concurrency[retired-parent-rss]",
        "tests/python/test_worker_resource_plan.py::"
        "test_ready_unknown_head_drains_peer_before_exclusive_calibration",
    ),
    "indexed-split": (
        "tests/python/test_indexed_process_split_real.py::"
        "test_real_split_and_unsplit_match_complete_objects",
    ),
    "indexed-handoff-closure": (
        "tests/python/test_indexed_handoff_closed_world.py::"
        "test_handoff_provider_closed_world_aarch64",
    ),
}


@pytest.mark.parametrize("change", ("none", "missing-fresh", "missing-retired", "reordered"))
def test_indexed_lifetime_receipt_requires_both_progressive_variants(tmp_path, change):
    expected = list(INDEXED_SPLIT_NODES["indexed-worker-lifetime"])
    actual = list(expected)
    if change == "missing-fresh":
        del actual[1]
    elif change == "missing-retired":
        del actual[2]
    elif change == "reordered":
        actual[1], actual[2] = actual[2], actual[1]
    path = tmp_path / "live.jsonl"
    _write_reports(path, _reports(actual))
    if change == "none":
        assert gate.verify_execution_report(path, expected) == expected
    else:
        with pytest.raises(AssertionError, match="missing/reordered gates"):
            gate.verify_execution_report(path, expected)


def test_indexed_split_profile_runs_exact_real_nodes_without_runtime_build(tmp_path, monkeypatch):
    _mock_macos(monkeypatch)
    calls = []
    monkeypatch.setattr(gate, "_command", lambda *args: pytest.fail("runtime build was reached"))
    monkeypatch.setenv("PCC_WORKER_TREE_BUDGET_BYTES", "2147483648")
    monkeypatch.setenv("PCC_WORKER_TREE_STATE_PATH", str(tmp_path / "tree-state.tsv"))

    def execute(name, nodes, out, environment):
        calls.append(name)
        assert nodes == INDEXED_SPLIT_NODES[name]
        assert out == tmp_path
        assert environment["PCC_HOST_INDEXED_PROCESS_SPLIT"] == "0"
        assert environment["PCC_TEST_NO_NATIVE_PROVISIONING"] == "1"
        assert environment["PCC_NO_AUTO_PCC1"] == "1"
        assert environment["PCC_TEST_COMPILER_STRICT"] == "1"
        assert environment["PCC_WORKER_TREE_BUDGET_BYTES"] == "2147483648"
        assert environment["PCC_WORKER_TREE_STATE_PATH"] == str(tmp_path / "tree-state.tsv")
        return list(nodes)

    monkeypatch.setattr(gate, "_pytest_gate", execute)
    gate.run(tmp_path, profile="indexed-split")
    assert calls == list(gate.PROFILES["indexed-split"]) == list(INDEXED_SPLIT_NODES)
    assert {name: dict(gate.GATES)[name] for name in calls} == INDEXED_SPLIT_NODES
    receipt = json.loads((tmp_path / "work/qualification.json").read_text())
    assert receipt["status"] == "PASS" and receipt["profile"] == "indexed-split"
    assert "no native helper execution, runtime or GC qualification" in receipt["scope"]
    assert "collector_scope" not in receipt and "clock_scope" not in receipt
    for name, nodes in INDEXED_SPLIT_NODES.items():
        assert receipt["gates"][name] == {
            "status": "PASS", "expected_nodes": list(nodes), "executed_nodes": list(nodes),
        }


@pytest.mark.parametrize("failed", tuple(INDEXED_SPLIT_NODES))
def test_indexed_split_failure_stops_later_gates(tmp_path, monkeypatch, failed):
    _mock_macos(monkeypatch)
    calls = []
    monkeypatch.setattr(gate, "_command", lambda *args: pytest.fail("runtime build was reached"))

    def execute(name, nodes, out, environment):
        calls.append(name)
        if name == failed:
            raise AssertionError("selected indexed gate failed")
        return list(nodes)

    monkeypatch.setattr(gate, "_pytest_gate", execute)
    with pytest.raises(AssertionError, match="selected indexed gate failed"):
        gate.run(tmp_path, profile="indexed-split")
    order = list(INDEXED_SPLIT_NODES)
    index = order.index(failed)
    assert calls == order[:index + 1]
    receipt = json.loads((tmp_path / "work/qualification.json").read_text())
    assert receipt["status"] == "FAIL"
    for position, name in enumerate(order):
        expected = "PASS" if position < index else "FAIL" if position == index else "NOT_RUN"
        assert receipt["gates"][name]["status"] == expected
        if position >= index:
            assert "executed_nodes" not in receipt["gates"][name]


def test_indexed_receipts_are_retained_without_assembly_or_objects(tmp_path):
    work = tmp_path / "work/indexed-split/tests"
    work.mkdir(parents=True)
    names = ("indexed-process-split.json", "indexed-handoff-closed-world.json")
    for name in names:
        (work / name).write_text('{"status": "PASS"}\n')
    (work / "module.pco").write_bytes(b"owned object stays on runner")
    (work / "provider.ll").write_text("real IR stays on runner")
    gate.collect_evidence(tmp_path)
    index = json.loads((tmp_path / "evidence/index.json").read_text())
    assert index["status"] == "COMPLETE"
    assert {row["source"] for row in index["files"]} == {
        "indexed-split/tests/" + name for name in names
    }
    for name in names:
        actual = tmp_path / "evidence/indexed-split/tests" / (name + ".gz")
        assert gzip.decompress(actual.read_bytes()) == (work / name).read_bytes()


def test_indexed_split_workflow_is_independent_of_macos_stage1_opt_in():
    workflow = (ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    job = _workflow_job(workflow, "macos-pcc0-indexed-split")
    stage1 = _workflow_job(workflow, "pcc1-package-parity")
    other = _workflow_job(workflow, "other-platform-native-wheel")
    assert "runs-on: macos-15" in job
    assert "timeout-minutes: 25" in job and "--timeout 1200" in job
    assert "--auto-tree-rss-ceiling-bytes 4294967296" in job
    assert "--min-tree-rss-bytes 2147483648" in job
    assert "--darwin-preflight-reserve-bytes 536870912" in job
    assert job.count("--out-dir build/macos-indexed-split --profile indexed-split") == 2
    assert "path: build/macos-indexed-split/evidence/" in job
    assert "name: macos-pcc0-indexed-split-receipts" in job
    assert job.count("if: always()") == 2
    assert has_only_validation_plan_dependency(job) and "actions/download-artifact" not in job
    assert "env -u LC_ALL" not in job
    assert has_only_validation_plan_dependency(stage1)
    assert stage1.count('PCC_HOST_INDEXED_PROCESS_SPLIT: "1"') == 1
    _assert_macos_stage1_step_contracts(stage1)
    assert 'PCC_BOOTSTRAP_STAGE_TIMEOUT: "7200"' in stage1
    assert "timeout-minutes: 200" in stage1
    assert "PCC_HOST_INDEXED_PROCESS_SPLIT" not in other
    assert has_only_validation_plan_dependency(other)
    for name in ("indexed-split", "indexed-handoff-closure"):
        path = INDEXED_SPLIT_NODES[name][0].split("::", 1)[0]
        assert workflow.count('      - "' + path + '"') == 2



def _handoff_xdist_reports(directory, nodes):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "target.stdout").write_text(
        f"created: 6/6 workers\n6 workers [{len(nodes)} items]\n"
        "scheduling tests via LoadGroupScheduling\n")
    rows = _reports(nodes)
    rows[0].update(override_ini=[], inifile=str(ROOT / "pyproject.toml"),
                   markexpr="not integration", keyword="")
    # Model successful pytest9 subreports without conflating them with main tests.
    rows.insert(3, {"event": "report", "nodeid": nodes[0],
                    "when": "call", "outcome": "passed"})
    _write_reports(directory / "live.jsonl", rows)
    xml = ET.Element("testsuites")
    suite = ET.SubElement(xml, "testsuite", tests=str(len(nodes) + 1))
    for node in nodes:
        ET.SubElement(suite, "testcase", {
            "classname": "tests.python.test_pipeline_indexed_handoff.HandoffContractTests",
            "name": node.rsplit("::", 1)[1],
        })
    ET.ElementTree(xml).write(directory / "junit.xml")
    return rows, xml


def test_handoff_census_includes_both_production_v4_regressions():
    nodes = gate._handoff_expected_nodes()
    assert len(nodes) == len(set(nodes)) == 31
    assert nodes == sorted(nodes)
    prefix = gate.HANDOFF_TEST + "::HandoffContractTests::"
    assert {
        prefix + "test_production_v4_writer_is_accepted_with_both_scaffold_modes",
        prefix + "test_obsolete_libpython_field_is_rejected_even_with_matching_digest",
    }.issubset(nodes)


def test_handoff_default_xdist_keeps_project_options_and_collects_real_evidence(tmp_path, monkeypatch):
    _mock_macos(monkeypatch)
    monkeypatch.setenv("PYTEST_ADDOPTS", "-n0 -o addopts=")
    monkeypatch.setenv("LC_ALL", "test-locale-must-not-propagate")
    monkeypatch.setattr(gate, "version", lambda name: "recorded-" + name)
    commands = []

    def command(arguments, directory, environment):
        commands.append(arguments)
        assert environment["PYTEST_ADDOPTS"] == ""
        assert "LC_ALL" not in environment
        assert environment["PCC_PYTEST_AUTO_CLEAN"] == "0"
        assert environment["PCC_NO_AUTO_PCC1"] == "1"
        assert environment["PCC_TEST_NO_NATIVE_PROVISIONING"] == "1"
        _handoff_xdist_reports(directory, gate._handoff_expected_nodes())
        return 0

    monkeypatch.setattr(gate, "_command", command)
    assert gate.main(["--out-dir", str(tmp_path), "--handoff-xdist"]) == 0
    args, = commands
    assert args[:6] == ["uv", "run", "--frozen", "pytest", "-x", "-vv"]
    assert args[-1] == "tests/python/test_pipeline_indexed_handoff.py"
    assert not any(arg in {"-o", "--override-ini", "-c", "--dist"}
                   or arg.startswith(("-n", "--numprocesses", "--dist=", "addopts=")) for arg in args)
    receipt = json.loads((tmp_path / "work/handoff-xdist/result.json").read_text())
    assert receipt["status"] == "PASS" and receipt["worker_count"] == 6
    assert receipt["scheduler"] == "loadgroup" and len(receipt["executed_nodes"]) == 31
    assert receipt["extra_successful_call_reports"] == 1
    assert receipt["test_sha256"] == gate._sha256(ROOT / gate.HANDOFF_TEST)
    assert receipt["uv_lock_sha256"] == gate._sha256(ROOT / "uv.lock")
    assert receipt["versions"] == {name: "recorded-" + name for name in ("pytest", "pytest-xdist", "execnet")}


@pytest.mark.parametrize("change", (
    "no-workers", "partial-collection", "wrong-scheduler", "override-defaults",
    "wrong-config", "collect-only", "missing-call", "missing-teardown", "failed-subreport",
    "xfail", "missing-finish", "duplicate-junit", "skipped-junit",
))
def test_handoff_default_xdist_rejects_missing_or_weakened_execution(tmp_path, change):
    nodes = [gate.HANDOFF_TEST + "::HandoffContractTests::test_one"]
    rows, xml = _handoff_xdist_reports(tmp_path, nodes)
    stdout = tmp_path / "target.stdout"
    if change == "no-workers":
        stdout.write_text(stdout.read_text().replace("created: 6/6 workers", "created: 5/5 workers"))
    elif change == "partial-collection":
        stdout.write_text(stdout.read_text().replace("6 workers [1 items]", "collecting: 5/6 workers"))
    elif change == "wrong-scheduler":
        stdout.write_text(stdout.read_text().replace("LoadGroupScheduling", "LoadScheduling"))
    elif change == "override-defaults":
        rows[0]["override_ini"] = ["addopts="]
    elif change == "wrong-config":
        rows[0]["inifile"] = "/dev/null"
    elif change == "collect-only":
        rows[0]["collect_only"] = True
    elif change == "missing-call":
        rows = [row for row in rows if row.get("when") != "call"]
    elif change == "missing-teardown":
        rows = [row for row in rows if row.get("when") != "teardown"]
    elif change == "failed-subreport":
        rows[3]["outcome"] = "failed"
    elif change == "xfail":
        rows[3]["wasxfail"] = "must not become a pass"
    elif change == "missing-finish":
        rows.pop()
    elif change == "duplicate-junit":
        ET.SubElement(xml[0], "testcase", dict(xml[0][0].attrib))
    else:
        ET.SubElement(xml[0][0], "skipped")
    _write_reports(tmp_path / "live.jsonl", rows)
    ET.ElementTree(xml).write(tmp_path / "junit.xml")
    with pytest.raises((AssertionError, ValueError)):
        gate.verify_handoff_xdist(tmp_path, nodes)


def test_handoff_default_xdist_preserves_failure_logs_and_receipt(tmp_path, monkeypatch):
    _mock_macos(monkeypatch)
    monkeypatch.setattr(gate, "version", lambda name: "recorded-" + name)
    monkeypatch.setattr(gate, "_command", lambda *args: 3)
    with pytest.raises(AssertionError, match="default-xdist pytest failed"):
        gate.run_handoff_xdist(tmp_path)
    receipt = json.loads((tmp_path / "work/handoff-xdist/result.json").read_text())
    assert receipt["status"] == "FAIL" and receipt["returncode"] == 3
    assert "executed_nodes" not in receipt


def test_handoff_default_xdist_workflow_is_bounded_without_stage1_dependency():
    workflow = (ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    job = _workflow_job(workflow, "macos-pcc0-indexed-split")
    step = job.split("      - name: Verify handoff contracts", 1)[1].split("      - name:", 1)[0]
    assert "--timeout 300" in step
    assert "--auto-tree-rss-ceiling-bytes 4294967296" in step
    assert "--min-tree-rss-bytes 2147483648" in step
    assert "--darwin-preflight-reserve-bytes 536870912" in step
    assert "--out-dir build/macos-indexed-split --handoff-xdist" in step
    assert "work/handoff-xdist-supervisor/result.json" in step
    assert job.index("--handoff-xdist") < job.index("--profile indexed-split")
    assert "timeout-minutes: 25" in job
    assert workflow.count('      - "tests/python/test_pipeline_indexed_handoff.py"') == 2
    assert has_only_validation_plan_dependency(_workflow_job(workflow, "pcc1-package-parity"))


SWEEP_NATIVE = (
    "tests/python/test_gc0_candidate_revalidation.py::"
    "test_native_candidate_revalidation_preserves_current_roots_and_resurrection",
    "tests/python/test_gc_cycle_weakref_sync_native.py::test_gc_cycle_weakref_sync_native[pcc0]",
    "tests/python/test_gc0_late_weakref_native.py::"
    "test_gc0_late_weakref_owned_native[host-pcc0-probe0]",
)
SWEEP_HOST = (
    *("tests/python/test_gc0_weakref_batch.py::" + name for name in (
        "test_directory_invalidation_visits_only_the_dying_targets_refs",
        "test_directory_stays_exact_through_callback_reentry_and_ref_deaths",
        "test_batch_and_late_clear_leave_only_records_a_later_death_retires",
        "test_gc0_batch_requires_stopped_world_before_touching_refs",
    )),
    "tests/python/test_gc0_weakref_batch.py::"
    "test_all_candidate_targets_clear_before_callback_and_dead_weakref_is_silent",
    "tests/python/test_gc0_weakref_batch.py::"
    "test_counted_queue_holds_survive_callbacks_dropping_refs_and_mutating_chain",
)


def test_gc_sweep_gate_selects_live_single_collector_contracts():
    nodes = dict(gate.GATES)["gc-sweep"]
    assert gate.GC_SWEEP_NATIVE_NODES == SWEEP_NATIVE
    assert gate.GC_SWEEP_HOST_NODES == SWEEP_HOST
    assert nodes == SWEEP_NATIVE + SWEEP_HOST
    assert len(set(nodes)) == len(nodes)
    assert all((ROOT / node.split("::")[0]).is_file() for node in nodes)
    assert gate.PROFILES["default"][:3] == ("clock", "runtime-build", "gc-sweep")
    assert "gc-sweep" not in gate.PROFILES["float-doc"] + gate.PROFILES["indexed-split"]


def _gc_sweep_reports(directory, nodes):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "target.stdout").write_text(
        f"created: 6/6 workers\n6 workers [{len(nodes)} items]\n"
        "scheduling tests via LoadGroupScheduling\n")
    rows = _reports(list(nodes))
    rows[0].update(override_ini=[], inifile=str(ROOT / "pyproject.toml"),
                   markexpr="integration or not integration", keyword="")
    _write_reports(directory / "live.jsonl", rows)
    return rows


def test_gc_sweep_command_keeps_default_xdist_and_owned_runtime(tmp_path, monkeypatch):
    nodes = dict(gate.GATES)["gc-sweep"]
    environment = {
        "PCC_RUNTIME_ARCHIVE": "/admitted/libpy_runtime_pcc_py.a",
        "PCC_THREADED_RUNTIME_ARCHIVE": "/admitted/libpy_runtime_pcc_py.a",
        "PCC_TEST_NO_NATIVE_PROVISIONING": "1",
        "PCC_WITH_THREADS": "1", "PCC_REFCOUNT_KIND": "atomic",
        "PCC_WORKER_TREE_BUDGET_BYTES": "2147483648",
        "PCC_WORKER_TREE_STATE_PATH": str(tmp_path / "tree-state.tsv"),
        "PYTEST_ADDOPTS": "-n0 -o addopts=",
    }
    seen = []

    def command(arguments, directory, actual_environment):
        seen.append(arguments)
        assert actual_environment == dict(environment, PYTEST_ADDOPTS="", PCC_PYTEST_AUTO_CLEAN="0")
        _gc_sweep_reports(directory, nodes)
        return 0

    monkeypatch.setattr(gate, "_command", command)
    assert gate._pytest_gate("gc-sweep", nodes, tmp_path, environment) == list(nodes)
    args, = seen
    assert args[:7] == [gate.sys.executable, "-m", "pytest", "-x", "-m",
                        "integration or not integration", "--color=no"]
    assert args[-len(nodes):] == list(nodes)
    assert not any(arg in {"-o", "--override-ini", "-c", "--dist", "--collect-only"}
                   or arg.startswith(("-n", "--numprocesses", "--dist=", "addopts=")) for arg in args)
    assert environment["PYTEST_ADDOPTS"] == "-n0 -o addopts="


@pytest.mark.parametrize("change", (
    "no-workers", "partial-collection", "wrong-scheduler", "override-defaults",
    "wrong-config", "wrong-markers",
))
def test_gc_sweep_rejects_weakened_xdist_defaults(tmp_path, change):
    nodes = list(dict(gate.GATES)["gc-sweep"])
    rows = _gc_sweep_reports(tmp_path, nodes)
    stdout = tmp_path / "target.stdout"
    if change == "no-workers":
        stdout.write_text(stdout.read_text().replace("created: 6/6 workers", "created: 5/5 workers"))
    elif change == "partial-collection":
        stdout.write_text(stdout.read_text().replace(f"6 workers [{len(nodes)} items]", "collecting: 5/6 workers"))
    elif change == "wrong-scheduler":
        stdout.write_text(stdout.read_text().replace("LoadGroupScheduling", "LoadScheduling"))
    elif change == "override-defaults":
        rows[0]["override_ini"] = ["addopts="]
    elif change == "wrong-config":
        rows[0]["inifile"] = "/dev/null"
    else:
        rows[0]["markexpr"] = "not integration"
    _write_reports(tmp_path / "live.jsonl", rows)
    with pytest.raises(AssertionError):
        gate.verify_gc_sweep_xdist(tmp_path, nodes)


@pytest.mark.parametrize("fail_gc", (False, True))
def test_default_profile_runs_gc_after_verified_runtime_and_stops_on_failure(tmp_path, monkeypatch, fail_gc):
    _mock_macos(monkeypatch)
    calls = []
    _mock_runtime_build(monkeypatch, calls)

    def execute(name, nodes, out, environment):
        calls.append(name)
        if name == "gc-sweep":
            assert calls == ["clock", "runtime-build", "gc-sweep"]
            archive = str(tmp_path / "runtime/libpy_runtime_pcc_py.a")
            assert environment["PCC_RUNTIME_ARCHIVE"] == archive
            assert environment["PCC_THREADED_RUNTIME_ARCHIVE"] == archive
            assert environment["PCC_WITH_THREADS"] == "1"
            assert environment["PCC_REFCOUNT_KIND"] == "atomic"
            assert environment["PCC_TEST_NO_NATIVE_PROVISIONING"] == "1"
            assert nodes == SWEEP_NATIVE + SWEEP_HOST
            if fail_gc:
                raise AssertionError("original GC sweep failure")
        return list(nodes)

    monkeypatch.setattr(gate, "_pytest_gate", execute)
    if fail_gc:
        with pytest.raises(AssertionError, match="original GC sweep failure"):
            gate.run(tmp_path)
        assert calls == ["clock", "runtime-build", "gc-sweep"]
    else:
        gate.run(tmp_path)
        assert calls == list(gate.PROFILES["default"])
    receipt = json.loads((tmp_path / "work/qualification.json").read_text())
    assert receipt["status"] == ("FAIL" if fail_gc else "PASS")
    assert receipt["gates"]["gc-sweep"]["status"] == receipt["status"]
    assert receipt["gates"]["gc-sweep"]["native_case_count"] == len(SWEEP_NATIVE)
    assert receipt["gates"]["gc-sweep"]["host_case_count"] == len(SWEEP_HOST)
    assert receipt["gates"]["runtime-build"]["status"] == "PASS"
    if fail_gc:
        assert all(receipt["gates"][name]["status"] == "NOT_RUN"
                   for name in gate.PROFILES["default"][3:])
        assert "executed_nodes" not in receipt["gates"]["gc-sweep"]
    else:
        assert receipt["gates"]["gc-sweep"]["executed_nodes"] == list(dict(gate.GATES)["gc-sweep"])


def test_gc_receipts_are_retained_without_native_artifacts(tmp_path):
    work = tmp_path / "work/gc-sweep/tests"
    work.mkdir(parents=True)
    names = ["ownership-regression.json", "native.json", "gc0-late-weakref-owned.json",
             "candidate-revalidation.json"]
    for name in names:
        (work / name).write_text('{"returncode": 0}\n')
    (work / "sweep_verdict.out").write_bytes(b"native executable stays on runner")
    gate.collect_evidence(tmp_path)
    index = json.loads((tmp_path / "evidence/index.json").read_text())
    assert index["status"] == "COMPLETE"
    assert {row["source"] for row in index["files"]} == {"gc-sweep/tests/" + name for name in names}
    for name in names:
        assert gzip.decompress((tmp_path / "evidence/gc-sweep/tests" / (name + ".gz")).read_bytes()) == (
            work / name).read_bytes()


def test_gc_workflow_triggers_cover_fixtures_and_keep_existing_job_budgets():
    workflow = (ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    for path in (
        *dict.fromkeys(node.split("::")[0] for node in SWEEP_NATIVE + SWEEP_HOST),
        "tests/python/fixtures/gc0_late_weakref.py",
        "tests/python/owned_regression_support.py",
        "tests/owned_c_execution.py",
        "tests/runtime_fixture_provenance.py",
        "pcc/**",
    ):
        assert workflow.count('      - "' + path + '"') == 2
    assert all(not marker in workflow for marker in (
        "test_gc_tracing_sweep_verdict", "gc_tracing_pending_verdict",
        "test_freestanding_gc_tracing_sweep_collector", "test_gc_relocation_sweep_verdict",
    ))
    job = _workflow_job(workflow, "macos-pcc0-regressions-core")
    assert "timeout-minutes: 25" in job and "--timeout 1200" in job
    assert "--auto-tree-rss-ceiling-bytes 4294967296" in job
    assert "--min-tree-rss-bytes 2147483648" in job
    assert "--darwin-preflight-reserve-bytes 536870912" in job
    assert job.count("--out-dir build/macos-regressions --profile default-core") == 2
    root_job = _workflow_job(workflow, "macos-pcc0-root-joins")
    assert root_job.count("--out-dir build/macos-root-joins --profile root-joins") == 2
    assert "timeout-minutes: 25" in root_job and "--timeout 1200" in root_job


def test_indexed_handoff_closure_requires_exact_darwin_arm64_host(tmp_path, monkeypatch):
    import ast
    from tests import conftest as repository_gates
    from scripts.ci_validation_run import campaign_status

    node = INDEXED_SPLIT_NODES["indexed-handoff-closure"][0]
    path, function_name = node.split("::")
    source = ast.parse((ROOT / path).read_text())
    function = next(item for item in source.body
                    if isinstance(item, ast.FunctionDef) and item.name == function_name)
    markers = [mark for mark in function.decorator_list
               if isinstance(mark, ast.Call) and ast.unparse(mark.func) == "pytest.mark.pcc_gate"]
    assert len(markers) == 1, "ordinary collection needs the exact host prerequisite"
    assert not markers[0].args
    declaration = {keyword.arg: ast.literal_eval(keyword.value) for keyword in markers[0].keywords}
    assert declaration == {"platforms": ("darwin",), "machines": ("arm64",)}
    # The actual execution's host assertion remains mandatory too.
    assert isinstance(function.body[0], ast.Assert)
    assert ast.unparse(function.body[0].test) == "sys.platform == 'darwin' and platform.machine() == 'arm64'"
    assert "indexed-handoff-closure" in gate.PROFILES["indexed-split"]
    assert dict(gate.GATES)["indexed-handoff-closure"] == (node,)

    # These are gate-policy controls, not fabricated executions on a Mac.
    marker = SimpleNamespace(name="pcc_gate", args=(), kwargs=declaration)
    item = SimpleNamespace(iter_markers=lambda name: iter([marker]) if name == "pcc_gate" else iter(()))
    for host, machine, admitted in (
        ("linux", "x86_64", False), ("linux", "aarch64", False),
        ("darwin", "x86_64", False), ("win32", "AMD64", False),
        ("darwin", "arm64", True),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(repository_gates, "_gate_sys", SimpleNamespace(platform=host))
            patch.setattr(repository_gates, "_gate_platform", SimpleNamespace(machine=lambda: machine))
            assert (repository_gates._pcc_gate_blocked_reason(item) is None) is admitted

    # The Source lane must preserve an unavailable node as UNRUN, and
    # the dedicated gate must never accept a collection/deselection as PASS.
    row = {"nodeid": node, "status": "UNRUN_PREREQUISITE"}
    assert campaign_status({"batches": [], "unrun": [row], "lane_count": 1}) == "INCOMPLETE_UNRUN"
    reports = _reports([node])
    reports.insert(1, {"event": "deselected", "nodeids": [node]})
    path = tmp_path / "live.jsonl"
    _write_reports(path, reports)
    with pytest.raises(AssertionError):
        gate.verify_execution_report(path, [node])
