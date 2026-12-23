from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.diagnostics.runtime_report import build_runtime_report, format_runtime_report
from pcc.frontends.python.owned_runtime_build import (
    cross_module_inline_target,
    runtime_build_config,
    runtime_modules,
)


ROOT = Path(__file__).resolve().parents[2]


def test_runtime_report_distinguishes_production_gated_backends(monkeypatch):
    # Keep the existing report contract node, but test the actual single
    # collector rather than advertising retired selectable modes.
    monkeypatch.delenv("PCC_SOURCE_ROOT", raising=False)
    monkeypatch.delenv("PCC_REPO_ROOT", raising=False)
    monkeypatch.delenv("PCC_WITH_THREADS", raising=False)
    monkeypatch.delenv("PCC_REFCOUNT_KIND", raising=False)
    monkeypatch.setenv("PCC_GC_BACKEND", "4")
    report = build_runtime_report()
    payload = report.to_json()
    statuses = {cap["name"]: cap["status"] for cap in payload["capabilities"]}
    assert statuses["gc.single.refcount-tracing"] == "source-policy"
    assert {name for name in statuses if name.startswith("gc.")} == {"gc.single.refcount-tracing"}
    assert statuses["refcount.atomic"] == "source-policy"
    assert statuses["threading.native"] == "partial"
    assert payload["basis"] == "source-policy"
    from pcc.tools.runtime_archive_provenance import codegen_checksum
    assert payload["source_codegen_identity"] == codegen_checksum()
    assert len(payload["source_codegen_identity"]) == 64
    assert payload["qualification"] == "not-evaluated"
    assert payload["measurement"] == "not-run"
    assert payload["source_defaults"] == {"threads": True, "refcount": "atomic", "collector_count": 1}
    assert payload["environment"] == {"PCC_WITH_THREADS": "1", "PCC_REFCOUNT_KIND": "atomic"}
    config = runtime_build_config()
    assert config["threads"] is True and config["refcount"] == "atomic"
    assert "PCC_GC_BACKEND" not in payload["environment"]

    targets = {row["target"]: row for row in payload["targets"]}
    expected = {
        "arm64-apple-darwin": (True, "kqueue", "Mach-O64", "freestanding_darwin_main"),
        "aarch64-unknown-linux-gnu": (False, "epoll", "ELF64", "freestanding_linux_aarch64"),
        "x86_64-unknown-linux-gnu": (False, "epoll", "ELF64", "freestanding_linux_worker_sampler"),
        "x86_64-pc-windows-msvc": (False, "poll", "PE/COFF", "freestanding_windows"),
    }
    assert set(targets) == set(expected)
    runtime_dir = str(ROOT / "pcc/runtime")
    inventories = []
    for key, (inline, waitset, object_format, unique_module) in expected.items():
        row = targets[key]
        modules = runtime_modules(runtime_dir, key, threads=True, gc_stress_every=0)
        inventories.append(set(modules))
        assert row["runtime_modules"] == modules
        assert row["runtime_module_count"] == len(modules) == len(set(modules))
        assert row["cross_module_inline"] == inline == cross_module_inline_target(key)
        assert row["waitset_default"] == waitset and row["owned_object_format"] == object_format
        assert row["qualification"] == "not-evaluated"
        for evidence in [row] + row["optimizations"]:
            assert evidence["artifact_emitted"] == "unknown"
            assert evidence["native_correctness"] == "not-run"
            assert evidence["benchmark_measured"] == "not-run"
        optimizations = {item["name"]: item for item in row["optimizations"]}
        assert set(optimizations) == {
            "runtime.cross-module-inline", "backend.x64-typed-mir",
            "runtime.x64-compact-mir-archive",
            "runtime.allocator", "runtime.collector", "runtime.atomic-refcount",
            "runtime.containers", "runtime.memory-routines", "backend.register-allocation",
            "backend.memory-intrinsics", "runtime.clock", "runtime.io-waitset",
            "runtime.io-waitset-kernel-layout-adapter", "runtime.cpu-pc-sampler",
        }
        assert optimizations["runtime.cross-module-inline"]["available"] == inline
        assert optimizations["runtime.cross-module-inline"]["default_enabled"] == inline
        for name in ("backend.x64-typed-mir", "runtime.x64-compact-mir-archive"):
            assert optimizations[name]["available"] == (key == "x86_64-unknown-linux-gnu")
            assert optimizations[name]["default_enabled"] is False
        for name in ("runtime.allocator", "runtime.collector", "runtime.atomic-refcount",
                     "runtime.containers", "runtime.memory-routines", "backend.register-allocation",
                     "backend.memory-intrinsics", "runtime.clock", "runtime.io-waitset"):
            assert optimizations[name]["available"] and optimizations[name]["default_enabled"]
        adapter = optimizations["runtime.io-waitset-kernel-layout-adapter"]
        assert adapter["available"] == adapter["default_enabled"] == (key == "aarch64-unknown-linux-gnu")
        assert adapter["distinction"] == "platform-implementation"
        sampler = optimizations["runtime.cpu-pc-sampler"]
        assert sampler["available"] == ("freestanding_linux_worker_sampler" in modules)
        assert not sampler["default_enabled"]
        assert sampler["distinction"] == "parity-gap"
        assert waitset in optimizations["runtime.io-waitset"]["scope"]
        for item in optimizations.values():
            assert item["distinction"] in ("shared-policy", "platform-implementation", "parity-gap")
            assert bool(item["disabled_or_missing_reason"]) == (not item["default_enabled"])
            assert all((ROOT / name).is_file() for name in item["source_references"])
        assert unique_module in row["target_specific_modules"]
        assert all((ROOT / name).is_file() for name in row["source_references"] + row["test_references"])
    common = set.intersection(*inventories)
    assert set(payload["common_runtime_modules"]) == common
    assert payload["common_runtime_module_count"] == len(common)
    assert {"freestanding_thread_kernel_pthread", "py_obj", "freestanding_allocator",
            "freestanding_io_waitset"} <= common
    for row in targets.values():
        assert row["target_specific_modules"] == [
            name for name in row["runtime_modules"] if name not in common]
    assert "freestanding_gc_pressure" not in common
    assert all((ROOT / "pcc/runtime/py" / (name + ".py")).is_file()
               for modules in inventories for name in modules)
    assert any("host-compiler-only" in gap and "default off" in gap
               for gap in targets["x86_64-unknown-linux-gnu"]["optimization_gaps"])
    for capability in payload["capabilities"]:
        assert all((ROOT / name).is_file() for name in capability["evidence"])


