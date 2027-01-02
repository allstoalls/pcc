"""Resume frozen frontend/link plans inside a native compiler process.

The frontend coordinator has exited before this entry starts. Frontend and
indexed emission workers also exit between phases; only packed objects reach
the owned linker. No host interpreter implements any of these phases.
"""

import os
import sys

from pcc.frontends.python.pipeline_frontend_workers import shell_quote_arg
from pcc.frontends.python.deferred_frontend_schedule import run_frontend_pco_commands
from pcc.backend.owned_link_driver import main as link_main, _manifest_timing


def _lines(path):
    with open(path, "r", encoding="utf-8") as stream:
        return stream.read().splitlines()


def _absolute(path, label):
    if not path or not os.path.isabs(path):
        raise ValueError(label + " must be an absolute path")
    return path


def _file(path, label):
    _absolute(path, label)
    if not os.path.isfile(path):
        raise ValueError(label + " is missing: " + path)
    return path


def _native_worker(path):
    _file(path, "native worker")
    with open(path, "rb") as stream:
        magic = stream.read(4)
    if magic not in (b"\xcf\xfa\xed\xfe", b"\x7fELF", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf") or not os.access(path, os.X_OK):
        raise ValueError("deferred worker must be a native executable")


def _command(worker, arguments):
    # Explicit empty values override inherited plans in each worker. The
    # shared process pool executes argv/env through the platform ABI.
    parts = [
        "PCC_DEFER_FRONTEND_CODEGEN_PLAN=",
        "PCC_DEFER_FRONTEND_OUTPUT=",
        "PCC_DEFER_SELF_LINK_PLAN=",
        "PCC_PY_FRONTEND_IN_PROCESS_CODEGEN=0",
        "PCC_PY_FRONTEND_JOBS=1",
        "PCC_DIRECT_INDEXED_KERNEL_CAPTURE=1",
        "PCC_DIRECT_INDEXED_KERNEL_EMIT=1",
        "PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND=1",
        "PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK=1",
        "PCC_DIRECT_INDEXED_NATIVE_OBJECT=1",
        "PCC_DIRECT_INDEXED_SIDECAR=1",
        shell_quote_arg(worker),
    ]
    for argument in arguments:
        parts.append(shell_quote_arg(argument))
    return " ".join(parts)


def _link(output, manifest, runtime, extras):
    arguments = ["pcc-owned-link", "--out", output,
                 "--internal-input-manifest", manifest]
    if runtime:
        arguments.extend(["--archive", runtime])
    for extra in extras:
        arguments.extend(["--object", extra])
    link_main(arguments)
    if not os.path.isfile(output) or not os.access(output, os.X_OK):
        raise ValueError("native deferred link produced no executable")


def _link_codegen(output, manifest, runtime, worker_manifest):
    """Recover the program's loader requirement from the frozen v4 closure."""
    from pcc.frontends.python.pipeline import (
        _links_dynamic_extension_loader,
        _run_self_link_command,
    )
    from pcc.frontends.python.pipeline_frontend_workers import read_worker_manifest

    # Every singleton manifest carries the whole module table. The worker
    # result only describes explicit imports, not later imports through _imp.
    program = read_worker_manifest(worker_manifest)
    if not _links_dynamic_extension_loader(program["src_paths"], program["module_names"], None):
        _link(output, manifest, runtime, [])
        return
    # Use the ordinary verified archive inventory and owned link admission.
    # A missing or invalid inventory must fail before publishing an image.
    _run_self_link_command(
        [], None, output, runtime, (), False,
        needs_native_extension_exports=True,
        pcc_internal_input_manifest=manifest,
        coordinator_timing=_manifest_timing(manifest),
    )
    if not os.path.isfile(output) or not os.access(output, os.X_OK):
        raise ValueError("native deferred link produced no executable")


def _validated_worker_sidecar(result, index, expected, artifacts):
    rows = _lines(_file(result, "worker result"))
    if len(rows) != 1:
        raise ValueError("native deferred worker must return one module")
    parts = rows[0].split("\t")
    if len(parts) < 9 or parts[0] != "OK" or parts[3] != "0" or parts[4] != "0":
        raise ValueError("native deferred worker failed: " + rows[0])
    if int(parts[1]) != index:
        raise ValueError("native deferred result ownership mismatch")
    sidecars = []
    marker = 7
    while marker + 1 < len(parts):
        if parts[marker] == "PIDX":
            sidecars.append(parts[marker + 1])
        marker += 1
    if len(sidecars) != 1:
        raise ValueError("native deferred result requires one indexed sidecar")
    sidecar = _file(sidecars[0], "indexed sidecar")
    if not sidecar.endswith(".pidx") or not os.path.realpath(sidecar).startswith(artifacts + os.sep):
        raise ValueError("indexed sidecar is outside the artifact root")
    if os.path.realpath(sidecar) != os.path.realpath(expected):
        raise ValueError("native deferred sidecar is not the scheduled PCO input")
    return sidecar


def _reclaim_completed_sidecar(sidecar, packed):
    # The successful worker already atomically published the object. Keep a
    # durable identity receipt before unlinking the now-unused reproducible
    # input, and let the normal owned linker perform all existing validation.
    from pcc.frontends.python.pipeline_stage1_checkpoint import file_sha256
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from pcc.backend.self_backend_target_match import (
        is_x86_64_linux_triple, is_x86_64_windows_triple,
        is_aarch64_linux_triple, is_aarch64_darwin_triple,
    )
    target = host_target_triple()
    if os.path.islink(sidecar) or os.path.islink(packed):
        raise ValueError("deferred PIDX reclamation requires owned ordinary files")
    with open(packed, "rb") as stream:
        raw = stream.read()
    if is_x86_64_linux_triple(target) or is_aarch64_linux_triple(target):
        from pcc.backend.elf_x86_64 import parse_relocatable
        obj = parse_relocatable(raw, compact_relocations=True)
        if obj.machine != (62 if is_x86_64_linux_triple(target) else 183):
            raise ValueError("deferred packed object target mismatch")
    elif is_x86_64_windows_triple(target):
        from pcc.backend.coff_x86_64 import parse_object
        parse_object(raw)
    elif is_aarch64_darwin_triple(target):
        from pcc.backend.native_object import decode_packed_native_object
        decode_packed_native_object(raw)
    else:
        raise ValueError("unsupported deferred PIDX target")
    input_hash = file_sha256(sidecar)
    import hashlib
    output_hash = hashlib.sha256(raw).hexdigest()
    receipt = sidecar + ".consumed"
    temporary = receipt + ".tmp"
    try:
        with open(temporary, "w", encoding="utf-8") as stream:
            stream.write("pcc.deferred-pidx-consumed.v1\n" + input_hash + "\n" + output_hash + "\n")
        os.replace(temporary, receipt)
        os.unlink(sidecar)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _codegen(lines):
    if len(lines) < 12 or lines[11] != "pidx-pco-v1":
        raise ValueError("native deferred codegen requires a v2 indexed plan")
    worker = lines[1]
    _native_worker(worker)
    output = _absolute(lines[2], "output")
    runtime = _file(lines[3], "runtime archive")
    manifest = _absolute(lines[5], "internal input manifest")
    artifacts = os.path.realpath(_absolute(lines[6], "artifact root"))
    count, oversized, jobs, manifests_count = int(lines[7]), int(lines[8]), int(lines[9]), int(lines[10])
    if count < 1 or manifests_count != count or len(lines) != 12 + count or oversized < 0 or oversized > count or jobs < 1 or jobs > 2:
        raise ValueError("native deferred codegen plan count mismatch")
    if not os.path.isdir(artifacts):
        raise ValueError("native deferred artifact root is missing")
    # Optional bounded disk lifecycle for constrained native bootstrap hosts.
    # Retain the legacy one-pool route unless explicitly requested. Each batch
    # finishes all workers and validates its complete result inventory before
    # reclaiming any PIDX; the next batch never races a live reader.
    batch_raw = str(os.environ.get("PCC_DEFERRED_PIDX_BATCH", "") or "").strip()
    batch = count
    reclaim = bool(batch_raw)
    if reclaim:
        if not batch_raw.isdigit() or not 1 <= int(batch_raw) <= 32:
            raise ValueError("invalid native deferred PIDX batch size")
        batch = int(batch_raw)
        if str(os.environ.get("PCC_DEBUG_SELF_IR_DUMP_DIR", "") or "").strip():
            raise ValueError("bounded PIDX lifecycle conflicts with input capture")
    manifests = lines[12:]
    results = []
    indices = []
    commands = []
    expected_sidecars = []
    pco_commands = []
    seen = set()
    for path in manifests:
        row = _lines(_file(path, "worker manifest"))
        if len(row) < 12 or row[0] != "pcc.frontends.python.codegen_worker.v4" or row[-2] != "1":
            raise ValueError("native deferred codegen requires singleton v4 manifests")
        index = int(row[-1])
        if index < 0 or index >= count or index in seen:
            raise ValueError("native deferred manifest ownership mismatch")
        seen.add(index)
        indices.append(index)
        result = _absolute(row[1], "worker result")
        # Never accept a stale result after a worker incorrectly returns zero.
        if os.path.isfile(result):
            os.unlink(result)
        results.append(result)
        commands.append(_command(worker, ["--pcc-python-multi-codegen-worker", path]))
        # The worker writes its sidecar at this fixed name, so the module's PCO
        # job is known now and can follow its frontend job in the same pool.
        sidecar = os.path.join(
            _absolute(row[2], "worker IR directory"),
            "module_" + str(index) + ".direct.pidx",
        )
        if not os.path.realpath(sidecar).startswith(artifacts + os.sep):
            raise ValueError("indexed sidecar is outside the artifact root")
        packed = sidecar[:-5] + ".pco"
        for stale in (sidecar, packed, sidecar + ".consumed"):
            if os.path.isfile(stale):
                os.unlink(stale)
        expected_sidecars.append(sidecar)
        pco_commands.append(_command(worker, ["--pcc-self-backend-indexed-emit-worker", sidecar, packed, "PCO"]))
    # Same opt-in as the owned linker. Bounded begin/complete records survive
    # a watchdog stop without publishing a fictitious completed duration.
    timing = _manifest_timing(manifest)
    ordered = [""] * count
    for begin in range(0, count, batch):
        end = min(count, begin + batch)
        if timing is not None:
            workers_started = timing.begin("deferred_workers")
        run_frontend_pco_commands(
            commands[begin:end], manifests[begin:end], pco_commands[begin:end],
            expected_sidecars[begin:end], max(0, min(end, oversized) - begin), jobs,
        )
        if timing is not None:
            timing.complete("deferred_workers", workers_started)
            validation_started = timing.begin("deferred_result_validate")
        completed_sidecars = []
        for position in range(begin, end):
            sidecar = _validated_worker_sidecar(
                results[position], indices[position], expected_sidecars[position], artifacts,
            )
            packed = sidecar[:-5] + ".pco"
            ordered[indices[position]] = _file(packed, "packed native object")
            completed_sidecars.append(sidecar)
        if reclaim:
            for sidecar in completed_sidecars:
                _reclaim_completed_sidecar(sidecar, sidecar[:-5] + ".pco")
        if timing is not None:
            timing.complete("deferred_result_validate", validation_started)
    if timing is not None:
        manifest_started = timing.begin("deferred_manifest_write")
    with open(manifest, "w", encoding="utf-8") as stream:
        stream.write("pcc.macho-internal-inputs.v1\n" + str(count) + "\n")
        for packed in ordered:
            _file(packed, "packed native object")
            stream.write("PCO\t" + packed + "\n")
    if timing is not None:
        timing.complete("deferred_manifest_write", manifest_started)
        link_started = timing.begin("deferred_link_call")
    _link_codegen(output, manifest, runtime, manifests[0])
    if timing is not None:
        timing.complete("deferred_link_call", link_started)


def run(plan_path):
    lines = _lines(plan_path)
    if not lines:
        raise ValueError("empty native deferred plan")
    if lines[0] == "pcc.frontend-codegen-plan.v2":
        _codegen(lines)
    elif lines[0] == "pcc.deferred-self-link.v1":
        if len(lines) < 7 or int(lines[6]) < 0 or len(lines) != 7 + int(lines[6]):
            raise ValueError("invalid native deferred link plan")
        output = _absolute(lines[1], "output")
        runtime = _file(lines[2], "runtime archive") if lines[2] else ""
        manifest = _file(lines[3], "internal input manifest")
        extras = [_file(path, "extra input") for path in lines[7:]]
        _link(output, manifest, runtime, extras)
    else:
        raise ValueError("unsupported native deferred plan schema: " + lines[0])


def main():
    if sys.implementation.name != "pcc":
        raise RuntimeError("native deferred execution requires pcc1; host Python is not supported")
    if len(sys.argv) != 2:
        raise ValueError("native deferred execution requires one plan path")
    if sys.argv[1] != "--check":
        run(sys.argv[1])


if __name__ == "__main__":
    main()
