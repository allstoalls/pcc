"""Source-platform CI wiring contracts; no compiler execution in these tests."""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import re

import pytest

from scripts import ci_validation_plan as plan
from scripts import ci_validation_tools as tools

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/pcc1-package-parity.yml"


def job(name):
    text = WORKFLOW.read_text().split(f"\n  {name}:\n", 1)[1]
    return re.split(r"\n  [a-zA-Z0-9_-]+:\n", text, maxsplit=1)[0]


def steps(text):
    return re.split(r"\n      - ", text.split("    steps:\n", 1)[1])


def test_cpp_adds_exact_mac_owner_without_replacing_whole_linux_lanes():
    result = plan.select([("M", "pcc/frontends/cpp/parser.py")])
    assert result["matrix"]["include"] == [
        {"domain": "cpp", "lane": lane} for lane in plan.LANES]
    assert result["source_platform"]
    assert result["matrix_platform"]["include"] == [
        {"domain": "cpp", "lane": lane, "platform": "macos-arm64", "runner": "macos-15"}
        for lane in ("integration", "ordinary", "reference")]
    # Both Darwin integration checks invoke the host clang++ directly.
    # Neither consumes the Linux integration runner's native Stage1 bundle.
    assert not plan.requires_native_inputs("cpp", "integration", platform="macos-arm64")
    assert result["matrix_platform_host"]["include"] == result["matrix_platform"]["include"]
    assert result["ownership_manifest_sha256"] == hashlib.sha256(
        (ROOT / "scripts/data/ci_validation_owners.json").read_bytes()).hexdigest()
    assert result["matrix_native"]["include"] == [{"domain": "cpp", "lane": "integration"}]
    assert result["native_stage1"] and not result["legacy"]
    assert result["matrix_native_stage1"]["include"] == list(plan.NATIVE_PLATFORMS[:1])
    assert not plan.requires_native_inputs("cpp", "ordinary")
    assert {"domain": "cpp", "lane": "ordinary"} in result["matrix_independent"]["include"]


def test_go_only_has_no_invented_mac_obligation():
    # No path/host inference: removing the explicit Go owners still gives
    # the original three Linux lanes with no invented Mac obligation.
    manifest = json.loads((ROOT / "scripts/data/ci_validation_owners.json").read_text())
    manifest["overrides"] = [rule for rule in manifest["overrides"] if rule["domain"] != "go"]
    without = plan.select([("M", "tests/go/test_math_bits.py")], ownership_manifest=(manifest, "no-go-owners"))
    assert not without["source_platform"] and without["matrix_platform"] == {"include": []}
    result = plan.select([("M", "tests/go/test_math_bits.py")])
    assert result["source_platform"]
    assert result["matrix_platform"]["include"] == [
        {"domain": "go", "lane": "ordinary", "platform": "macos-arm64", "runner": "macos-15"}]
    assert result["matrix"]["include"] == without["matrix"]["include"] == [
        {"domain": "go", "lane": lane} for lane in plan.LANES]
    assert result["matrix_independent"] == result["matrix"] and result["matrix_native"] == {"include": []}
    assert not result["native_stage1"] and not result["legacy"]
    assert not plan.requires_native_inputs("go", "ordinary")


def test_manifest_optional_input_and_shared_scope_preserve_full_producers():
    manifest = json.loads((ROOT / "scripts/data/ci_validation_owners.json").read_text())
    result = plan.select([("M", "pcc/backend/shared.py")], ownership_manifest=(manifest, "fixture-digest"))
    assert result["ownership_manifest_sha256"] == "fixture-digest"
    assert result["matrix_native_stage1"]["include"] == list(plan.NATIVE_PLATFORMS)
    # The complete pytest runs beside these lanes, on macOS too.
    assert [(row["domain"], row["lane"]) for row in result["matrix"]["include"]] == [
        ("go", "integration"), ("go", "reference"), ("java", "integration"), ("java", "reference"),
        ("rust", "ordinary"), ("rust", "integration"), ("rust", "reference")]
    assert [(row["domain"], row["lane"]) for row in result["matrix_platform"]["include"]] == [
        ("java", "integration"), ("rust", "ordinary")]
    assert result["legacy"] and result["source_platform"] and not result["source_platform_native"]


def test_shared_native_darwin_owner_is_explicit_and_preserves_linux_coverage():
    manifest = json.loads((ROOT / "scripts/data/ci_validation_owners.json").read_text())
    row = {"domain": "shared", "lane": "integration", "platform": "macos-arm64", "runner": "macos-15"}
    producer = job("pcc1-package-parity")
    assert "outputs.source_platform_native == 'true'" in producer
    assert "!cancelled() && needs.validation-plan.outputs.legacy == 'true' && steps.stage1_export.outcome == 'success'" in producer
    for source in ("pcc/frontends/go/sema.py", "pcc/frontends/java/source_sema.py"):
        only = plan.select([("M", source)], ownership_manifest=(manifest, "fixture-digest"))
        assert not only["legacy"] and only["source_platform_native"]
        assert only["matrix_platform_native"] == {"include": [row]}
        assert row in only["matrix_platform"]["include"]
        assert row not in only["matrix_platform_host"]["include"]
        assert {"domain": "shared", "lane": "integration"} in only["matrix_native"]["include"]


