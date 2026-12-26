"""Small host-model proofs for the native Stage2 receipt and lease contract."""
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from pcc.backend.elf_x86_64 import emit_relocatable
from pcc.backend.x86_64_asm_driver import assemble_file
from pcc.frontends.python import pipeline_stage2_checkpoint as checkpoint
from scripts import bootstrap, bootstrap_stage2_checkpoint as host, run_process_tree_sample as guard


def test_checkpoint_modules_import_without_posix_locks():
    # Windows collects the portable checkpoint tests without running a Linux lease.
    subprocess.run(
        [sys.executable, "-c",
         "import sys\nsys.modules['fcntl'] = None\n"
         "from scripts import bootstrap_stage2_checkpoint, resume_stage2_workers"],
        cwd=Path(__file__).resolve().parents[2], check=True, timeout=20,
    )


def _image(path):
    path.write_bytes(emit_relocatable(assemble_file(
        ".intel_syntax noprefix\n.text\n.globl f\nf:\n    ret\n")))
    return path


def _setup(tmp_path):
    root = tmp_path / "checkpoint"
    (root / "objects").mkdir(parents=True)
    (root / "modules").mkdir()
    (root / "attempts" / ("a" * 32)).mkdir(parents=True)
    compiler = tmp_path / "pcc1"
    compiler.write_bytes(b"chosen native image")
    runtime = tmp_path / "runtime.a"
    runtime.write_bytes(b"chosen runtime")
    paths = []
    names = ["pcc.__main__", "pcc.other"]
    for name in names:
        path = tmp_path / (name + ".py")
        path.write_text("pass\n")
        paths.append(str(path))
    payload = {"stage": 2, "owner": "native-pcc1", "target": "x86_64-unknown-linux-gnu",
               "compiler": host.file_identity(compiler), "runtime": host.file_identity(runtime)}
    build = checkpoint.canonical_digest(payload)
    checkpoint._json(str(root), "build.json", {
        "schema": checkpoint.BUILD, "identity_sha256": build, "payload": payload,
    })
    return dict(root=str(root), build=build, compiler=str(compiler), runtime=str(runtime),
                paths=paths, names=names, tmp=tmp_path)


def _attempt(setup, name):
    directory = setup["tmp"] / name
    directory.mkdir()
    ast = directory / "ast"
    ast.mkdir()
    exports = directory / "exports.json"
    exports.write_text('{"frozen":true}\n')
    artifacts = directory / "objects"
    artifacts.mkdir()
    manifests = []
    for index in range(2):
        (ast / f"module_{index}.json").write_text("{}")
        manifest = directory / f"worker_{index}.manifest"
        lines = [checkpoint.MANIFEST, str(directory / f"worker_{index}.tsv"),
                 str(artifacts), str(exports), "codegen", str(ast), "pcc.__main__", "on",
                 "0", "0", "2", *[f"{i}\t{setup['names'][i]}\t{p}"
                                   for i, p in enumerate(setup["paths"])], "1", str(index)]
        manifest.write_text("\n".join(lines) + "\n")
        manifests.append(str(manifest))
    context = checkpoint.prepare(
        setup["root"], setup["build"], "a" * 32, setup["compiler"], setup["runtime"],
        setup["paths"], setup["names"], [[0], [1]], manifests, str(exports), str(ast),
    )
    return context, manifests


def _terminal(context, manifest, index, *, fallback=False):
    lines, _ = checkpoint._manifest(manifest, index)
    result, ir, packed = checkpoint._artifacts(lines, index)
    Path(ir).touch()
    _image(Path(packed))
    entry = context["graph"]["entries"][index]
    row = ["OK", str(index), entry["name"], "1" if fallback else "0", "0",
           "15", ir, "1", "2", "3", "PCO", packed]
    Path(result).write_text("\t".join(row) + "\n")
    task = {
        "diagnostic_phase": "codegen", "diagnostic_indices": [index],
        "diagnostic_modules": [entry["name"]],
        "source_identity": "|".join([checkpoint.file_sha256(manifest),
                                    entry["source_sha256"], entry["ast_sha256"],
                                    context["graph"]["exports_sha256"]]),
    }
    argv = [context["graph"]["compiler_path"], "--pcc-python-multi-codegen-worker", manifest]
    return task, argv


