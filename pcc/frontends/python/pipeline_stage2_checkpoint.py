"""Process-interruption checkpoints for guarded native Stage2 direct objects.

The bootstrap controller holds an inherited exclusive lease. The native
coordinator regenerates and compares the complete graph before reuse, and
only its successful child retire commits an object receipt. The existing
owned linker still validates every object. This does not survive loss of the
checkpoint filesystem and is not uninterrupted cold-performance evidence.
"""
from __future__ import annotations

import hashlib
import os

# Low-level canonical encoding and path/SHA helpers only. Stage1 semantic
# envelopes, routes and worker skip-mask protocol remain strictly separate.
from pcc.frontends.python.pipeline_stage1_checkpoint import (
    CheckpointError as PathError, _canonical_json, _path, _read_json, _root, canonical_digest, file_sha256,
)

PREFIX = "PCC_STAGE2_CHECKPOINT_"
BUILD = "pcc.stage2-checkpoint.build.v1"
GRAPH = "pcc.stage2-checkpoint.graph.v1"
RECEIPT = "pcc.stage2-checkpoint.module.v1"
MANIFEST = "pcc.frontends.python.codegen_worker.v4"
_SEQUENCE = 0


class Stage2CheckpointError(ValueError):
    pass


def _require(condition, message):
    if not condition:
        raise Stage2CheckpointError(message)


def _env(name):
    return str(os.environ.get(PREFIX + name, "") or "")


def _write(root, relative, data):
    """Fsync file contents and atomically publish; never trust a temp name.

    These native writes cover process interruption. An OS/storage power loss
    can lose directory entries; missing or inconsistent receipts are misses.
    """
    global _SEQUENCE
    destination = _path(root, relative)
    _SEQUENCE += 1
    temporary = _path(root, relative + ".tmp." + str(os.getpid()) + "." + str(_SEQUENCE))
    created = False
    try:
        with open(temporary, "xb") as stream:
            created = True
            _require(stream.write(data) == len(data), "short checkpoint write")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    finally:
        if created and os.path.exists(temporary):
            os.unlink(temporary)


def _json(root, relative, payload):
    _write(root, relative, (_canonical_json(payload) + "\n").encode("ascii"))


def _copy(source, root, relative, digest):
    global _SEQUENCE
    destination = _path(root, relative)
    _SEQUENCE += 1
    temporary = _path(root, relative + ".tmp." + str(os.getpid()) + "." + str(_SEQUENCE))
    created = False
    try:
        with open(source, "rb") as reader:
            with open(temporary, "xb") as writer:
                created = True
                while True:
                    data = reader.read(1048576)
                    if not data:
                        break
                    _require(writer.write(data) == len(data), "short checkpoint object copy")
                writer.flush()
                os.fsync(writer.fileno())
        _require(file_sha256(temporary) == digest, "checkpoint copy differs")
        os.replace(temporary, destination)
    finally:
        if created and os.path.exists(temporary):
            os.unlink(temporary)
    return destination


def _valid_elf(path):
    # The full ELF relocation/symbol/stackmap validation remains in the
    # ordinary owned linker. Cheap format/bounds checks reject a partial file
    # before receipt publication without materializing another object graph.
    with open(path, "rb") as stream:
        data = stream.read(64)
    _require(len(data) == 64 and data[:7] == b"\x7fELF\x02\x01\x01",
             "checkpoint object is not ELF64 little-endian")
    import struct
    fields = struct.unpack_from("<HHIQQQIHHHHHH", data, 16)
    _require(fields[0] == 1 and fields[1] == 62 and fields[2] == 1
             and fields[4] == 0 and fields[7] == 64 and fields[9] == 0
             and fields[10] == 64 and fields[11] > 0
             and 0 < fields[12] < fields[11] and fields[5] >= 64
             and fields[5] + fields[11] * 64 <= os.path.getsize(path),
             "checkpoint object has malformed ELF64 ET_REL header")