def test_plan_retains_exact_workflow_context_and_outputs():
    text = (ROOT / "scripts/ci_validation_plan.py").read_text()
    for variable in ("GITHUB_REPOSITORY", "GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT"):
        assert f'os.environ["{variable}"]' in text
    assert 'plan["context"]' in text
    planner = job("validation-plan")
    for key in ("source_platform", "matrix_platform", "source_platform_host", "matrix_platform_host",
                "source_platform_native", "matrix_platform_native"):
        assert f"{key}: ${{{{ steps.select.outputs.{key} }}}}" in planner
    assert "validation-plan-${{ github.sha }}-${{ github.run_attempt }}" in planner


def test_all_source_producers_keep_original_guards_and_frozen_sparse_inputs():
    for name in ("source-validation", "shared-source-validation", "source-platform-validation",
                 "source-platform-native-validation"):
        text = job(name)
        assert "timeout-minutes: 45" in text and "fail-fast: false" in text
        assert "continue-on-error:" not in text
        assert "python-version-file: .python-version" in text
        assert "uv sync --frozen --dev --no-install-project" in text
        assert "ref: ${{ github.sha }}" in text
        assert "sparse-checkout-cone-mode: false" in text
        assert "            /*\n            !/projects/nginx-1.28.3/" in text
        assert 'PCC_NO_AUTO_PCC1: "1"' in text and 'PCC_TEST_NO_NATIVE_PROVISIONING: "1"' in text
        assert "--workers" not in text and "--timeout" not in text and "--rss" not in text
        assert text.index("scripts/ci_validation_tools.py") < text.index("scripts/ci_validation_run.py")
        platform = '${{ matrix.platform }}' if name.startswith("source-platform-") else "linux-x86_64"
        assert f"source-${{{{ matrix.domain }}}}-${{{{ matrix.lane }}}}-{platform}-${{{{ github.sha }}}}-${{{{ github.run_attempt }}}}" in text
        assert f'--platform "{platform}"' in text or f"--platform {platform}" in text
    runner = (ROOT / "scripts/ci_validation_run.py").read_text()
    assert "TIMEOUT = 600" in runner and "RSS = 1073741824" in runner and "DISK_FLOOR = 1073741824" in runner
    assert '"6"' in runner and '"loadgroup"' in runner
    assert '"tools-before.json"' in runner and '"tools-after.json"' in runner
    assert '"source-before.json"' in runner and '"source-after.json"' in runner
    mac = job("source-platform-validation")
    assert "needs: validation-plan" in mac and "matrix_platform" in mac and "runs-on: ${{ matrix.runner }}" in mac
    assert "stage1" not in mac and "native-wheel" not in mac
    native = job("source-platform-native-validation")
    assert "needs: [validation-plan, pcc1-package-parity]" in native
    assert "matrix_platform_native" in native and "source_platform_native" in native
    assert "name: stage1-native-macos-arm64-${{ github.sha }}-${{ github.run_attempt }}" in native
    assert "steps.source_macos_native_download.outcome == 'success'" in native
    assert '--stage1-bundle "$RUNNER_TEMP/source-native-input"' in native
    # The explicit source plugin is present in the common collection/body
    # command. Complete legacy pytest does not activate scoped group markers.
    from scripts import ci_pytest_markers, ci_validation_run
    for collect in (False, True):
        command = ci_validation_run.pytest_command(Path("model"), ["tests/model.py"], collect=collect)
        assert command.count("scripts.ci_validation_inventory") == 1
    command = ci_pytest_markers.marker_command(Path("model"), "not integration")
    assert "scripts.ci_validation_inventory" not in command
    assert "tests" in command
    config = (ROOT / "pyproject.toml").read_text()
    assert '"pcc_source_group(legacy=, name=):' in config


def test_aggregate_is_required_even_for_failed_cancelled_or_missing_producer():
    text = job("source-platform-coverage")
    assert "needs: [validation-plan, source-validation, shared-source-validation, source-platform-validation, source-platform-native-validation]" in text
    assert "if: ${{ always() && (needs.validation-plan.result != 'success' || needs.validation-plan.outputs.source == 'true') }}" in text
    assert "!cancelled()" not in text and ".result == 'success'" not in text
    assert "validation-plan-${{ github.sha }}-${{ github.run_attempt }}" in text
    assert "pattern: coverage-*-${{ github.sha }}-${{ github.run_attempt }}" in text
    assert "merge-multiple: false" in text
    assert "aggregate-source-platform-coverage-${{ github.sha }}-${{ github.run_attempt }}" in text
    assert "if-no-files-found: error" in text
    downloads = []
    reconciles = []
    for step in steps(text):
        if "continue-on-error:" in step:
            assert "actions/download-artifact@v7" in step
            downloads.append(step)
        if "scripts/ci_validation_coverage.py" in step:
            reconciles.append(step)
            assert "if: always()" in step and "continue-on-error:" not in step
            for argument in ("--plan", "--artifacts", "--out"):
                assert argument in step
        if "actions/upload-artifact@v6" in step:
            assert "if: always()" in step
    assert len(downloads) == 2 and len(reconciles) == 1
    assert "other-platform-native-wheel" not in text