def test_retire_resume_and_complete_ordered_link_inputs(tmp_path, monkeypatch):
    original = _setup(tmp_path)
    ctx, manifests = _attempt(original, "first")
    task, argv = _terminal(ctx, manifests[0], 0)
    # An OK line and valid ELF alone do not make a checkpoint success.
    _terminal(ctx, manifests[1], 1)
    checkpoint.retire(ctx, task, argv, "token0")
    next_ctx, next_manifests = _attempt(original, "second")
    assert checkpoint.restore(next_ctx, 0, next_manifests[0])
    assert not checkpoint.restore(next_ctx, 1, next_manifests[1])
    lines, _ = checkpoint._manifest(next_manifests[0], 0)
    row = Path(lines[1]).read_text().strip().split("\t")
    assert row[7:10] == ["0", "0", "0"] and row[12:] == ["REUSED", "1"]
    task, argv = _terminal(next_ctx, next_manifests[1], 1)
    checkpoint.retire(next_ctx, task, argv, "token1")
    checkpoint.verify_graph_inputs(next_ctx)
    artifacts = [(name, "PCO", checkpoint._artifacts(
        checkpoint._manifest(path, index)[0], index)[2])
        for index, (name, path) in enumerate(zip(original["names"], next_manifests))]
    monkeypatch.setenv("PCC_STAGE2_CHECKPOINT_ATTEMPT", "a" * 32)
    checkpoint.verify_link(original["root"], original["build"], artifacts,
                           original["runtime"], False, 30)
    assert checkpoint.completed_count(original["root"], original["build"]) == 2
    assert (Path(original["root"]) / "attempts" / ("a" * 32) / "link-ready.json").exists()
    with pytest.raises(checkpoint.Stage2CheckpointError, match="ordered link input"):
        checkpoint.verify_link(original["root"], original["build"], artifacts[::-1],
                               original["runtime"], False, 30)
    with pytest.raises(checkpoint.Stage2CheckpointError, match="metadata"):
        checkpoint.verify_link(original["root"], original["build"], artifacts,
                               original["runtime"], False, 31)


@pytest.mark.parametrize("changed", ["source", "ast", "exports", "compiler", "runtime", "manifest"])
def test_graph_drift_refused(tmp_path, changed):
    original = _setup(tmp_path)
    ctx, manifests = _attempt(original, "first")
    task, argv = _terminal(ctx, manifests[0], 0)
    checkpoint.retire(ctx, task, argv, "token0")
    # A new attempt must compare exact full graph, not just module names.
    if changed == "source":
        Path(original["paths"][1]).write_text("changed\n")
    elif changed == "compiler":
        Path(original["compiler"]).write_bytes(b"other compiler")
    elif changed == "runtime":
        Path(original["runtime"]).write_bytes(b"other runtime")
    elif changed == "ast":
        Path(ctx["ast_dir"], "module_1.json").write_text("different")
    elif changed == "exports":
        Path(ctx["exports_path"]).write_text("different")
    elif changed == "manifest":
        path = Path(manifests[1])
        path.write_text(path.read_text().replace("pcc.other", "pcc.changed"))
    if changed in ("ast", "exports"):
        with pytest.raises(checkpoint.Stage2CheckpointError):
            checkpoint.verify_graph_inputs(ctx)
    elif changed == "manifest":
        with pytest.raises(checkpoint.Stage2CheckpointError):
            checkpoint.restore(ctx, 1, manifests[1])
    else:
        with pytest.raises(checkpoint.Stage2CheckpointError):
            _attempt(original, "second")


def test_corrupt_receipt_and_invalid_retire_are_misses(tmp_path):
    original = _setup(tmp_path)
    ctx, manifests = _attempt(original, "first")
    task, argv = _terminal(ctx, manifests[0], 0, fallback=True)
    with pytest.raises(checkpoint.Stage2CheckpointError, match="no-fallback"):
        checkpoint.retire(ctx, task, argv, "token0")
    task, argv = _terminal(ctx, manifests[0], 0)
    task["source_identity"] = "wrong"
    with pytest.raises(checkpoint.Stage2CheckpointError, match="identity"):
        checkpoint.retire(ctx, task, argv, "token0")
    task, argv = _terminal(ctx, manifests[0], 0)
    checkpoint.retire(ctx, task, argv, "token0")
    receipt_path = Path(original["root"]) / "modules/0.json"
    receipt = checkpoint._read_json(original["root"], "modules/0.json")
    packed = Path(original["root"]) / "objects" / (receipt["object_sha256"] + ".pco")
    packed.write_bytes(b"bad")
    next_ctx, next_manifests = _attempt(original, "second")
    assert not checkpoint.restore(next_ctx, 0, next_manifests[0])
    receipt_path.write_text("{}")
    assert not checkpoint.restore(next_ctx, 0, next_manifests[0])


