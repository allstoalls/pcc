"""Execute the sealed PIDX provider with the owned Linux x64 runtime.

The object payload is synthetic: this proves the real handoff/codec protocol,
not actual backend emission, a native compiler pipeline, or a timing claim.
"""

import hashlib
import json
import os
from pathlib import Path
import sys

import pytest

from tests.python.owned_regression_support import explicit_owned_runtime
from tests.python.process_timeout import run_process_group_timeout


PROBE = r'''import hashlib
import os
import sys
from pcc.frontends.python.pipeline_indexed_handoff import REQUEST_SCHEMA, RESOURCE_TOKEN_ENV, ENV_SEAL, write_request, publish_handoff, prepare_handoff_task, validate_handoff_input, validate_handoff_module, publish_handoff_result, retire_handoff_task
from pcc.backend.self_backend_ir import GlobalDef, ParsedModule, TypeDesc
from pcc.backend.self_backend_indexed_codec import encode_indexed_module_file, decode_indexed_module_file

def main():
    assert sys.implementation.name == "pcc"
    root = sys.argv[1]
    manifest = os.path.join(root, "worker.manifest")
    result = os.path.join(root, "worker.tsv")
    stem = os.path.join(root, "module_0.direct")
    request = stem + ".pidx.request.json"
    sidecar = stem + ".pidx"
    output = stem + ".pco"
    seal = stem + ".pidx.seal.json"
    receipt = stem + ".pco.receipt.json"
    target = "x86_64-unknown-linux-gnu"
    lines = ["pcc.frontends.python.codegen_worker.v4", result, root, "", "codegen",
             "", "probe", "on", "0", "0", "1", "0\tprobe\t" + os.path.join(root, "probe.py"), "1", "0"]
    raw = ("\n".join(lines) + "\n").encode("utf-8")
    with open(manifest, "xb") as stream:
        stream.write(raw)
    fields = {"schema": REQUEST_SCHEMA, "manifest_path": manifest,
              "manifest_sha256": hashlib.sha256(raw).hexdigest(), "source_identity": "probe-source",
              "index": 0, "module": "probe", "target": target, "passes": [],
              "sidecar_path": sidecar, "output_path": output, "seal_path": seal, "receipt_path": receipt}
    print("request", flush=True)
    write_request(request, fields)
    token = "a" * 64
    os.environ[RESOURCE_TOKEN_ENV] = token
    module = ParsedModule(target, (GlobalDef("literal", TypeDesc("int", 32), "42", True, True),), (), None)
    if len(sys.argv) > 2:
        module = decode_indexed_module_file(sys.argv[2])
        assert module.triple == target and len(module.functions) > 0
        print("real kernel functions", len(module.functions), flush=True)
    print("seal", flush=True)
    assert publish_handoff(request, manifest, 0, "probe", module, [], False, False, encode_indexed_module_file) == sidecar
    with open(result, "xb") as stream:
        stream.write(("\t".join(["OK", "0", "probe", "0", "0", "0", os.path.join(root, "module_0.ll"), "PIDX", sidecar]) + "\n").encode("utf-8"))
    task = {"class": "probe", "depends_on": 0, "handoff_request": request,
            "handoff_source_identity": "probe-source", "input_ready": False}
    print("prepare", flush=True)
    rejected = False
    try:
        prepare_handoff_task(task, "c" * 64)
    except Exception as exc:
        assert "stale frontend token" in str(exc)
        rejected = True
    assert rejected and not task["input_ready"]
    prepare_handoff_task(task, token)
    os.environ[ENV_SEAL] = "c" * 64
    rejected = False
    try:
        validate_handoff_input(request, sidecar, output, "PCO")
    except Exception as exc:
        assert "backend seal digest mismatch" in str(exc)
        rejected = True
    assert rejected
    os.environ[ENV_SEAL] = task["handoff_seal_sha256"]
    print("validate", flush=True)
    validate_handoff_input(request, sidecar, output, "PCO")
    decoded = decode_indexed_module_file(sidecar)
    if len(sys.argv) <= 2:
        assert decoded.globals_[0].initializer == "42"
    else:
        assert len(decoded.functions) == len(module.functions)
    validate_handoff_module(request, decoded)
    os.environ[RESOURCE_TOKEN_ENV] = "b" * 64
    with open(output, "xb") as stream:
        stream.write(b"synthetic protocol output")
    print("receipt", flush=True)
    publish_handoff_result(request)
    rejected = False
    try:
        retire_handoff_task(task, "c" * 64)
    except Exception as exc:
        assert "backend receipt binding/token mismatch" in str(exc)
        rejected = True
    assert rejected and os.path.isfile(sidecar) and os.path.isfile(seal)
    retire_handoff_task(task, "b" * 64)
    assert not os.path.exists(sidecar) and not os.path.exists(seal)
    assert os.path.isfile(receipt) and os.path.isfile(output)
    print("HANDOFF_NATIVE_PROTOCOL_OK")

main()
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64",))
def test_native_sealed_handoff_provider_retirement(tmp_path, monkeypatch, explicit_owned_runtime):
    from pcc.backend.self_backend_indexed_codec import encode_indexed_module_file
    from pcc.backend.self_backend_parse import parse_self_backend_module
    from pcc.frontends.python.pipeline import compile_python_multi
    from scripts.owned_image_linkage import inspect_owned_image

    assert sys.implementation.name == "cpython"
    root = Path(__file__).resolve().parents[2]
    probe = tmp_path / "provider_probe.py"
    probe.write_text(PROBE, encoding="utf-8")
    binary = tmp_path / "provider_probe"
    names = ["probe", "pcc.frontends.python.pipeline_indexed_handoff",
             "pcc.backend.self_backend_ir", "pcc.backend.self_backend_indexed_codec",
             "pcc.ir.support._float_bits"]
    sources = [str(probe)] + [
        str(root / (name.replace(".", "/") + ".py")) for name in names[1:]
    ]
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "2")
    monkeypatch.setenv("PCC_SELF_BACKEND_JOBS", "2")
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    compile_python_multi(
        sources, str(binary), module_names=names, entry_module="probe",
        backend="self", ir_scaffold_mode="on",
        runtime_archive=str(explicit_owned_runtime),
    )
    assert inspect_owned_image(binary.read_bytes())["libpython"] == "off"
    # Construct a real nonempty indexed function through the owned parser and
    # codec, not an invented shape or a prebuilt binary in the repository.
    source = (
        'target triple = "x86_64-unknown-linux-gnu"\n'
        "define i64 @probe(i64 %x) {\nentry:\n"
        "  %r = add i64 %x, 1\n  ret i64 %r\n}\n"
    )
    module = parse_self_backend_module(source)
    assert len(module.functions) == 1 and module.functions[0].indexed_kernel is not None
    pidx = tmp_path / "function.pidx"
    encode_indexed_module_file(str(pidx), module)
    expected_pidx = hashlib.sha256(pidx.read_bytes()).hexdigest()
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/nonexistent/host-python",
                       PCC_HOST_PCC="/nonexistent/host-pcc")
    for case in ("empty", "function"):
        output_root = tmp_path / case
        output_root.mkdir()
        command = [str(binary), str(output_root)]
        expected_lines = ["request", "seal", "prepare", "validate", "receipt",
                          "HANDOFF_NATIVE_PROTOCOL_OK"]
        if case == "function":
            command.append(str(pidx))
            expected_lines.insert(1, "real kernel functions 1")
        result = run_process_group_timeout(command, env=environment, timeout=30)
        assert (result.returncode, result.stdout.splitlines(), result.stderr) == (
            0, expected_lines, "",
        )
        stem = output_root / "module_0.direct"
        assert not Path(str(stem) + ".pidx").exists()
        assert not Path(str(stem) + ".pidx.seal.json").exists()
        receipt = json.loads(Path(str(stem) + ".pco.receipt.json").read_text())
        object_bytes = Path(str(stem) + ".pco").read_bytes()
        assert object_bytes == b"synthetic protocol output"
        assert receipt["output_sha256"] == hashlib.sha256(object_bytes).hexdigest()
        assert receipt["output_size"] == len(object_bytes)
        if case == "function":
            assert receipt["pidx_sha256"] == expected_pidx
            assert receipt["pidx_size"] == pidx.stat().st_size
