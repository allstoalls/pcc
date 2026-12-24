#!/usr/bin/env python3
"""Diagnostic recovery of a frozen, interrupted Linux x86-64 Stage2 worker set.

Not a bootstrap completion protocol: the regular linker, smoke tests and
Stage3 fixed-point gate still own acceptance. Only singleton V4 direct PCO
workers are admitted. A checkpoint is local; back up its data separately if
the filesystem itself may disappear.

Run capture only after the original process tree is confirmed stopped.
Capture binds the surviving graph/outputs to the independently known compiler
SHA and commit, not a retrospective assertion about unrecorded input hashes.
Run replay from the *same* clean source checkout, one worker at a time under
the original hard cap. Interrupted replay attempts are never reused.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

SCHEMA = "pcc.stage2-worker-diagnostic-checkpoint.v1"
MANIFEST = "pcc.frontends.python.codegen_worker.v4"


class ResumeError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ResumeError(message)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def file_record(path):
    path = Path(path).resolve(strict=True)
    require(path.is_file(), f"not a regular file: {path}")
    return {"path": str(path), "sha256": digest(path)}


def verify(record):
    path = Path(record["path"])
    require(path.is_file() and digest(path) == record["sha256"],
            f"checkpoint input changed: {path}")
    return path


def atomic_json(path, value):
    path = Path(path)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False,
                                     encoding="utf-8") as stream:
        temp = Path(stream.name)
        try:
            json.dump(value, stream, sort_keys=True, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def atomic_copy(source, destination):
    destination = Path(destination)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            with Path(source).open("rb") as incoming:
                shutil.copyfileobj(incoming, stream)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temp, destination)
        finally:
            temp.unlink(missing_ok=True)


def read_manifest(path):
    raw = Path(path).read_text(encoding="utf-8")
    lines = raw.splitlines()
    require(raw.endswith("\n") and len(lines) > 13 and lines[0] == MANIFEST,
            "not an exact V4 worker manifest")
    require(lines[4] == "codegen" and lines[5] and lines[7] == "on",
            "only ordinary scaffold codegen with frozen ASTs is supported")
    try:
        siblings = int(lines[9])
        require(siblings >= 0, "negative sibling count")
        cursor = 10 + siblings
        count = int(lines[cursor])
        cursor += 1
        require(count > 0, "empty module graph")
        modules = []
        for index in range(count):
            ordinal, name, source = lines[cursor + index].split("\t")
            require(ordinal == str(index) and name and source,
                    "invalid module ordinal or identity")
            modules.append((name, source))
        cursor += count
        require(len(lines) == cursor + 2 and lines[cursor] == "1",
                "only singleton worker assignments are supported")
        index = int(lines[cursor + 1])
        require(0 <= index < count, "invalid worker index")
    except (IndexError, ValueError) as exc:
        raise ResumeError("malformed worker manifest") from exc
    return {"lines": lines, "modules": modules, "index": index, "result": lines[1],
            "artifact_dir": lines[2], "exports": lines[3], "ast_dir": lines[5],
            "graph": lines[3:cursor]}


def validate_elf(path):
    """Cheap exact format/bounds gate; full link verification remains required."""
    size = Path(path).stat().st_size
    with Path(path).open("rb") as stream:
        header = stream.read(64)
    require(len(header) == 64 and header[:7] == b"\x7fELF\x02\x01\x01",
            "not ELF64 little endian")
    etype, machine, version, _, phoff, shoff, _, ehsize, _, phnum, entsize, count, strings = (
        struct.unpack_from("<HHIQQQIHHHHHH", header, 16))
    require(etype == 1 and machine == 62 and version == 1 and ehsize == 64
            and phoff == phnum == 0 and entsize == 64 and count > 0
            and 0 < strings < count and shoff >= 64 and shoff + count * 64 <= size,
            "invalid ELF64 x86-64 relocatable header")


def validate_result(result, index, module, artifact_dir):
    path = Path(result)
    raw = path.read_text(encoding="utf-8")
    require(raw.endswith("\n") and len(raw.splitlines()) == 1,
            "missing complete singleton worker terminal row")
    fields = raw.rstrip("\n").split("\t")
    require(len(fields) == 12 and fields[:5] == ["OK", str(index), module, "0", "0"],
            "worker result is not a no-fallback singleton OK")
    ir = Path(artifact_dir) / f"module_{index}.ll"
    pco = Path(artifact_dir) / f"module_{index}.direct.pco"
    require(fields[6] == str(ir) and fields[10:] == ["PCO", str(pco)]
            and ir.is_file() and ir.stat().st_size == 0,
            "unexpected worker artifact or text handoff")
    require(all(fields[i].isdigit() for i in (5, 7, 8, 9)), "invalid worker counters")
    validate_elf(pco)
    return pco


def retired_indices(stderr):
    """Only the actual coordinator successful-retire event is admissible."""
    found = set()
    for line in Path(stderr).read_text(encoding="utf-8").splitlines():
        if "pcc frontend admission event=retire" not in line or "phase='codegen'" not in line:
            continue
        match = re.search(r"\bindices=\[(\d+)\]\s+modules=\[", line)
        require(match is not None and re.search(r"\bmodule_count=1(?:\s|$)", line) is not None,
                "non-singleton successful retire")
        index = int(match[1])
        require(index not in found, "duplicate successful worker retire")
        found.add(index)
    return found


def git(source, *args):
    return subprocess.check_output(["git", "-C", str(source), *args])


def source_record(source_root, commit, path):
    path = Path(path).resolve(strict=True)
    try:
        relative = path.relative_to(source_root).as_posix()
    except ValueError as exc:
        raise ResumeError(f"source is outside original checkout: {path}") from exc
    raw = git(source_root, "show", commit + ":" + relative)
    return {"path": str(path), "sha256": hashlib.sha256(raw).hexdigest()}


def _read_plan(root):
    return json.loads((root / "plan.json").read_text(encoding="utf-8"))


def capture(*, checkpoint, guard, manifests, commit, compiler_sha):
    root = Path(checkpoint).absolute()
    require(not root.exists(), "refusing existing checkpoint")
    guard, manifests = Path(guard).resolve(strict=True), Path(manifests).resolve(strict=True)
    original = json.loads(guard.read_text(encoding="utf-8"))
    env = original["environment"]
    source = Path(original["cwd"]).resolve(strict=True)
    command = original["command"]
    compiler = Path(command[0]).resolve(strict=True)
    require(command == [str(compiler), "--backend", "self", str(source / "pcc/__main__.py"),
                        "-o", command[-1]] and Path(command[-1]).name == "pcc2",
            "not an original native Stage2 self-backend command")
    require(original["status"] == "RUNNING" and "returncode" not in original,
            "capture expects an interrupted, non-terminal original guard")
    require(git(source, "rev-parse", "HEAD").decode().strip() == commit
            and digest(compiler) == compiler_sha,
            "original commit or independently supplied compiler SHA differs")
    cap = original["max_tree_rss_bytes"]
    require(type(cap) is int and 0 < cap <= 16 * 1024**3, "invalid original RSS cap")
    require(env["PCC_DIRECT_INDEXED_NATIVE_OBJECT"] == "1"
            and env["PCC_DIRECT_INDEXED_SIDECAR"] == "0"
            and env["PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK"] == "1"
            and env["PCC_HOST_PYTHON"] == env["PCC_HOST_PCC"] == "/usr/bin/false"
            and env["PCC_PY_FRONTEND_IR_CACHE"] == env["PCC_SELF_BACKEND_OBJECT_CACHE"] == "0",
            "original run is not the supported no-fallback direct PCO configuration")
    paths = sorted(manifests.glob("worker_*.manifest"))
    require(paths, "missing worker manifests")
    entries = {}
    first = read_manifest(paths[0])
    for manifest in paths:
        m = read_manifest(manifest)
        i = m["index"]
        require(m["graph"] == first["graph"] and m["artifact_dir"] == first["artifact_dir"]
                and i not in entries, "mixed or duplicate worker graph")
        module, source_path = m["modules"][i]
        require(Path(m["result"]).parent == manifests, "unexpected terminal result directory")
        entries[i] = {"module": module, "manifest": file_record(manifest),
                      "source": source_record(source, commit, source_path),
                      "ast": file_record(Path(m["ast_dir"]) / f"module_{i}.json")}
    require(set(entries) == set(range(len(first["modules"]))),
            "missing singleton worker assignments")
    stderr = guard.parent / "target.stderr"
    retired = retired_indices(stderr)
    require(retired <= set(entries), "retired worker outside frozen graph")
    root.mkdir(parents=True)
    (root / "receipts").mkdir()
    (root / "objects").mkdir()
    for i in sorted(retired):
        m = read_manifest(entries[i]["manifest"]["path"])
        try:
            pco = validate_result(m["result"], i, entries[i]["module"], m["artifact_dir"])
        except (OSError, ResumeError):
            # Worker output may be missing/corrupt; do not admit it.
            continue
        target = root / "objects" / f"module_{i}.direct.pco"
        atomic_copy(pco, target)
        require(digest(target) == digest(pco), "imported PCO copy differs")
        atomic_json(root / "receipts" / f"{i}.json", {
            "index": i, "module": entries[i]["module"], "kind": "original-retire",
            "artifact": file_record(target), "original_result": file_record(m["result"]),
            "original_retire_log": file_record(stderr),
            "manifest_sha256": entries[i]["manifest"]["sha256"],
        })
    plan = {"schema": SCHEMA, "source_commit": commit, "source_root": str(source),
            "compiler": file_record(compiler), "guard": file_record(guard),
            "exports": file_record(first["exports"]), "cap": cap,
            "timeout": original["timeout_s"], "environment": env,
            "runtime": [file_record(env[key]) for key in
                        ("PCC_RUNTIME_ARCHIVE", "PCC_THREADED_RUNTIME_ARCHIVE")],
            "entries": [entries[i] for i in range(len(entries))]}
    atomic_json(root / "plan.json", plan)
    return plan


def verify_plan(root, plan):
    require(plan["schema"] == SCHEMA, "unsupported checkpoint")
    source = Path(plan["source_root"])
    require(git(source, "rev-parse", "HEAD").decode().strip() == plan["source_commit"],
            "source commit changed")
    require(not git(source, "status", "--porcelain", "--untracked-files=no", "--", "pcc"),
            "source checkout is dirty; restore the frozen source before replay")
    for key in ("compiler", "guard", "exports"):
        verify(plan[key])
    for row in plan["runtime"]:
        verify(row)
    for row in plan["entries"]:
        for key in ("source", "ast", "manifest"):
            verify(row[key])


def validate_replay_guard(guard, plan, attempt):
    expected_command = [plan["compiler"]["path"], "--pcc-python-multi-codegen-worker",
                        str(attempt / "worker.manifest")]
    require(guard["status"] == "COMPLETE" and guard["returncode"] == 0
            and guard["command"] == expected_command
            and guard["max_tree_rss_bytes"] == plan["cap"]
            and guard["peak_tree_rss_bytes"] <= plan["cap"],
            "replay guard did not attest exact bounded native command")
    env = guard["environment"]
    require(env["PCC_HOST_PYTHON"] == env["PCC_HOST_PCC"] == "/usr/bin/false"
            and env["PCC_DIRECT_INDEXED_NATIVE_OBJECT"] == "1"
            and env["PCC_DIRECT_INDEXED_SIDECAR"] == "0"
            and env["PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK"] == "1"
            and env["PCC_PY_FRONTEND_IR_CACHE"] == env["PCC_SELF_BACKEND_OBJECT_CACHE"] == "0",
            "replay worker environment did not attest no fallback")
    for key in ("PCC_RUNTIME_ARCHIVE", "PCC_THREADED_RUNTIME_ARCHIVE", "PCC_SOURCE_ROOT"):
        require(env[key] == plan["environment"][key], "replay runtime/source configuration changed")


def reusable(root, i, row, plan=None):
    path = root / "receipts" / f"{i}.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        require(value["index"] == i and value["module"] == row["module"]
                and value["manifest_sha256"] == row["manifest"]["sha256"],
                "receipt does not belong to this worker")
        expected_path = root / "objects" / f"module_{i}.direct.pco"
        require(verify(value["artifact"]) == expected_path, "receipt references another object")
        validate_elf(expected_path)
        if value["kind"] == "original-retire":
            verify(value["original_result"])
            require(i in retired_indices(verify(value["original_retire_log"])),
                    "missing original successful retire")
        elif value["kind"] == "replay":
            guard = json.loads(verify(value["guard"]).read_text(encoding="utf-8"))
            require(plan is not None, "replay receipt requires checkpoint identity")
            attempt = Path(value["guard"]["path"]).parent
            validate_replay_guard(guard, plan, attempt)
            replay_manifest = verify(value["replay_manifest"])
            require(replay_manifest == attempt / "worker.manifest", "wrong replay manifest")
            original = read_manifest(row["manifest"]["path"])["lines"]
            rewritten = read_manifest(replay_manifest)["lines"]
            original[1], original[2] = str(attempt / "worker.tsv"), str(attempt)
            require(original == rewritten, "replay manifest inputs differ")
            result = verify(value["terminal_result"])
            require(result == attempt / "worker.tsv", "wrong replay result")
            pco = validate_result(result, i, row["module"], attempt)
            require(digest(pco) == value["artifact"]["sha256"], "published PCO differs from replay")
        else:
            raise ResumeError("unknown receipt kind")
        return True
    except (OSError, KeyError, TypeError, ValueError):
        return False


def replay(root, plan, limit):
    verify_plan(root, plan)
    compiler = plan["compiler"]["path"]
    source = Path(plan["source_root"])
    guard_runner = Path(__file__).with_name("run_process_tree_sample.py").resolve()
    count = 0
    for i, row in enumerate(plan["entries"]):
        if reusable(root, i, row, plan):
            continue
        if count == limit:
            break
        # A new private attempt directory, never reuse an incomplete attempt.
        attempt = Path(tempfile.mkdtemp(prefix=f"worker-{i}-", dir=root))
        result = attempt / "worker.tsv"
        lines = read_manifest(verify(row["manifest"]))["lines"]
        lines[1], lines[2] = str(result), str(attempt)
        manifest = attempt / "worker.manifest"
        manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
        env = dict(plan["environment"])
        for key in ("PCC_WORKER_TREE_STATE_PATH", "PCC_WORKER_TREE_RECOVERY",
                    "PCC_WORKER_TREE_BUDGET_BYTES"):
            env.pop(key, None)
        for key, name in (("HOME", "home"), ("TMPDIR", "tmp"), ("XDG_CACHE_HOME", "cache"),
                          ("PYTHONPYCACHEPREFIX", "pycache")):
            directory = attempt / name
            directory.mkdir()
            env[key] = str(directory)
        env.update(PCC_PY_FRONTEND_JOBS="1", PCC_SELF_BACKEND_JOBS="1",
                   PCC_HOST_PYTHON="/usr/bin/false", PCC_HOST_PCC="/usr/bin/false")
        guard = attempt / "guard.json"
        cmd = [sys.executable, str(guard_runner), "--result", str(guard),
               "--samples", str(attempt / "rss.tsv"), "--stdout", str(attempt / "stdout"),
               "--stderr", str(attempt / "stderr"), "--cwd", str(source),
               "--timeout", str(plan["timeout"]), "--max-tree-rss-bytes", str(plan["cap"]),
               "--", compiler, "--pcc-python-multi-codegen-worker", str(manifest)]
        completed = subprocess.run(cmd, cwd=source, env=env, check=False)
        receipt = json.loads(guard.read_text(encoding="utf-8"))
        require(completed.returncode == 0, "replayed worker did not complete")
        validate_replay_guard(receipt, plan, attempt)
        pco = validate_result(result, i, row["module"], attempt)
        # Detect concurrent edits before publishing the reusable artifact.
        verify_plan(root, plan)
        target = root / "objects" / f"module_{i}.direct.pco"
        atomic_copy(pco, target)
        require(digest(target) == digest(pco), "replay PCO copy differs")
        atomic_json(root / "receipts" / f"{i}.json", {
            "index": i, "module": row["module"], "kind": "replay",
            "manifest_sha256": row["manifest"]["sha256"], "artifact": file_record(target),
            "guard": file_record(guard), "terminal_result": file_record(result),
            "replay_manifest": file_record(manifest),
        })
        count += 1
    valid = sum(reusable(root, i, row, plan) for i, row in enumerate(plan["entries"]))
    print(f"diagnostic workers {valid}/{len(plan['entries'])}; not a completed Stage2")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    freeze = sub.add_parser("capture")
    freeze.add_argument("--checkpoint", required=True)
    freeze.add_argument("--guard", required=True)
    freeze.add_argument("--manifests", required=True)
    freeze.add_argument("--commit", required=True)
    freeze.add_argument("--compiler-sha", required=True)
    run = sub.add_parser("replay")
    run.add_argument("--checkpoint", required=True)
    run.add_argument("--limit", type=int, default=1)
    options = parser.parse_args()
    root = Path(options.checkpoint).absolute()
    if options.mode == "capture":
        plan = capture(checkpoint=root, guard=options.guard, manifests=options.manifests,
                       commit=options.commit, compiler_sha=options.compiler_sha)
        valid = sum(reusable(root, i, row, plan) for i, row in enumerate(plan["entries"]))
        print(f"captured {valid}/{len(plan['entries'])} successful objects; diagnostic only")
    else:
        import fcntl

        require(options.limit > 0, "limit must be positive")
        with (root / "replay.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ResumeError("checkpoint replay is already running") from exc
            replay(root, _read_plan(root), options.limit)


if __name__ == "__main__":
    main()
