"""PCC self-build inputs and the actual Darwin arm64 indexed emission route."""

from __future__ import annotations

import hashlib
import json
import sys
import time

from pcc.backend.native_object import encode_native_object_from_sections
from pcc.backend.self_backend_aarch64_darwin import emit_aarch64_darwin_indexed_transport
from pcc.backend.self_backend_indexed_codec import decode_indexed_module_file
from pcc.driver.bootstrap_cache_identity import bootstrap_source_sha256
from scripts import pcc_optimization_trials as trials
from scripts.pcc_optimization_opportunities import require

from .algorithms import ORIGINAL, owner
from .check import Job


def inputs(context):
    data = json.loads((context / "capture.json").read_bytes())
    require(data["schema"] == "pcc.codegen-worker-context.v1"
            and data["environment"]["PCC_PYTHON_IR_PASSES"] == "off"
            and data["environment"]["PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK"] == "1"
            and data["source_sha256"] == bootstrap_source_sha256(trials.ROOT)
            and data["entry_sha256"] == trials.sha(trials.ROOT / "pcc/__main__.py")
            and data["exports_sha256"] == trials.sha(context / "native_exports.json"),
            "wrong self-compilation source, settings or exports")
    rows = []
    for m in data["manifests"]:
        name = m["module"]
        stem = f"module_{m['index']}"
        path = context / "artifacts" / (stem + ".direct.pidx")
        require(name.startswith("pcc.") and all(part.isidentifier() for part in name.split(".")),
                "invalid module")
        src = trials.ROOT.joinpath(*name.split(".")).with_suffix(".py")
        require(m["source_sha256"] == trials.sha(src)
                and m["ast_sha256"] == trials.sha(context / "ast" / (stem + ".json"))
                and m["sha256"] == trials.sha(context / (stem + ".manifest")),
                "compiler input differs for " + name)
        log = (context / (stem + ".tsv")).read_text().splitlines()
        require(any(line.startswith(f"OK\t{m['index']}\t{name}\t0\t") and "PIDX" in line
                    for line in log) and path.stat().st_size > 0, "missing PIDX for " + name)
        rows.append((name, path, trials.sha(path)))
    require(len({r[0] for r in rows}) == len({r[2] for r in rows}) == len(rows) == 36,
            "need 36 distinct compiler modules")
    return rows, dict(source=data["source_sha256"], exports=data["exports_sha256"],
                      modules=[(name, identity) for name, _, identity in rows],
                      python=list(sys.version_info[:3]))


def emit(entry, fn, *, capture=False):
    """Measure PIDX decode through final PCO. Replace only the allocator in memory."""
    name, path, identity = entry
    require(trials.sha(path) == identity, "input changed before emission")
    require(owner._linear_scan_assign_pools is ORIGINAL and owner.callee_saved_registers_enabled(),
            "wrong register allocator")
    jobs = []

    def observe(kernel, intervals, hints, pool):
        case = Job(intervals.copy(), hints.copy(), tuple(pool))
        used = fn(kernel, intervals, hints, pool)
        assigned = [kernel.value_register(i[2]) for i in case.intervals]
        jobs.append((case, (intervals.copy(), assigned, used)))
        return used

    owner._linear_scan_assign_pools = observe if capture else fn
    try:
        wall, cpu = time.monotonic_ns(), time.process_time_ns()
        module = decode_indexed_module_file(str(path))
        transport = emit_aarch64_darwin_indexed_transport(module, optimize=True,
                                                         structured_instructions=True)
        sections, undefined = transport.assemble_sections()
        obj = encode_native_object_from_sections(sections, undefined=undefined)
        metrics = dict(cpu_ns=time.process_time_ns() - cpu, wall_ns=time.monotonic_ns() - wall)
    finally:
        owner._linear_scan_assign_pools = ORIGINAL
    require(transport.fallback_instruction_count == 0, "unexpected assembler fallback in " + name)
    require(not capture or any(case.intervals for case, _ in jobs), "allocator not reached in " + name)
    proof = dict(module=name, input_sha256=identity, output_sha256=hashlib.sha256(obj).hexdigest(),
                 bytes=len(obj), fallback=transport.fallback_instruction_count)
    return proof, metrics, jobs


def behavior(jobs):
    """Collect decision pressure from the reference before generating any edits."""
    total = x0 = calls = size = overlap = 0
    for job, (intervals, _, _) in jobs:
        total += len(intervals)
        x0 += sum(register == 0 for register in job.fixed.values())
        calls += sum(saved for _, _, _, saved in intervals)
        size = max(size, len(intervals))
        active = []
        for start, end, _, _ in intervals:
            overlap += len(active)
            active = [e for e in active if e > start]
            active.append(end)
    return dict(functions=len(jobs), intervals=total, largest=size, cross_call_or_saved=calls,
                x0_hints=x0, potential_overlap=overlap)


def replay_batch(candidate, jobs):
    """Time the real scan with fresh interval lists and production value arenas."""
    prepared = [(case, case.kernel(), list(case.intervals)) for case, _ in jobs]
    try:
        start = time.process_time_ns()
        for case, kernel, intervals in prepared:
            candidate(kernel, intervals, case.fixed, case.pool)
        return time.process_time_ns() - start
    finally:
        for _, kernel, _ in prepared:
            kernel.value_scalars.close()
