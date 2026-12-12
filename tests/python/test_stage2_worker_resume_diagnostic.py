import hashlib
import json
from pathlib import Path
import struct
import subprocess

import pytest

from scripts import resume_stage2_workers as resume


def _elf(path):
    # Minimal relocatable header with two section header slots. The recovery
    # helper checks only object format/bounds, not production link acceptance.
    header = b"\x7fELF\x02\x01\x01" + bytes(9)
    header += struct.pack("<HHIQQQIHHHHHH", 1, 62, 1, 0, 0, 64, 0,
                          64, 0, 0, 64, 2, 1)
    path.write_bytes(header + bytes(128))


def _graph(tmp):
    source = tmp / "source"
    (source / "pcc").mkdir(parents=True)
    for name in ("__main__", "other"):
        (source / "pcc" / (name + ".py")).write_text("pass\n")
    subprocess.run(["git", "init", "-q", str(source)], check=True)
    subprocess.run(["git", "-C", str(source), "add", "pcc"], check=True)
    subprocess.run(["git", "-C", str(source), "-c", "user.name=Test",
                    "-c", "user.email=test@example.invalid", "commit", "-qm", "frozen"], check=True)
    commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    compiler = tmp / "pcc1"
    compiler.write_bytes(b"frozen compiler")
    archive = tmp / "runtime.a"
    archive.write_bytes(b"frozen runtime")
    manifests = tmp / "manifests"
    artifacts = tmp / "objects"
    ast = manifests / "ast"
    ast.mkdir(parents=True)
    artifacts.mkdir()
    exports = manifests / "exports.json"
    exports.write_text("{}\n")
    graph = ["2", f"0\tpcc.__main__\t{source / 'pcc/__main__.py'}",
             f"1\tpcc.other\t{source / 'pcc/other.py'}"]
    for i in range(2):
        (ast / f"module_{i}.json").write_text("{}")
        lines = [resume.MANIFEST, str(manifests / f"worker_{i}.tsv"),
                 str(artifacts), str(exports), "codegen", str(ast),
                 "pcc.__main__", "on", "0", "0", *graph, "1", str(i)]
        (manifests / f"worker_{i}.manifest").write_text("\n".join(lines) + "\n")
        pco = artifacts / f"module_{i}.direct.pco"
        ll = artifacts / f"module_{i}.ll"
        _elf(pco)
        ll.touch()
        module = ("pcc.__main__", "pcc.other")[i]
        (manifests / f"worker_{i}.tsv").write_text(
            f"OK\t{i}\t{module}\t0\t0\t0\t{ll}\t1\t2\t3\tPCO\t{pco}\n")
    guard = tmp / "result.json"
    env = dict(PCC_DIRECT_INDEXED_NATIVE_OBJECT="1", PCC_DIRECT_INDEXED_SIDECAR="0",
               PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK="1",
               PCC_HOST_PCC="/usr/bin/false", PCC_HOST_PYTHON="/usr/bin/false",
               PCC_PY_FRONTEND_IR_CACHE="0", PCC_SELF_BACKEND_OBJECT_CACHE="0",
               PCC_RUNTIME_ARCHIVE=str(archive), PCC_THREADED_RUNTIME_ARCHIVE=str(archive),
               PCC_SOURCE_ROOT=str(source))
    guard.write_text(json.dumps(dict(
        status="RUNNING", cwd=str(source), command=[str(compiler), "--backend", "self",
         str(source / "pcc/__main__.py"), "-o", str(tmp / "pcc2")], environment=env,
        max_tree_rss_bytes=2 * 1024**3, timeout_s=20)))
    (tmp / "target.stderr").write_text(
        "pcc frontend admission event=retire task=1 pid=10 phase='codegen' "
        "indices=[0] modules=['pcc.__main__'] module_count=1\n")
    return dict(checkpoint=tmp / "checkpoint", guard=guard, manifests=manifests,
                commit=commit, compiler_sha=hashlib.sha256(compiler.read_bytes()).hexdigest())