def test_runtime_report_text_and_json_output(monkeypatch):
    # Requests are diagnostics, not claims of an admitted configuration.
    monkeypatch.setenv("PCC_WITH_THREADS", "0")
    monkeypatch.setenv("PCC_REFCOUNT_KIND", "nonatomic")
    text = format_runtime_report("text")
    assert "pcc runtime report" in text
    assert "gc.single.refcount-tracing" in text
    assert "no target was built, run, measured or qualified" in text
    assert "cross-module-inline=enabled" in text
    assert "artifact=unknown; native=not-run; benchmark=not-run" in text
    assert "Linux ARM64" in text and "Windows x64" in text
    payload = json.loads(format_runtime_report("json"))
    assert payload["schema"] == "pcc.diagnostics.runtime_report.v2"
    assert payload["environment"] == {"PCC_WITH_THREADS": "0", "PCC_REFCOUNT_KIND": "nonatomic"}
    assert payload["source_defaults"] == {"threads": True, "refcount": "atomic", "collector_count": 1}
    assert payload["qualification"] == "not-evaluated"
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(ROOT / "missing-source"))
    assert build_runtime_report().source_codegen_identity == "unknown"


def _archive_evidence_fixture(tmp_path, monkeypatch):
    """Synthetic metadata fixture, not real runtime/native qualification."""
    from pcc.backend.ar_writer import write_archive
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.tools.runtime_archive_provenance import (
        assemble_runtime_archive_manifest, capi_inventory_path_for_archive,
        codegen_checksum, manifest_path_for_archive, write_pcc_python_receipt,
    )

    monkeypatch.delenv("PCC_SOURCE_ROOT", raising=False)
    monkeypatch.delenv("PCC_REPO_ROOT", raising=False)
    target = "x86_64-unknown-linux-gnu"
    runtime = ROOT / "pcc/runtime"
    modules = runtime_modules(str(runtime), target, threads=True, gc_stress_every=0)
    ir = tmp_path / "synthetic-fixture.ll"
    ir.write_text('target triple = "' + target + '"\ndefine i32 @synthetic_fixture() {\nentry:\n  ret i32 7\n}\n')
    data = emit_owned_object(ir.read_text(), target)
    objects = []
    for name in modules:
        obj = tmp_path / (name + ".o")
        obj.write_bytes(data)
        write_pcc_python_receipt(
            object_path=obj, ir_path=ir, source_path=runtime / "py" / (name + ".py"),
            runtime_root=runtime, target_triple=target,
            runtime_build_config={"refcount": "atomic", "threads": True},
        )
        objects.append(obj)
    archive = tmp_path / "libpy_runtime_pcc_py.a"
    archive.write_bytes(write_archive([(obj.name, data) for obj in objects]))
    capi = capi_inventory_path_for_archive(archive)
    capi.write_bytes(b"PySyntheticFixture\n")
    manifest = manifest_path_for_archive(archive)
    assemble_runtime_archive_manifest(archive, objects, runtime_root=runtime)
    evidence = tmp_path / "archive-evidence.json"
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()
    request = {
        "schema": "pcc.diagnostics.runtime_archive_evidence.v1",
        "target": target, "archive": archive.name, "source_root": str(ROOT),
        "source_codegen_identity": codegen_checksum(),
        "archive_sha256": digest(archive),
        "manifest_sha256": digest(manifest),
        "capi_sha256": digest(capi),
    }
    def write_request(**updates):
        evidence.write_text(json.dumps(dict(request, **updates)), encoding="utf-8")
    write_request()
    return archive, manifest, capi, evidence, request, write_request


