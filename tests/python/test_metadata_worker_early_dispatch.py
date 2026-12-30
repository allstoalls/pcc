"""Owned metadata-only entry preserves the ordinary worker wire contract."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.frontends.python import pipeline_frontend_workers as workers
from pcc.frontends.python.pipeline_frontend_metadata_worker import (
    try_run_owned_metadata_worker,
)


def _manifest(tmp_path, kind, source_dir, *, exports="", ast_dir=None, indices=(0, 1), shared=False):
    tmp_path.mkdir()
    if ast_dir is None:
        ast_dir = tmp_path / "ast"
        ast_dir.mkdir()
    path = tmp_path / "worker.manifest"
    write = workers.WorkerManifestBatch().write if shared else workers.write_worker_manifest
    write(
        str(path), str(tmp_path / "result.tsv"), str(tmp_path), str(exports),
        str(ast_dir), [str(source_dir / "a.py"), str(source_dir / "b.py")],
        ["pkg.a", "pkg.b"], list(indices), entry_module="pkg.a",
        sibling_inits=("pkg.b",), ir_scaffold_mode="on", verbose=False,
        job_kind=kind,
    )
    return path


def _run(path, *, fast, checkpoint=False):
    if fast:
        code = (
            "import sys; "
            "from pcc.frontends.python.pipeline_frontend_metadata_worker "
            "import try_run_owned_metadata_worker; "
            "handled, status = try_run_owned_metadata_worker(sys.argv[1]); "
            "assert handled; "
            "assert 'pcc.frontends.python.pipeline' not in sys.modules; "
            "assert 'pcc.backend.self_backend_indexed_emit' not in sys.modules; "
            "sys.exit(status)"
        )
    else:
        code = (
            "import sys; from pcc.frontends.python.pipeline import "
            "run_python_multi_codegen_worker; "
            "sys.exit(run_python_multi_codegen_worker(sys.argv[1]))"
        )
    env = dict(os.environ)
    env["PCC_PY_FRONTEND_WORKER_TIMING"] = "0"
    env["PCC_STAGE1_CHECKPOINT_STAGE"] = "1" if checkpoint else ""
    return subprocess.run(
        [sys.executable, "-c", code, str(path)],
        env=env, cwd=Path(__file__).resolve().parents[2],
        capture_output=True, text=True,
    )


def _outputs(root):
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file() and path.suffix in (".json", ".wire")
    }


@pytest.mark.parametrize("shared", [False, True])
def test_owned_export_and_checkpoint_sidecar_bytes_match(tmp_path, monkeypatch, shared):
    monkeypatch.setattr(workers, "_SHARED_TABLE_MIN_CHARS", 1)
    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "a.py").write_text(
        "from pkg.b import *\nfrom pkg import b\ndef caller():\n    return b.f()\n"
    )
    (sources / "b.py").write_text("def f():\n    return 9\n")
    for checkpoint in (False, True):
        old = tmp_path / ("old-" + str(checkpoint))
        fast = tmp_path / ("fast-" + str(checkpoint))
        for root, early in ((old, False), (fast, True)):
            path = _manifest(root, "export", sources, shared=shared and early)
            if early and shared:
                assert path.read_text().splitlines()[0] == workers.WORKER_MANIFEST_V6
            r = _run(path, fast=early, checkpoint=checkpoint)
            assert r.returncode == 0, r.stderr
        assert _outputs(old) == _outputs(fast)


def test_owned_summary_bytes_match(tmp_path):
    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "a.py").write_text("from pkg.b import f\ndef caller():\n    return f()\n")
    (sources / "b.py").write_text("def f():\n    return 9\n")
    export = tmp_path / "export"
    assert _run(_manifest(export, "export", sources), fast=False).returncode == 0
    old = tmp_path / "old"
    fast = tmp_path / "fast"
    for root, early in ((old, False), (fast, True)):
        manifest = _manifest(
            root, "summary", sources, exports=export / "exports_result.tsv.json",
            ast_dir=export / "ast",
        )
        r = _run(manifest, fast=early)
        assert r.returncode == 0, r.stderr
    assert _outputs(old) == _outputs(fast)
    assert len(_outputs(fast)) == 2


def test_owned_worker_preserves_missing_source_error(tmp_path):
    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "b.py").write_text("def f():\n    return 9\n")
    old = tmp_path / "old"
    fast = tmp_path / "fast"
    a = _run(_manifest(old, "export", sources), fast=False)
    b = _run(_manifest(fast, "export", sources), fast=True)
    assert a.returncode == b.returncode == 1
    assert a.stderr == b.stderr
    assert (old / "result.tsv").read_bytes() == (fast / "result.tsv").read_bytes()


def test_nonmetadata_and_malformed_manifests_stay_with_ordinary_owner(tmp_path):
    malformed = tmp_path / "broken"
    malformed.write_text(workers.WORKER_MANIFEST_V4 + "\n")
    assert try_run_owned_metadata_worker(str(malformed)) == (False, 0)
    manifest = _manifest(tmp_path / "codegen", "codegen", tmp_path)
    assert try_run_owned_metadata_worker(str(manifest)) == (False, 0)


def test_pure_module_symbol_helper_preserves_compatibility():
    from pcc.frontends.python.codegen.module_name_lowering import module_symbol_suffix as old
    from pcc.frontends.python.symbol_names import module_symbol_suffix as new

    assert old is new
    for name, expected in (
        ("a.b", "a_b"), ("a-b", "a_b"), ("a+b", "a_b"),
        ("a b", "a_b"), ("mødule", "m$uf8$dule"),
    ):
        assert new(name) == expected


def test_public_module_entry_dispatches_only_the_private_metadata_request(tmp_path):
    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "a.py").write_text("def f():\n    return 1\n")
    (sources / "b.py").write_text("def g():\n    return 2\n")
    ordinary = tmp_path / "ordinary"
    cli = tmp_path / "cli"
    assert _run(_manifest(ordinary, "export", sources), fast=False).returncode == 0
    manifest = _manifest(cli, "export", sources)
    env = dict(os.environ, PCC_PY_FRONTEND_WORKER_TIMING="0")
    result = subprocess.run(
        [sys.executable, "-m", "pcc", "--pcc-python-multi-codegen-worker", str(manifest)],
        env=env, cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert _outputs(ordinary) == _outputs(cli)
    # Ordinary CLI entry still imports and uses the original bootstrap owner.
    help_result = subprocess.run(
        [sys.executable, "-m", "pcc", "--help"],
        cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True,
    )
    assert help_result.returncode == 0, help_result.stderr
    assert "usage" in help_result.stdout.lower() or "usage" in help_result.stderr.lower()
