"""Negative source-owner models, including the exact #50 missing download.

No Mac host or native compiler is invoked by these tests. The fixture's eight
manifest owners and run identity are historical; the receipt writer and
negative aggregate are the actual implementations.
"""
from __future__ import annotations

import copy
import shutil
from types import SimpleNamespace

import pytest

from scripts import ci_validation_coverage as coverage
from scripts import ci_validation_native_inputs as native_inputs
from scripts import ci_validation_owners as owners
from scripts import ci_validation_plan as plan
from scripts import ci_validation_run as runner
from tests.test_ci_validation_platform_workflow import job, steps


CONTEXT = dict(repository="allstoalls/pcc", sha="bba390c27fdd7ed6a349b6c1f93c02e781dfb5d3",
               run_id="51699967999", run_attempt="1")
STAGE1 = "stage1-native-macos-arm64-" + CONTEXT["sha"] + "-1"
ARTIFACT = "coverage-shared-integration-macos-arm64-" + CONTEXT["sha"] + "-1"
MAC_HOST = coverage.HOSTS["macos-arm64"]
# Exact tracked obligations from #50, not inferred from a skipped pytest case.
HISTORICAL = (
    ("tests/python/test_macho_archive.py::test_parses_the_real_runtime_archive", ("macos-arm64",), ("cc",)),
    ("tests/python/test_macho_link_bodies_match_ld.py::test_every_function_body_matches_ld_r", ("macos-arm64",), ()),
    ("tests/python/test_macho_link_lossless.py::test_merging_runtime_members_loses_no_relocation", ("macos-arm64",), ()),
    ("tests/python/test_native_object_fastpath.py::test_packed_relocation_native_link_executes_under_all_collectors[pcc0]",
     ("linux-x86_64", "macos-arm64"), ()),
    ("tests/python/test_native_object_fastpath.py::test_packed_relocation_native_link_executes_under_all_collectors[pcc1]",
     ("linux-x86_64", "macos-arm64"), ()),
    ("tests/python/test_owned_dwarf_exec.py::test_real_python_source_runs_on_five_collectors_and_hits_native_breakpoint",
     ("macos-arm64",), ()),
    ("tests/python/test_owned_link_driver.py::test_owned_link_driver_large_relocations_execute_natively[pcc0]",
     ("macos-arm64",), ()),
    ("tests/python/test_owned_link_driver.py::test_owned_link_driver_large_relocations_execute_natively[pcc1]",
     ("macos-arm64",), ()),
)


@pytest.fixture
def historical(tmp_path, monkeypatch):
    root = tmp_path / "checkout"
    root.mkdir()
    manifest = {"schema": 1, "default_platform": "linux-x86_64", "overrides": [
        dict(domain="shared", lane="integration", nodeid=node, platforms=list(platforms),
             tools={platform: list(tools) if platform == "macos-arm64" else [] for platform in platforms})
        for node, platforms, tools in HISTORICAL
    ]}
    runner.save(root / owners.MANIFEST, manifest)
    _, manifest_sha = owners.read_manifest(root)
    source = dict(sha=CONTEXT["sha"], files={"fixture.py": "a" * 64}, sparse_omissions=[],
                  ownership_manifest=manifest, ownership_manifest_sha256=manifest_sha)
    env = {"GITHUB_" + name.upper(): value for name, value in CONTEXT.items()}
    monkeypatch.setattr(runner, "ROOT", root)
    monkeypatch.setattr(runner, "identity", lambda: copy.deepcopy(source))
    monkeypatch.setattr(owners, "host_context", lambda platform: (dict(CONTEXT), dict(MAC_HOST)))
    monkeypatch.setenv("PCC_CI_STAGE1_DOWNLOAD_OUTCOME", "failure")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    def forbidden(*args, **kwargs):
        pytest.fail("failed native download may not admit, collect, or run a test")
    monkeypatch.setattr(native_inputs, "admit", forbidden)
    monkeypatch.setattr(runner, "run_guard", forbidden)
    matrix = [dict(domain="shared", lane=lane) for lane in runner.LANES]
    extra = owners.additional_campaigns(["shared"], manifest)
    assert all(plan.requires_native_inputs(**row) for row in matrix)
    assert len(extra) == 1 and plan.requires_native_inputs("shared", "integration", platform="macos-arm64")
    plan_path = tmp_path / "validation-plan.json"
    runner.save(plan_path, dict(schema=1, context=CONTEXT, after=CONTEXT["sha"],
                                domains=["shared"], source=True, ownership_manifest_sha256=manifest_sha,
                                matrix={"include": matrix}, source_independent=False,
                                matrix_independent={"include": []}, source_native=True,
                                matrix_native={"include": matrix}, source_platform=True,
                                matrix_platform={"include": extra}, source_platform_host=False,
                                matrix_platform_host={"include": []}, source_platform_native=True,
                                matrix_platform_native={"include": extra}))
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    args = SimpleNamespace(domain="shared", lane="integration", platform="macos-arm64",
                           failed_stage1_download=STAGE1, stage1_bundle=None, java_managed_input=None,
                           out=artifacts / ARTIFACT)
    return SimpleNamespace(root=root, manifest=manifest, source=source, env=env,
                           plan_path=plan_path, artifacts=artifacts, args=args)