def test_import_requires_retire_and_exact_graph(tmp_path):
    args = _graph(tmp_path)
    plan = resume.capture(**args)
    root = args["checkpoint"]
    resume.verify_plan(root, plan)
    assert resume.reusable(root, 0, plan["entries"][0])
    # OK+object with no successful parent retire is insufficient.
    assert not resume.reusable(root, 1, plan["entries"][1])
    (root / "objects/module_0.direct.pco").write_bytes(b"corrupt")
    assert not resume.reusable(root, 0, plan["entries"][0])


def test_changed_source_and_ast_refuse_replay(tmp_path):
    args = _graph(tmp_path)
    plan = resume.capture(**args)
    source = Path(plan["entries"][0]["source"]["path"])
    source.write_text("changed\n")
    with pytest.raises(resume.ResumeError, match="dirty"):
        resume.verify_plan(args["checkpoint"], plan)
    source.write_text("pass\n")
    Path(plan["entries"][0]["ast"]["path"]).write_text("changed")
    with pytest.raises(resume.ResumeError, match="checkpoint input changed"):
        resume.verify_plan(args["checkpoint"], plan)


@pytest.mark.parametrize("error", ["duplicate", "truncated", "fallback"])
def test_fail_closed_bad_assignment_or_terminal(tmp_path, error):
    args = _graph(tmp_path)
    manifest = args["manifests"] / "worker_1.manifest"
    if error == "duplicate":
        manifest.write_text(manifest.read_text().rsplit("1\n", 1)[0] + "0\n")
        with pytest.raises(resume.ResumeError):
            resume.capture(**args)
    elif error == "truncated":
        manifest.write_text(manifest.read_text()[:-2])
        with pytest.raises(resume.ResumeError):
            resume.capture(**args)
    else:
        result = args["manifests"] / "worker_0.tsv"
        result.write_text(result.read_text().replace("\t0\t0\t", "\t1\t0\t", 1))
        plan = resume.capture(**args)
        assert not resume.reusable(args["checkpoint"], 0, plan["entries"][0])


def test_replay_requires_exact_guard_and_surviving_artifact(tmp_path, monkeypatch):
    args = _graph(tmp_path)
    plan = resume.capture(**args)
    root = args["checkpoint"]
    original_run = subprocess.run

    def fake_run(command, *pos, **kw):
        if len(command) < 3 or not str(command[1]).endswith("run_process_tree_sample.py"):
            return original_run(command, *pos, **kw)
        guard_path = Path(command[command.index("--result") + 1])
        worker_command = command[command.index("--") + 1:]
        manifest = resume.read_manifest(worker_command[-1])
        i = manifest["index"]
        assert i == 1
        attempt = Path(manifest["artifact_dir"])
        ll = attempt / f"module_{i}.ll"
        ll.touch()
        pco = attempt / f"module_{i}.direct.pco"
        _elf(pco)
        Path(manifest["result"]).write_text(
            f"OK\t{i}\tpcc.other\t0\t0\t0\t{ll}\t1\t2\t3\tPCO\t{pco}\n")
        guard_path.write_text(json.dumps(dict(
            status="COMPLETE", returncode=0, command=worker_command,
            max_tree_rss_bytes=plan["cap"], peak_tree_rss_bytes=100,
            environment=kw["env"])))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(resume.subprocess, "run", fake_run)
    resume.replay(root, plan, 1)
    assert resume.reusable(root, 1, plan["entries"][1], plan)
    receipt = json.loads((root / "receipts/1.json").read_text())
    guard = Path(receipt["guard"]["path"])
    value = json.loads(guard.read_text())
    value["max_tree_rss_bytes"] += 1
    guard.write_text(json.dumps(value))
    # Update the record digest intentionally: the guard content gate still refuses.
    receipt["guard"] = resume.file_record(guard)
    resume.atomic_json(root / "receipts/1.json", receipt)
    assert not resume.reusable(root, 1, plan["entries"][1], plan)