def _manifest(path, index):
    with open(path, "r", encoding="utf-8") as stream:
        text = stream.read()
    lines = text.splitlines()
    _require(text.endswith("\n") and len(lines) > 13 and lines[0] == MANIFEST
             and lines[4] == "codegen" and lines[7] == "on"
             and lines[-2] == "1" and lines[-1] == str(index),
             "checkpoint requires an ordinary singleton V4 scaffold manifest")
    for position in (1, 2, 3, 5):
        _require(os.path.isabs(lines[position]), "checkpoint manifest path is not absolute")
    normalized = list(lines)
    # The new attempt owns different generated artifact paths. Only those
    # paths change; source closure, order, assignments and every other field
    # remain exact. Graph hashes separately bind AST and export *bytes*.
    for position in (1, 2, 3, 5):
        normalized[position] = ""
    return lines, hashlib.sha256(("\n".join(normalized) + "\n").encode("utf-8")).hexdigest()


def _build(root, build_digest):
    envelope = _read_json(root, "build.json")
    payload = envelope["payload"]
    _require(envelope["schema"] == BUILD and envelope["identity_sha256"] == build_digest
             and canonical_digest(payload) == build_digest
             and payload["stage"] == 2 and payload["owner"] == "native-pcc1"
             and payload["target"] == "x86_64-unknown-linux-gnu",
             "Stage2 checkpoint build identity mismatch")
    return payload


def _graph(root, build_digest):
    envelope = _read_json(root, "graph.json")
    _require(envelope["schema"] == GRAPH and envelope["build"] == build_digest
             and canonical_digest(envelope["payload"]) == envelope["identity_sha256"],
             "Stage2 checkpoint graph identity mismatch")
    return envelope


def prepare(root, build_digest, attempt, compiler, runtime, src_paths, module_names,
            chunks, manifests, exports_path, ast_dir):
    """Compare the full regenerated graph before restoring any object."""
    root = _root(root)
    _require(bool(attempt) and len(chunks) == len(manifests) == len(module_names)
             and len(src_paths) == len(module_names), "invalid Stage2 checkpoint assignment")
    build = _build(root, build_digest)
    compiler = os.path.abspath(compiler)
    runtime = os.path.abspath(runtime)
    compiler_sha = file_sha256(compiler)
    runtime_sha = file_sha256(runtime)
    _require(build["compiler"]["path"] == compiler
             and build["compiler"]["sha256"] == compiler_sha
             and build["runtime"]["path"] == runtime
             and build["runtime"]["sha256"] == runtime_sha,
             "Stage2 checkpoint compiler/runtime changed")
    entries = [None for _ in module_names]
    for position, chunk in enumerate(chunks):
        _require(len(chunk) == 1, "Stage2 checkpoint requires singleton assignments")
        index = chunk[0]
        _require(0 <= index < len(entries) and entries[index] is None,
                 "duplicate or invalid Stage2 worker assignment")
        lines, normalized = _manifest(manifests[position], index)
        _require(lines[3] == exports_path and lines[5] == ast_dir,
                 "Stage2 checkpoint manifest graph paths differ")
        path = os.path.abspath(src_paths[index])
        ast_path = os.path.join(ast_dir, "module_" + str(index) + ".json")
        entries[index] = {
            "index": index, "name": module_names[index], "source_path": path,
            "source_sha256": file_sha256(path), "ast_sha256": file_sha256(ast_path),
            "manifest_sha256": normalized,
        }
    _require(all(row is not None for row in entries), "missing Stage2 worker assignment")
    graph = {
        "compiler_path": compiler, "compiler_sha256": compiler_sha,
        "runtime_path": runtime, "runtime_sha256": runtime_sha,
        "exports_sha256": file_sha256(exports_path), "entries": entries,
    }
    digest = canonical_digest(graph)
    envelope = {"schema": GRAPH, "build": build_digest, "identity_sha256": digest,
                "payload": graph}
    if os.path.exists(_path(root, "graph.json")):
        _require(_graph(root, build_digest) == envelope,
                 "Stage2 checkpoint regenerated graph differs")
    else:
        _json(root, "graph.json", envelope)
    return {"root": root, "build": build_digest, "graph_digest": digest,
            "graph": graph, "attempt": attempt, "exports_path": exports_path,
            "ast_dir": ast_dir}


def _artifacts(lines, index):
    result, directory = lines[1], lines[2]
    ir = os.path.join(directory, "module_" + str(index) + ".ll")
    packed = os.path.join(directory, "module_" + str(index) + ".direct.pco")
    return result, ir, packed