def result(model):
    return coverage.reconcile(model.plan_path, model.artifacts, root=model.root, environ=model.env)


def test_exact_historical_download_failure_keeps_eight_planned_unrun(historical):
    assert runner.run(historical.args) == 1
    directory = historical.args.out
    receipt = coverage.read(directory / "receipt.json")
    assert receipt["status"] == "UNRUN_PREREQUISITE"
    assert receipt["prerequisite"] == dict(kind="same-workflow-stage1-download", artifact=STAGE1,
                                           download_outcome="failure", availability="UNKNOWN")
    assert receipt["coverage"]["context"] == CONTEXT
    assert receipt["coverage"]["host"] == MAC_HOST
    assert receipt["batches"] == receipt["collections"] == receipt["unattempted"] == []
    assert len(receipt["collection_pending_modules"]) == 6
    assert "raw_union_count" not in receipt and "lane_count" not in receipt
    assert {path.name for path in directory.iterdir()} == {
        "receipt.json", "source-before.json", "source-after.json", "ownership-manifest.json"}
    assert [row["nodeid"] for row in receipt["unrun"]] == sorted(node for node, _, _ in HISTORICAL)
    report = result(historical)
    assert report["status"] == "FAIL"
    assert report["campaigns"] == [dict(domain="shared", lane="integration", platform="macos-arm64",
                                       runner="macos-15", artifact=ARTIFACT, status="UNRUN_PREREQUISITE",
                                       planned_nodes=8)]
    blocked = [row for row in report["unresolved"] if row["status"] == "UNRUN_PREREQUISITE"]
    assert report["obligations"] == blocked
    assert len(blocked) == 8 and all(row["scope"] == "manifest-planned-not-collected" for row in blocked)
    assert [row["nodeid"] for row in blocked] == sorted(node for node, _, _ in HISTORICAL)


def test_reconcile_coalesces_blocked_owners_with_default_authority(historical, monkeypatch):
    assert runner.run(historical.args) == 1
    # Model only the pre-validated successful default witnesses at the
    # reconciliation boundary. Existing raw campaign tests exercise their
    # real validators; this test isolates the new negative join logic.
    for lane in runner.LANES:
        path = historical.artifacts / f"coverage-shared-{lane}-linux-x86_64-{CONTEXT['sha']}-1"
        runner.save(path / "receipt.json", {"status": "PASS"})
    obligations = sorted(
        (dict(domain="shared", lane="integration", platform=platform, nodeid=node,
              tools=list(tools) if platform == "macos-arm64" else [])
         for node, platforms, tools in HISTORICAL for platform in platforms),
        key=lambda row: (row["nodeid"], row["platform"]))
    def successful_default(artifact, item, manifest, manifest_sha, current, source, root, *, receipt=None):
        assert item["platform"] == "linux-x86_64", "blocked receipt must never be accepted as a campaign"
        selected = obligations if item["lane"] == "integration" else []
        return dict(rows=[], partition={"obligations": selected}, artifact=artifact.name,
                    outcomes={row["nodeid"]: {"status": "PASS"} for row in selected
                              if row["platform"] == "linux-x86_64"})
    monkeypatch.setattr(coverage, "campaign", successful_default)
    report = result(historical)
    assert report["status"] == "FAIL"
    rows = report["obligations"]
    assert len(rows) == 10 and len({(row["platform"], row["nodeid"]) for row in rows}) == 10
    assert len(report["unresolved"]) == 8
    assert all(row["status"] == "UNRUN_PREREQUISITE" for row in report["unresolved"])
    assert sum(row["status"] == "PASS" and row["platform"] == "linux-x86_64" for row in rows) == 2
    assert not any(row["status"] == "PASS" and row["platform"] == "macos-arm64" for row in rows)


