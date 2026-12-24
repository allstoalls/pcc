"""Exercise the owned process pool with real sealed indexed handoffs.

The native subprocesses decode and re-encode an actual indexed function.
The PCO payload is synthetic: this checks lifecycle and admission, not
backend emission, full bootstrap, or a performance claim.
"""
import hashlib
import json
import os
from pathlib import Path
import sys

import pytest

from tests.python.owned_regression_support import explicit_owned_runtime
from tests.python.process_timeout import run_process_group_timeout

PROBE = r'''
import hashlib
import json
import os
import shlex
import sys
import time

from pcc.frontends.python.pipeline_indexed_handoff import (
    REQUEST_SCHEMA, RESOURCE_TOKEN_ENV, ENV_REQUEST, ENV_SEAL,
    write_request, publish_handoff, validate_handoff_input,
    validate_handoff_module, publish_handoff_result,
)
from pcc.frontends.python.worker_process_pool import run_resource_worker_processes
from pcc.frontends.python.worker_resource_plan import publish_worker_resource
from pcc.backend.self_backend_ir import GlobalDef, ParsedModule, TypeDesc
from pcc.backend.self_backend_indexed_codec import encode_indexed_module_file, decode_indexed_module_file

MIB = 1024 * 1024
TARGET = "x86_64-unknown-linux-gnu"


def save(path, raw):
    with open(path, "xb") as stream:
        assert stream.write(raw) == len(raw)


def read_json(path):
    with open(path, "r", encoding="utf-8") as stream:
        return json.loads(stream.read())


def command(args):
    return " ".join([shlex.quote(os.path.abspath(sys.argv[0]))]
                    + [shlex.quote(value) for value in args])


def frontend(request_path, manifest_path, index, module_name, result, stem, input_path):
    assert os.environ[ENV_REQUEST] == request_path
    assert len(os.environ[RESOURCE_TOKEN_ENV]) == 64
    module = decode_indexed_module_file(input_path)
    assert module.triple == TARGET and len(module.functions) == 1
    publish_worker_resource("started")
    if index:
        root = os.path.dirname(stem)
        save(os.path.join(root, "fe-live-" + str(index)), b"started")
        deadline = time.monotonic() + 10.0
        while not os.path.isfile(os.path.join(root, "fe-live-" + str(3 - index))):
            assert time.monotonic() < deadline, "native FE overlap was not admitted"
            time.sleep(0.005)
    sidecar = publish_handoff(request_path, manifest_path, index, module_name, module,
                              [], False, False, encode_indexed_module_file)
    assert sidecar == stem + ".pidx"
    ir_path = os.path.join(os.path.dirname(stem), "module_" + str(index) + ".ll")
    save(result, ("\t".join(["OK", str(index), module_name, "0", "0", "0",
                              ir_path, "PIDX", sidecar]) + "\n").encode("utf-8"))
    publish_worker_resource("complete")


def backend(request_path, stem, index):
    assert os.environ[ENV_REQUEST] == request_path
    assert len(os.environ[ENV_SEAL]) == 64
    assert len(os.environ[RESOURCE_TOKEN_ENV]) == 64
    publish_worker_resource("started")
    sidecar, output = stem + ".pidx", stem + ".pco"
    validate_handoff_input(request_path, sidecar, output, "PCO")
    module = decode_indexed_module_file(sidecar)
    assert module.triple == TARGET and len(module.functions) == 1
    validate_handoff_module(request_path, module)
    save(output, ("synthetic PCO " + str(index)).encode("utf-8"))
    publish_handoff_result(request_path)
    publish_worker_resource("complete")


def main(root, input_path):
    tasks = []
    commands = []
    # First pair calibrates unknown native FE/BE, then two same-class peers.
    for index in range(3):
        module_name = "probe" + str(index)
        manifest_path = os.path.join(root, "worker_" + str(index) + ".manifest")
        result = os.path.join(root, "worker_" + str(index) + ".tsv")
        stem = os.path.join(root, "module_" + str(index) + ".direct")
        request_path = stem + ".pidx.request.json"
        raw = ("\n".join(["pcc.frontends.python.codegen_worker.v4", result, root,
                          "", "codegen", "", "probe0", "on", "0", "0", "3",
                          "0\tprobe0\t" + os.path.join(root, "probe0.py"),
                          "1\tprobe1\t" + os.path.join(root, "probe1.py"),
                          "2\tprobe2\t" + os.path.join(root, "probe2.py"),
                          "1", str(index)]) + "\n").encode("utf-8")
        save(manifest_path, raw)
        source_identity = "native-probe-source-" + str(index)
        fields = {"schema": REQUEST_SCHEMA, "manifest_path": manifest_path,
                  "manifest_sha256": hashlib.sha256(raw).hexdigest(),
                  "source_identity": source_identity, "index": index, "module": module_name,
                  "target": TARGET, "passes": [], "sidecar_path": stem + ".pidx",
                  "output_path": stem + ".pco", "seal_path": stem + ".pidx.seal.json",
                  "receipt_path": stem + ".pco.receipt.json"}
        write_request(request_path, fields)
        # Exact positive fixture budget; no compiler throughput claim.
        frontend_task = {"class": "native-sealed-fixture-fe", "inputs": [1],
                         "estimate_bytes": 0, "calibrate_before_peers": True, "report_path": stem + ".fe.rss",
                         "handoff_slot": 2 * index, "depends_on": -1, "restartable": True,
                         "source_identity": source_identity}
        backend_task = {"class": "native-sealed-fixture-be", "inputs": [0] * 47,
                        "estimate_bytes": 0, "calibrate_before_peers": True, "report_path": stem + ".be.rss",
                        "handoff_slot": 2 * index, "depends_on": 2 * index,
                        "handoff_request": request_path, "handoff_source_identity": source_identity,
                        "input_ready": False, "restartable": True}
        tasks.append(frontend_task)
        tasks.append(backend_task)
        commands.append(ENV_REQUEST + "=" + shlex.quote(request_path) + " "
                        + command(["fe", request_path, manifest_path, str(index), module_name, result, stem, input_path]))
        commands.append(ENV_REQUEST + "=" + shlex.quote(request_path) + " "
                        + command(["be", request_path, stem, str(index)]))
    print("native pool start", flush=True)
    trace = os.path.join(root, "admission.tsv")
    run_resource_worker_processes(commands, tasks, 2, 1024 * MIB, trace_path=trace)
    with open(trace, "r", encoding="utf-8") as stream:
        rows = [line.split("\t") for line in stream.read().splitlines()]
    starts, retires, pids = {}, {}, set()
    for position, row in enumerate(rows):
        event, task, pid = row[0], int(row[1]), int(row[2])
        assert event not in ("failed", "cancel", "unverified-retire")
        if event in ("start", "calibrate"):
            assert task not in starts and pid > 0 and pid != os.getpid() and pid not in pids
            starts[task] = position
            pids.add(pid)
        elif event == "retire":
            assert task not in retires and task in starts
            retires[task] = position
    assert len(starts) == len(retires) == len(pids) == 6
    assert rows[starts[0]][0] == "calibrate" and rows[starts[1]][0] == "calibrate"
    for index in range(3):
        assert starts[2 * index] < retires[2 * index] < starts[2 * index + 1] < retires[2 * index + 1]
    assert retires[0] < starts[2] and retires[1] < starts[2]
    assert starts[2] < retires[4] and starts[4] < retires[2]
    for index in range(3):
        stem = os.path.join(root, "module_" + str(index) + ".direct")
        assert not os.path.exists(stem + ".pidx") and not os.path.exists(stem + ".pidx.seal.json")
        receipt = read_json(stem + ".pco.receipt.json")
        assert receipt["output_size"] > 0
        assert len(receipt["backend_token"]) == 64
        with open(stem + ".pco", "rb") as stream:
            raw = stream.read()
        assert raw == ("synthetic PCO " + str(index)).encode("utf-8")
        assert receipt["output_sha256"] == hashlib.sha256(raw).hexdigest()
    print("NATIVE_SEALED_OBSERVED_POOL_OK")


assert sys.implementation.name == "pcc"
if sys.argv[1] == "fe":
    frontend(sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5], sys.argv[6], sys.argv[7], sys.argv[8])
elif sys.argv[1] == "be":
    backend(sys.argv[2], sys.argv[3], int(sys.argv[4]))
else:
    main(sys.argv[1], sys.argv[2])
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64",))
def test_native_sealed_pool_observed_admission(tmp_path, monkeypatch, explicit_owned_runtime):
    from pcc.backend.self_backend_indexed_codec import encode_indexed_module_file
    from pcc.backend.self_backend_parse import parse_self_backend_module
    from pcc.frontends.python.pipeline import compile_python_multi
    from scripts.owned_image_linkage import inspect_owned_image

    assert sys.implementation.name == "cpython"
    root = Path(__file__).resolve().parents[2]
    probe = tmp_path / "pool_probe.py"
    probe.write_text(PROBE.lstrip(), encoding="utf-8")
    binary = tmp_path / "pool_probe"
    names = ["probe", "pcc.frontends.python.pipeline_indexed_handoff",
             "pcc.frontends.python.worker_resource_plan",
             "pcc.frontends.python.worker_process_pool",
             "pcc.frontends.python.pipeline_frontend_workers",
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
    module = parse_self_backend_module(
        'target triple = "x86_64-unknown-linux-gnu"\n'
        "define i64 @probe(i64 %x) {\nentry:\n"
        "  %r = add i64 %x, 1\n  ret i64 %r\n}\n"
    )
    assert len(module.functions) == 1 and module.functions[0].indexed_kernel is not None
    pidx = tmp_path / "function.pidx"
    encode_indexed_module_file(str(pidx), module)
    expected_pidx = hashlib.sha256(pidx.read_bytes()).hexdigest()
    output_root = tmp_path / "output"
    output_root.mkdir()
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/nonexistent/host-python",
                       PCC_HOST_PCC="/nonexistent/host-pcc")
    # The probe schedules under its own 1 GiB budget. The state file of a
    # guard around this test records another budget and does not describe it.
    for name in tuple(environment):
        if name.startswith("PCC_WORKER_TREE_"):
            del environment[name]
    result = run_process_group_timeout([str(binary), str(output_root), str(pidx)],
                                       env=environment, timeout=45)
    assert (result.returncode, result.stdout.splitlines(), result.stderr) == (
        0, ["native pool start", "NATIVE_SEALED_OBSERVED_POOL_OK"], "",
    )
    for index in range(3):
        stem = output_root / ("module_" + str(index) + ".direct")
        receipt = json.loads(Path(str(stem) + ".pco.receipt.json").read_text())
        assert receipt["pidx_sha256"] == expected_pidx
        assert receipt["pidx_size"] == pidx.stat().st_size
        assert not Path(str(stem) + ".pidx").exists()
        assert not Path(str(stem) + ".pidx.seal.json").exists()