# Linux inherited flock.
@pytest.mark.pcc_gate(platforms=("linux",))
def test_inherited_lease_blocks_retry_after_launcher_close(tmp_path):
    root = tmp_path / "checkpoint"
    root.mkdir()
    fd = host._lease(root)
    env = {"PCC_STAGE2_CHECKPOINT_DIR": str(root), "PCC_STAGE2_CHECKPOINT_LEASE_FD": str(fd)}
    assert guard._stage2_checkpoint_lease(SimpleNamespace(stage2_checkpoint_lock_fd=fd), env) == (fd,)
    process = subprocess.Popen(
        [sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE,
        pass_fds=(fd,),
    )
    try:
        os.close(fd)  # launcher disappeared; child still owns the same lock
        with pytest.raises(BlockingIOError):
            host._lease(root)
    finally:
        process.stdin.close()
        process.wait(timeout=5)
    second = host._lease(root)
    os.close(second)
    with pytest.raises(guard.ProcessTreeSampleError, match="inherited lease"):
        guard._stage2_checkpoint_lease(SimpleNamespace(), env)


def test_bootstrap_checkpoint_option_and_smoke_env_isolation():
    opts = bootstrap.parse_args(["--from-stage", "2", "--reuse-stage1",
                                 "--stage", "3", "--stage2-checkpoint", "resume"], bootstrap.Options({}))
    assert opts.stage2_checkpoint == Path("resume")
    opts.env["PCC_BOOTSTRAP_SMOKE_REFCOUNT_AUDIT"] = "0"
    opts.env["PCC_BOOTSTRAP_SMOKE_REFCOUNT_PROBE_MODE"] = "0"
    assert bootstrap._smoke_environment(2, opts)["PCC_GC_REFCOUNT_PROVENANCE_PROBE"] == "2"
    opts.stage2_checkpoint_context = {"PCC_STAGE2_CHECKPOINT_DIR": "resume"}
    assert bootstrap.stage_environment(2, opts)["PCC_STAGE2_CHECKPOINT_DIR"] == "resume"
    assert "PCC_STAGE2_CHECKPOINT_DIR" not in bootstrap.stage_environment(3, opts)
    with pytest.raises(bootstrap.BootstrapError):
        bootstrap.parse_args(["--stage2-checkpoint", "resume"], bootstrap.Options({}))


# The x86-64 Linux CPython launcher only.
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"),
                      probe=lambda: sys.implementation.name == "cpython")
@pytest.mark.parametrize("setting,value,diagnostic", [
    ("PCC_BOOTSTRAP_EXTERNAL_MEMORY_GUARD", "1", "bounded process-tree"),
    ("PCC_BOOTSTRAP_DEFER_FRONTEND_CODEGEN", "1", "direct guarded PCO"),
    ("PCC_BOOTSTRAP_DEFER_SELF_LINK", "1", "direct guarded PCO"),
    ("PCC_BOOTSTRAP_IN_PROCESS_CODEGEN", "1", "direct guarded PCO"),
    ("PCC_BOOTSTRAP_PYTHON_LIBPYTHON", "on", "libpython off"),
    ("PCC_PYTHON_LIBPYTHON", "on", "libpython off"),
])
def test_checkpoint_host_route_requires_original_gates(tmp_path, setting, value, diagnostic):
    env = {
        "PCC_RUNTIME_ARCHIVE": str(tmp_path / "runtime.a"),
        "PCC_BOOTSTRAP_MAX_TREE_RSS_BYTES": str(6 * 1024**3),
        "PCC_BOOTSTRAP_DEFER_FRONTEND_CODEGEN": "0",
        "PCC_BOOTSTRAP_DEFER_SELF_LINK": "0",
    }
    env[setting] = value
    opts = bootstrap.parse_args([
        "--from-stage", "2", "--reuse-stage1", "--stage2-checkpoint", str(tmp_path / "checkpoint"),
    ], bootstrap.Options(env))
    with pytest.raises(host.CheckpointError, match=diagnostic):
        host._validate_route(opts, [str(opts.stage_output(1))])