@pytest.mark.parametrize("fault", ("wrong-name", "success", "skipped", "unknown", "missing-outcome",
                                   "wrong-owner", "native-input", "source-drift"))
def test_failed_download_writer_refuses_invalid_inputs(historical, monkeypatch, fault):
    args = historical.args
    if fault == "wrong-name":
        args.failed_stage1_download = STAGE1[:-1] + "2"
    elif fault in ("success", "skipped", "unknown"):
        monkeypatch.setenv("PCC_CI_STAGE1_DOWNLOAD_OUTCOME", fault)
    elif fault == "missing-outcome":
        monkeypatch.delenv("PCC_CI_STAGE1_DOWNLOAD_OUTCOME")
    elif fault == "wrong-owner":
        args.domain = "cpp"
    elif fault == "native-input":
        args.stage1_bundle = historical.root
    else:
        values = iter((historical.source, dict(historical.source, sha="c" * 40)))
        monkeypatch.setattr(runner, "identity", lambda: next(values))
    with pytest.raises(ValueError):
        runner.run(args)
    assert not args.out.exists()


@pytest.mark.parametrize("fault", ("wrong-identity", "wrong-manifest", "missing-node", "fake-node", "claimed-absent",
                                   "wrong-outcome", "fake-batch-pass", "fake-raw-file", "claim-pass",
                                   "missing-receipt", "missing-artifact"))
def test_bad_or_missing_negative_receipt_never_becomes_coverage(historical, fault):
    assert runner.run(historical.args) == 1
    directory = historical.args.out
    path = directory / "receipt.json"
    receipt = coverage.read(path)
    if fault == "wrong-identity":
        receipt["coverage"]["context"]["run_attempt"] = "2"
    elif fault == "wrong-manifest":
        receipt["coverage"]["manifest_sha256"] = "a" * 64
    elif fault == "missing-node":
        receipt["unrun"].pop()
    elif fault == "fake-node":
        receipt["unrun"][0]["nodeid"] += "::fake"
    elif fault == "claimed-absent":
        receipt["prerequisite"]["availability"] = "ABSENT"
    elif fault == "wrong-outcome":
        receipt["prerequisite"]["download_outcome"] = "UNKNOWN"
    elif fault == "fake-batch-pass":
        receipt["batches"].append({"status": "PASS"})
    elif fault == "fake-raw-file":
        runner.save(directory / "raw-inventory.json", {"modules": [], "rows": []})
    elif fault == "claim-pass":
        receipt["status"] = "PASS"
    elif fault == "missing-receipt":
        path.unlink()
    elif fault == "missing-artifact":
        shutil.rmtree(directory)
    if path.exists():
        runner.save(path, receipt)
    report = result(historical)
    assert report["status"] == "FAIL"
    assert report["campaigns"] == [] and report["obligations"] == []
    assert any(row["platform"] == "macos-arm64" and row["status"] == "UNRESOLVED"
               for row in report["unresolved"])
    assert not any(row["status"] == "UNRUN_PREREQUISITE" for row in report["unresolved"])


def test_workflow_retains_exact_success_admission_and_failed_download_receipt():
    native = job("source-platform-native-validation")
    blocks = steps(native)
    success, = [block for block in blocks if "--stage1-bundle" in block]
    failed, = [block for block in blocks if "--failed-stage1-download" in block]
    assert "steps.source_macos_native_download.outcome == 'success'" in success
    assert "steps.source_macos_native_download.outcome == 'failure'" in failed
    assert "PCC_CI_STAGE1_DOWNLOAD_OUTCOME: ${{ steps.source_macos_native_download.outcome }}" in failed
    assert 'stage1-native-macos-arm64-${{ github.sha }}-${{ github.run_attempt }}' in failed
    assert '--out "$RUNNER_TEMP/source-validation"' in failed
    assert "--stage1-bundle" not in failed and "continue-on-error" not in native
    assert native.index("--failed-stage1-download") < native.index("Retain compact source coverage")
    assert "if-no-files-found: error" in native
    assert "--failed-stage1-download" not in job("shared-source-validation")
    assert "--failed-stage1-download" not in job("pytest-stage1-prerequisites")
