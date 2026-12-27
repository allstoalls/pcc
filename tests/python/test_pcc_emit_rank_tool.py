from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

# The tool reads its counters from macOS's /usr/bin/time -lp.
pytestmark = pytest.mark.pcc_gate(platforms=("darwin",))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_rank_does_not_offer_a_collector_selector(tmp_path):
    tool = Path(__file__).resolve().parents[2] / "scripts/pcc_emit_rank.py"
    help_text = subprocess.run([sys.executable, str(tool), "--help"], capture_output=True,
                               check=True, text=True, timeout=10).stdout
    assert "--gc-backend" not in help_text
    output = tmp_path / "not-started"
    proc = subprocess.run(
        [sys.executable, str(tool), "--compiler", sys.executable, "--gc-backend", "0",
         "--input-manifest", str(tmp_path / "inputs"), "--output-dir", str(output)],
        capture_output=True, text=True, timeout=10,
    )
    assert proc.returncode == 2 and "unrecognized arguments" in proc.stderr
    assert not output.exists()


def test_emit_rank_records_fresh_worker_metrics_and_slowest_first(tmp_path):
    compiler = tmp_path / "fake-pcc1"
    compiler.write_text(
        """#!/usr/bin/env python3
import pathlib
import sys
import time

flag, input_path, result_path, assembly_path, cc = sys.argv[1:]
assert flag == "--pcc-self-backend-emit-worker"
assert cc == ""
text = pathlib.Path(input_path).read_text()
time.sleep(0.50 if "slow" in text else 0.01)
pathlib.Path(assembly_path).write_text("asm:" + text)
pathlib.Path(result_path).write_text(
    "self-aarch64-darwin-v0\\n" + str(pathlib.Path(assembly_path).resolve())
)
""",
        encoding="utf-8",
    )
    compiler.chmod(0o755)
    input_dir = tmp_path / "inputs"
    input_dir.mkdir()
    items = []
    for index, text in enumerate(("fast-a", "slow-b", "fast-c")):
        path = input_dir / f"item_{index:03d}.ll"
        path.write_text(text, encoding="utf-8")
        items.append(
            {
                "index": index,
                "module_index": index,
                "module_name": f"module_{index}",
                "module_shard_index": 0,
                "path": path.name,
                "size_bytes": path.stat().st_size,
                "sha256": _sha256(path),
            }
        )
    input_manifest = input_dir / "manifest.json"
    input_manifest.write_text(
        json.dumps(
            {
                "schema": "pcc.stage2-object-inputs.v1",
                "source_bundle_sha256": "bundle-hash",
                "items": items,
            }
        ),
        encoding="utf-8",
    )
    output_dir = tmp_path / "rank"

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/pcc_emit_rank.py",
            # Tool tests must not take (or race for) the repository-wide
            # performance lock that real measurement runs hold.
            "--no-performance-lock",
            "--compiler",
            str(compiler),
            "--input-manifest",
            str(input_manifest),
            "--output-dir",
            str(output_dir),
            "--lane",
            "all",
            "--jobs",
            "2",
            "--timeout",
            "5",
        ],
        cwd=Path(__file__).resolve().parents[2],
        text=True,
        capture_output=True,
        timeout=30,
    )

    assert completed.returncode == 0, completed.stderr
    manifest = json.loads((output_dir / "manifest.json").read_text())
    assert manifest["status"] == "COMPLETE"
    assert manifest["selected_count"] == manifest["completed_count"] == 3
    assert manifest["source_bundle_sha256"] == "bundle-hash"
    assert manifest["ranking"][0]["index"] == 1
    assert manifest["ranking"][0]["wall_s"] >= 0.08
    assert all(item["assembly_sha256"] for item in manifest["items"])

    selected_dir = tmp_path / "rank-selected"
    selected = subprocess.run(
        [
            sys.executable,
            "scripts/pcc_emit_rank.py",
            # Tool tests must not take (or race for) the repository-wide
            # performance lock that real measurement runs hold.
            "--no-performance-lock",
            "--compiler",
            str(compiler),
            "--input-manifest",
            str(input_manifest),
            "--output-dir",
            str(selected_dir),
            "--lane",
            "all",
            "--item-index",
            "1",
            "--jobs",
            "1",
            "--timeout",
            "5",
        ],
        cwd=Path(__file__).resolve().parents[2],
        text=True,
        capture_output=True,
        timeout=30,
    )

    assert selected.returncode == 0, selected.stderr
    selected_manifest = json.loads(
        (selected_dir / "manifest.json").read_text()
    )
    assert selected_manifest["requested_item_indices"] == [1]
    assert [item["index"] for item in selected_manifest["items"]] == [1]