def _row(fields, entry, lines):
    _require(len(fields) == 12 and fields[:5] == [
        "OK", str(entry["index"]), entry["name"], "0", "0"],
        "Stage2 checkpoint worker result is not singleton no-fallback OK")
    _, ir, packed = _artifacts(lines, entry["index"])
    _require(fields[6] == ir and fields[10:] == ["PCO", packed]
             and all(fields[i].isdigit() for i in (5, 7, 8, 9)),
             "Stage2 checkpoint worker result is not an exact direct PCO")


def _module_root(context, index):
    return "modules/" + str(index)


def retire(context, task, argv, token):
    """Invoked only after the resource pool's successful terminal observation."""
    graph = context["graph"]
    _require(task["diagnostic_phase"] == "codegen" and len(task["diagnostic_indices"]) == 1
             and len(argv) == 3 and os.path.abspath(argv[0]) == graph["compiler_path"]
             and argv[1] == "--pcc-python-multi-codegen-worker" and bool(token),
             "invalid Stage2 retirement owner")
    index = task["diagnostic_indices"][0]
    entry = graph["entries"][index]
    _require(task["diagnostic_modules"] == [entry["name"]], "wrong retired module")
    manifest = argv[2]
    lines, normalized = _manifest(manifest, index)
    actual_manifest = file_sha256(manifest)
    _require(normalized == entry["manifest_sha256"] and task["source_identity"] == "|".join([
        actual_manifest, entry["source_sha256"], entry["ast_sha256"], graph["exports_sha256"]]),
        "Stage2 checkpoint scheduled manifest identity differs")
    ast_path = os.path.join(lines[5], "module_" + str(index) + ".json")
    _require(file_sha256(entry["source_path"]) == entry["source_sha256"]
             and file_sha256(ast_path) == entry["ast_sha256"],
             "Stage2 checkpoint retired source/AST changed")
    result, ir, packed = _artifacts(lines, index)
    with open(result, "r", encoding="utf-8") as stream:
        text = stream.read()
    _require(text.endswith("\n") and len(text.splitlines()) == 1,
             "missing complete Stage2 terminal result row")
    fields = text.splitlines()[0].split("\t")
    _row(fields, entry, lines)
    _require(os.path.isfile(ir) and os.path.getsize(ir) == 0
             and not os.path.islink(packed), "Stage2 checkpoint requires ordinary direct objects")
    _valid_elf(packed)
    digest = file_sha256(packed)
    root = context["root"]
    # Durable object and exact manifest evidence precede receipt publication.
    _copy(packed, root, "objects/" + digest + ".pco", digest)
    evidence = _module_root(context, index) + "." + actual_manifest + ".manifest"
    _copy(manifest, root, evidence, actual_manifest)
    payload = {
        "schema": RECEIPT, "build": context["build"], "graph": context["graph_digest"],
        "attempt": context["attempt"], "token": str(token), "index": index,
        "name": entry["name"], "manifest_sha256": actual_manifest,
        "normalized_manifest_sha256": normalized, "row": fields,
        "object_sha256": digest, "object_size": os.path.getsize(packed),
    }
    payload["receipt_sha256"] = canonical_digest(payload)
    _json(root, _module_root(context, index) + ".json", payload)


def _object(context, entry):
    root = context["root"]
    index = entry["index"]
    base = _module_root(context, index)
    payload = _read_json(root, base + ".json")
    check = dict(payload)
    del check["receipt_sha256"]
    _require(canonical_digest(check) == payload["receipt_sha256"]
             and payload["schema"] == RECEIPT and payload["build"] == context["build"]
             and payload["graph"] == context["graph_digest"]
             and payload["index"] == index and payload["name"] == entry["name"]
             and bool(payload["attempt"]) and bool(payload["token"]), "invalid Stage2 receipt")
    manifest_digest = payload["manifest_sha256"]
    _require(len(manifest_digest) == 64 and all(ch in "0123456789abcdef" for ch in manifest_digest),
             "invalid Stage2 manifest digest")
    manifest = _path(root, base + "." + manifest_digest + ".manifest")
    lines, normalized = _manifest(manifest, index)
    _require(file_sha256(manifest) == payload["manifest_sha256"]
             and normalized == payload["normalized_manifest_sha256"] == entry["manifest_sha256"],
             "Stage2 committed manifest differs")
    _row(payload["row"], entry, lines)
    digest = payload["object_sha256"]
    _require(len(digest) == 64 and all(ch in "0123456789abcdef" for ch in digest),
             "invalid Stage2 object digest")
    packed = _path(root, "objects/" + digest + ".pco")
    _require(os.path.isfile(packed) and os.path.getsize(packed) == payload["object_size"]
             and file_sha256(packed) == digest, "Stage2 committed object differs")
    _valid_elf(packed)
    return payload, packed