def test_cpp_tools_bind_clang_reference_and_preserve_gpp():
    tree = ast.parse((ROOT / "scripts/ci_validation_tools.py").read_text())
    assignments = [node for node in ast.walk(tree) if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == "tools" for target in node.targets)]
    mapping = assignments[0].value.value
    # clang++ is the C++17 reference; g++ and the PATH clang stay audited.
    assert ast.literal_eval(mapping)["cpp"] == ("clang++", "g++", "clang")
    text = (ROOT / "scripts/ci_validation_tools.py").read_text()
    assert 'environment["PCC_CPP_ORACLE"] = receipt["clang++"]["invocation"]' in text
    assert '"path_lookup": name == "clang"' in text
    assert 'shutil.which(name) != row["invocation"]' in text


def test_clang_receipt_rejects_changed_or_new_path_lookup(monkeypatch):
    monkeypatch.setattr(tools.shutil, "which", lambda name: "/other/clang")
    with pytest.raises(ValueError, match="PATH invocation changed"):
        tools.verify_tool_receipt({"clang": {"path_lookup": True, "invocation": "/original/clang"}})
    with pytest.raises(ValueError, match="appeared"):
        tools.verify_tool_receipt({"clang": {"path_lookup": True, "status": "UNRUN_PREREQUISITE"}})
    monkeypatch.setattr(tools.shutil, "which", lambda name: None)
    assert tools.verify_tool_receipt({"clang": {"path_lookup": True, "status": "UNRUN_PREREQUISITE"}})["verified"] == []


def test_compact_join_allowlist_preserves_full_raw_diagnostics():
    suffixes = {
        "*.json", "collection-*/modules.json", "collection-*/result.json",
        "collection-*/live.jsonl", "collection-*/inventory/*.json",
        "batch-*/selection.json", "batch-*/result.json", "batch-*/live.jsonl",
        "batch-*/outcomes.json", "batch-*/inventory/*.json",
    }
    trace = "batch-*/packed-link-admission.jsonl"
    traced = set()
    for name in ("source-validation", "shared-source-validation", "source-platform-validation",
                 "source-platform-native-validation"):
        text = job(name)
        # The opt-in packed-link trace joins the compact set exactly where the
        # job can request it (scripts/ci_validation_run.py writes it per batch).
        requested = "PCC_CI_PACKED_LINK_ADMISSION_REQUESTED:" in text
        if requested:
            traced.add(name)
        uploads = [step for step in steps(text) if "actions/upload-artifact@v6" in step]
        assert len(uploads) == 2
        raw = next(step for step in uploads if "name: source-" in step)
        compact = next(step for step in uploads if "name: coverage-" in step)
        assert "${{ runner.temp }}/source-validation\n" in raw
        assert "${{ runner.temp }}/reference-tools" in raw
        paths = compact.split("          path: |\n", 1)[1].splitlines()
        assert {line.strip().removeprefix("${{ runner.temp }}/source-validation/")
                for line in paths if line.strip()} == suffixes | ({trace} if requested else set())
        assert "if: always()" in compact and "if-no-files-found: error" in compact
    assert traced == {"shared-source-validation", "source-platform-native-validation"}


def test_rust_keeps_linux_lanes_and_attests_same_pinned_toolchain_on_darwin():
    result = plan.select([("M", "tests/rust/test_rust_match_guards.py")])
    assert result["matrix"]["include"] == [{"domain": "rust", "lane": lane} for lane in plan.LANES]
    assert result["matrix_platform"]["include"] == [
        {"domain": "rust", "lane": "ordinary", "platform": "macos-arm64", "runner": "macos-15"}]
    installs = []
    for name in ("source-validation", "source-platform-validation"):
        text = job(name)
        install, = [step for step in steps(text) if "rustup toolchain install" in step]
        assert "if: ${{ matrix.domain == 'rust' }}" in install
        assert "rustup toolchain install 1.91.1 --profile minimal" in install
        assert "--target x86_64-unknown-linux-gnu --target aarch64-apple-darwin" in install
        assert 'echo "PCC_CI_RUST_TOOLCHAIN=1.91.1" >> "$GITHUB_ENV"' in install
        assert text.index(install) < text.index("scripts/ci_validation_tools.py") < text.index("scripts/ci_validation_run.py")
        installs.append(install)
    assert installs[0] == installs[1]