def test_runtime_report_script_json(tmp_path, monkeypatch):
    result = subprocess.run(
        [sys.executable, "scripts/pcc_runtime_report.py", "--format", "json"],
        capture_output=True,
        text=True,
        timeout=20,
        cwd=Path(__file__).resolve().parents[2],
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["schema"] == "pcc.diagnostics.runtime_report.v2"
    assert payload["qualification"] == "not-evaluated"
    assert len(payload["targets"]) == 4

    # An opt-in verified archive updates only archive presence for its target.
    # The synthetic fixture exercises receipt integrity, not native semantics.
    archive, manifest, capi, evidence, request, write_request = _archive_evidence_fixture(tmp_path, monkeypatch)
    from pcc.diagnostics.runtime_report import _read_archive_evidence
    from pcc.tools.runtime_archive_provenance import _members_sha256
    report = build_runtime_report(evidence_path=evidence)
    payload = report.to_json()
    row = next(item for item in payload["targets"] if item["target"] == request["target"])
    assert row["artifact_emitted"] == "verified-pinned-archive"
    assert row["native_correctness"] == row["benchmark_measured"] == "not-run"
    assert all(item["artifact_emitted"] == "unknown" for item in row["optimizations"])
    receipt = payload["archive_evidence"]
    assert receipt["source_status"] == "current-source"
    assert receipt["archive_sha256"] == request["archive_sha256"]
    assert receipt["manifest_sha256"] == request["manifest_sha256"]
    assert receipt["capi_sha256"] == request["capi_sha256"]
    assert receipt["member_count"] == row["runtime_module_count"]
    # Compare the exact same pinned complete receipt to a different current
    # identity; integrity remains valid but cannot establish current emission.
    historical = _read_archive_evidence(evidence, ROOT, "0" * 64, report.targets)
    assert historical["source_status"] == "historical-source"
    assert historical["integrity"] == "verified-pinned-archive"
    assert historical["current_source_mismatch_reason"] == "current source codegen identity differs"
    unknown = _read_archive_evidence(evidence, ROOT, "unknown", report.targets)
    assert unknown["source_status"] == "current-identity-unknown"
    assert historical["native_correctness"] == historical["benchmark_measured"] == "not-run"
    assert "archive_evidence" not in build_runtime_report().to_json()
    result = subprocess.run(
        [sys.executable, "scripts/pcc_runtime_report.py", "--format", "json",
         "--archive-evidence", str(evidence)],
        capture_output=True, text=True, timeout=20,
        cwd=Path(__file__).resolve().parents[2],
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["archive_evidence"] == receipt

    for updates, match in (
        ({"target": "aarch64-unknown-linux-gnu"}, "target differs"),
        ({"source_codegen_identity": "0" * 64}, "source codegen identity differs"),
        ({"source_root": str(tmp_path)}, "source tree is incomplete"),
        ({"archive_sha256": "0" * 64}, "expected verified snapshot"),
        ({"manifest_sha256": "0" * 64}, "SHA-256 mismatch"),
        ({"capi_sha256": "0" * 64}, "SHA-256 mismatch"),
        ({"native_correctness": "PASS"}, "evidence fields"),
    ):
        write_request(**updates)
        with pytest.raises(ValueError, match=match):
            build_runtime_report(evidence_path=evidence)

    # Keep external pin consistent with the mutated manifest: the inner
    # production provenance verifier and adapter must still reject it.
    original = manifest.read_bytes()
    for field, value, match in (
        ("source_sha256", "0" * 64, "source does not match"),
        ("runtime_build_config", {"refcount": "nonatomic", "threads": True}, "ordinary atomic threaded"),
        ("codegen_checksum", "0" * 64, "member codegen identity differs"),
    ):
        mutated = json.loads(original)
        mutated["members"][0][field] = value
        mutated["members_sha256"] = _members_sha256(mutated["members"])
        manifest.write_text(json.dumps(mutated), encoding="utf-8")
        write_request(manifest_sha256=hashlib.sha256(manifest.read_bytes()).hexdigest())
        with pytest.raises(ValueError, match=match):
            build_runtime_report(evidence_path=evidence)
    manifest.write_bytes(original)
    write_request()
    raw = archive.read_bytes()
    from pcc.backend.ar_writer import write_archive
    for mode in ("reordered", "missing"):
        changed = json.loads(original)
        rows = changed["members"]
        if mode == "reordered":
            rows[0], rows[1] = rows[1], rows[0]
        else:
            rows.pop()
        changed["member_count"] = len(rows)
        changed["members_sha256"] = _members_sha256(rows)
        manifest.write_text(json.dumps(changed), encoding="utf-8")
        archive.write_bytes(write_archive([
            (row["member"], (tmp_path / row["member"]).read_bytes()) for row in rows
        ]))
        write_request(manifest_sha256=hashlib.sha256(manifest.read_bytes()).hexdigest(),
                      archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest())
        with pytest.raises(ValueError, match="ordered member inventory differs"):
            build_runtime_report(evidence_path=evidence)
    archive.write_bytes(raw)
    manifest.write_bytes(original)
    write_request()
    archive.write_bytes(raw[:-1] + bytes((raw[-1] ^ 1,)))
    with pytest.raises(ValueError, match="expected verified snapshot"):
        build_runtime_report(evidence_path=evidence)
    archive.write_bytes(raw)
    assert build_runtime_report(evidence_path=evidence).archive_evidence == receipt