@pytest.mark.parametrize("wrong_hash", [False, True])
@pytest.mark.parametrize("verify_only", [False, True])
def test_indexed_pco_rank_records_peak_rss_and_checks_output(tmp_path, wrong_hash, verify_only, monkeypatch):
    monkeypatch.setenv("PCC_GC_BACKEND", "4")
    compiler = tmp_path / "fake-native-worker"
    compiler.write_text("#!" + sys.executable + '''
import pathlib, sys, os
flag, source, output, kind = sys.argv[1:]
assert flag == "--pcc-self-backend-indexed-emit-worker" and kind == "PCO"
assert "PCC_GC_BACKEND" not in os.environ
assert os.environ["PATH"] == "/nonexistent"
assert os.environ["PCC_HOST_PYTHON"] == "/usr/bin/false"
assert os.environ["PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK"] == "1"
pathlib.Path(output).write_bytes(b"PCCNOBJ\\x01" + pathlib.Path(source).read_bytes())
''')
    compiler.chmod(0o755)
    source = tmp_path / "input.pidx"
    source.write_bytes(b"PCCIDXMOD1\nfixture")
    expected = hashlib.sha256(b"PCCNOBJ\x01" + source.read_bytes()).hexdigest()
    manifest = tmp_path / "inputs.json"
    manifest.write_text(json.dumps({"schema": "pcc.stage2-object-inputs.v1", "items": [{
        "index": 0, "module_name": "fixture", "path": source.name,
        "size_bytes": source.stat().st_size, "sha256": _sha256(source),
        "expected_artifact_sha256": "f" * 64 if wrong_hash else expected,
    }]}))
    output = tmp_path / "rank"
    result = subprocess.run(
        [sys.executable, "scripts/pcc_emit_rank.py", "--no-performance-lock", "--compiler", str(compiler),
         "--input-manifest", str(manifest), "--output-dir", str(output),
         "--input-format", "indexed-pco", "--lane", "all",
         "--jobs", "1", "--timeout", "5", *(["--verify-only"] if verify_only else [])],
        capture_output=True, text=True, timeout=20,
        cwd=Path(__file__).resolve().parents[2],
    )
    receipt = json.loads((output / "manifest.json").read_text())
    assert type(receipt["gc_backend"]) is int and receipt["gc_backend"] == 0
    if wrong_hash:
        assert result.returncode == 1
        assert receipt["status"] == "ERROR"
        assert "differs from the reference" in receipt["error"]
    else:
        assert result.returncode == 0, result.stderr
        assert receipt["status"] == "COMPLETE"
        item = receipt["items"][0]
        assert item["artifact_kind"] == "PCO"
        assert item["artifact_sha256"] == expected
        if verify_only:
            assert "metrics" not in item
        else:
            assert item["metrics"]["max_rss_bytes"] > 0
            assert item["metrics"]["peak_footprint_bytes"] > 0
    if verify_only:
        assert receipt["schema"] == "pcc.indexed-pco-verification.v1"
        assert "elapsed_s" not in receipt and "ranking" not in receipt
        assert not list(output.glob("*.time"))


@pytest.mark.parametrize("problem", ["missing", "duplicate", "subset"])
def test_untimed_verification_needs_full_expected_receipts(tmp_path, problem):
    source = tmp_path / "input.pidx"
    source.write_bytes(b"PCCIDXMOD1\nbytes")
    item = dict(index=1, module_name="unit", path=source.name, size_bytes=source.stat().st_size,
                sha256=_sha256(source), expected_artifact_sha256="a" * 64)
    if problem == "missing":
        del item["expected_artifact_sha256"]
    inputs = tmp_path / "inputs.json"
    inputs.write_text(json.dumps({"schema": "pcc.stage2-object-inputs.v1",
                                  "items": [item, item] if problem == "duplicate" else [item]}))
    out = tmp_path / "output"
    result = subprocess.run(
        [sys.executable, "scripts/pcc_emit_rank.py", "--verify-only", "--compiler", sys.executable,
         "--input-manifest", str(inputs), "--input-format", "indexed-pco", "--lane", "all",
         "--output-dir", str(out), *(["--max-items", "1"] if problem == "subset" else [])],
        capture_output=True, text=True, timeout=10, cwd=Path(__file__).resolve().parents[2],
    )
    assert result.returncode == 1 and "verification" in result.stderr
    assert not out.exists()