def restore(context, index, manifest):
    """Restore independent current-attempt objects only from a valid receipt."""
    entry = context["graph"]["entries"][index]
    lines, normalized = _manifest(manifest, index)
    _require(normalized == entry["manifest_sha256"], "new Stage2 manifest differs")
    try:
        payload, packed = _object(context, entry)
    except (PathError, OSError, ValueError, KeyError, TypeError):
        return False
    result, ir, destination = _artifacts(lines, index)
    artifacts = _root(lines[2])
    root = context["root"]
    _require(artifacts != root and not artifacts.startswith(root + os.sep),
             "restored Stage2 objects require private attempt directory")
    _copy(packed, artifacts, os.path.basename(destination), payload["object_sha256"])
    _write(artifacts, os.path.basename(ir), b"")
    # Preserve original semantic metadata, never count historical CPU as this attempt.
    row = payload["row"]
    text = "\t".join(row[:6] + [ir, "0", "0", "0", "PCO", destination, "REUSED", "1"]) + "\n"
    _write(_root(os.path.dirname(result)), os.path.basename(result), text.encode("utf-8"))
    return True


def verify_graph_inputs(context):
    graph = context["graph"]
    _require(file_sha256(context["exports_path"]) == graph["exports_sha256"],
             "Stage2 checkpoint export graph changed")
    for entry in graph["entries"]:
        ast = os.path.join(context["ast_dir"], "module_" + str(entry["index"]) + ".json")
        _require(file_sha256(entry["source_path"]) == entry["source_sha256"]
                 and file_sha256(ast) == entry["ast_sha256"], "Stage2 graph source/AST changed")


def verify_link(root, build_digest, artifacts, runtime, native_exports, ir_bytes):
    """Check the exact ordered, production link inputs. No linker bypass."""
    root = _root(root)
    envelope = _graph(root, build_digest)
    graph = envelope["payload"]
    context = {"root": root, "build": build_digest, "graph_digest": envelope["identity_sha256"]}
    _require(not native_exports and len(artifacts) == len(graph["entries"])
             and os.path.abspath(runtime) == graph["runtime_path"]
             and file_sha256(runtime) == graph["runtime_sha256"]
             and file_sha256(graph["compiler_path"]) == graph["compiler_sha256"],
             "Stage2 checkpoint link build mismatch")
    total = 0
    for index, entry in enumerate(graph["entries"]):
        payload, _ = _object(context, entry)
        name, kind, path = artifacts[index]
        _require(name == entry["name"] and kind == "PCO"
                 and file_sha256(path) == payload["object_sha256"]
                 and file_sha256(entry["source_path"]) == entry["source_sha256"],
                 "Stage2 checkpoint ordered link input changed")
        total += int(payload["row"][5])
    _require(total == ir_bytes, "Stage2 checkpoint link metadata differs")
    attempt = _env("ATTEMPT")
    _require(len(attempt) == 32 and all(ch in "0123456789abcdef" for ch in attempt),
             "invalid Stage2 checkpoint attempt identity")
    _json(root, "attempts/" + attempt + "/link-ready.json", {
        "schema": "pcc.stage2-checkpoint.link-ready.v1", "build": build_digest,
        "graph": envelope["identity_sha256"], "attempt": attempt,
        "module_count": len(artifacts),
    })


def completed_count(root, build_digest):
    root = _root(root)
    envelope = _graph(root, build_digest)
    context = {"root": root, "build": build_digest, "graph_digest": envelope["identity_sha256"]}
    count = len(envelope["payload"]["entries"])
    for entry in envelope["payload"]["entries"]:
        _object(context, entry)
    return count
