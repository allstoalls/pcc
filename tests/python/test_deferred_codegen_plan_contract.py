"""Producer/consumer contract for the v2 deferred plan's fallback width.

The process scheduler owns budgeted admission; the wire field must also be safe
if the plan is resumed without that budget. These host checks stop before any
worker or linker executes. The native integration below exercises publication.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture
def deferred_plan(tmp_path, monkeypatch):
    from pcc.frontends.python import native_deferred
    from pcc.frontends.python.pipeline_frontend_workers import write_worker_manifest

    # Native executable admission is orthogonal to these host wire checks.
    monkeypatch.setattr(native_deferred, "_native_worker", lambda _path: None)
    runtime = tmp_path / "runtime.a"
    runtime.write_bytes(b"unit-test archive; never linked")
    sources = [str(tmp_path / ("source" + str(index) + ".py")) for index in range(3)]
    names = ["source" + str(index) for index in range(3)]
    manifests = []
    for index in (2, 0, 1):
        manifest = tmp_path / ("worker" + str(index))
        write_worker_manifest(
            str(manifest), str(tmp_path / ("result" + str(index))),
            str(tmp_path), "", str(tmp_path), sources, names, [index],
            entry_module="source0", sibling_inits=[], ir_scaffold_mode="on",
            verbose=False,
        )
        manifests.append(str(manifest))
    return str(tmp_path / "plan"), {
        "worker_executable": str(tmp_path / "native-worker"),
        "output_path": str(tmp_path / "output"),
        "runtime_archive": str(runtime),
        "artifact_root": str(tmp_path),
        "module_count": 3,
        "oversized_count": 1,
        "manifests": manifests,
    }


@pytest.mark.parametrize("requested_jobs", [1, 2, 3, 10])
@pytest.mark.parametrize("resume_with_budget", [False, True])
def test_budgeted_plan_preserves_safe_fallback_and_scheduler_width(
    deferred_plan, monkeypatch, requested_jobs, resume_with_budget,
):
    from pcc.frontends.python import (
        deferred_frontend_schedule as scheduler,
        native_deferred,
        pipeline_frontend_parallel as parallel,
    )

    plan_path, fields = deferred_plan
    budget = 16 * 1024**3
    # These are inputs to a scheduling model; no child processes are launched.
    monkeypatch.setenv("PCC_WORKER_TREE_BUDGET_BYTES", str(budget))
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "auto")
    monkeypatch.setattr(scheduler, "parallel_cpu_budget", lambda: 10)
    jobs = parallel._codegen_safe_worker_jobs(requested_jobs, True, 2, plan_path)
    assert jobs == requested_jobs
    parallel._write_deferred_codegen_plan(plan_path, safe_jobs=jobs, **fields)
    if not resume_with_budget:
        monkeypatch.delenv("PCC_WORKER_TREE_BUDGET_BYTES")
    observed = []

    class SchedulingBoundaryReached(Exception):
        pass

    def observe_schedule(commands, manifests, pco_commands, sidecars, oversized, fallback):
        assert len(commands) == len(manifests) == len(pco_commands) == len(sidecars) == 3
        assert oversized == 1
        observed.append((fallback, scheduler._resource_width_and_budget(fallback)))
        raise SchedulingBoundaryReached

    monkeypatch.setattr(native_deferred, "run_frontend_pco_commands", observe_schedule)
    with pytest.raises(SchedulingBoundaryReached):
        native_deferred.run(plan_path)
    assert observed == [
        (min(requested_jobs, 2), (10, budget) if resume_with_budget else None),
    ]


@pytest.mark.parametrize("invalid_jobs", [-1, 0, 3, 10])
def test_reader_still_rejects_unsafe_fallback_before_scheduling(
    deferred_plan, monkeypatch, invalid_jobs,
):
    from pcc.frontends.python import native_deferred, pipeline_frontend_parallel

    plan_path, fields = deferred_plan
    pipeline_frontend_parallel._write_deferred_codegen_plan(plan_path, safe_jobs=2, **fields)
    lines = Path(plan_path).read_text().splitlines()
    lines[9] = str(invalid_jobs)
    Path(plan_path).write_text("\n".join(lines) + "\n")

    def forbidden(*args):
        pytest.fail("an invalid fallback width must not reach scheduling")

    monkeypatch.setattr(native_deferred, "run_frontend_pco_commands", forbidden)
    with pytest.raises(ValueError, match="native deferred codegen plan count mismatch"):
        native_deferred.run(plan_path)


@pytest.mark.integration
def test_native_budgeted_three_module_plan_compiles_and_executes(
    tmp_path, native_pcc1_compiler, pcc_runtime_archive,
):
    from scripts.verify_nolibpython import linked_libraries
    from tests.python.process_timeout import run_process_group_timeout

    (tmp_path / "left.py").write_text("def left() -> int:\n    return 20\n")
    (tmp_path / "right.py").write_text("def right() -> int:\n    return 22\n")
    source = tmp_path / "main.py"
    source.write_text(
        "from left import left\nfrom right import right\n"
        "def main() -> int:\n    return left() + right()\nprint(main())\n"
    )
    reference = subprocess.run(
        [sys.executable, str(source)], capture_output=True, text=True,
        check=True, timeout=10,
    )
    source.write_text(
        source.read_text()
        + 'from pcc.extern import c_int64, extern\n'
        + 'observed_gc = extern("pcc_gc_backend", (), c_int64)\n'
        + 'print("GC", observed_gc())\n'
    )
    output = tmp_path / "program"
    codegen = tmp_path / "codegen.plan"
    link = tmp_path / "link.plan"
    environment = dict(os.environ)
    # Keep the enclosing guard's tree budget, including its admission checks.
    assert int(environment.get("PCC_WORKER_TREE_BUDGET_BYTES", "0")) > 0
    environment.update(
        PYTHONPATH=str(tmp_path), PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive),
        PCC_HOST_PYTHON="/usr/bin/false", PCC_HOST_PCC="/usr/bin/false",
        PCC_RUNTIME_CC="/usr/bin/false", PCC_NO_AUTO_PCC1="1",
        # Request the failing width even on a two-core reference host. This
        # sets a CPU ceiling, not a bypass of the process/memory admission.
        PCC_PY_FRONTEND_JOBS="3", PCC_SELF_BACKEND_JOBS="2",
        PCC_PYTHON_IR_PASSES="off", PCC_GC_BACKEND="0",
        PCC_DIRECT_INDEXED_KERNEL_CAPTURE="1", PCC_DIRECT_INDEXED_KERNEL_EMIT="1",
        PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK="1",
        PCC_DIRECT_INDEXED_KERNEL_FUSE_USES="1",
        PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND="1",
        PCC_DIRECT_INDEXED_NATIVE_OBJECT="1",
        PCC_DEFER_FRONTEND_CODEGEN_PLAN=str(codegen),
        PCC_DEFER_FRONTEND_OUTPUT=str(output), PCC_DEFER_SELF_LINK_PLAN=str(link),
    )
    root = Path(__file__).resolve().parents[2]
    wrapper = root / "scripts" / "run_pcc_native_deferred.py"
    compiled = run_process_group_timeout(
        [sys.executable, str(wrapper), str(native_pcc1_compiler), str(codegen),
         str(link), "--", str(native_pcc1_compiler), "--backend", "self",
         str(source), "-o", str(output)],
        env=environment, timeout=120,
    )
    assert compiled.returncode == 0, compiled.stdout + compiled.stderr
    lines = codegen.read_text().splitlines()
    assert lines[0] == "pcc.frontend-codegen-plan.v2"
    # The GC observation imports pcc.extern, which now owns its real
    # transitive package/stdlib closure. Keep exact source and object coverage,
    # rather than treating the three user modules as the entire native plan.
    expected = (
        "main", "left", "right", "pcc", "pcc.extern", "pcc.diagnostics",
        "pcc.diagnostics.wiring", "pcc.diagnostics.compile_observability",
        "pcc.diagnostics.profile_events", "types", "typing", "json",
        "functools", "hashlib", "os", "time", "subprocess", "contextlib",
        "warnings", "pcc.stdlib._structseq", "pcc.virtual_thread", "pcc.unsafe",
        "pcc.stdlib",
    )
    count = len(expected)
    assert int(lines[7]) == int(lines[10]) == count
    assert len(lines[12:]) == count
    assert 1 <= int(lines[9]) <= 2
    assigned = []
    closure = None
    for path in lines[12:]:
        rows = Path(path).read_text().splitlines()
        assert rows[0] == "pcc.frontends.python.codegen_worker.v4"
        assert rows[-2] == "1"
        assigned.append(int(rows[-1]))
        current = [tuple(row.split("\t")) for row in rows
                   if len(row.split("\t")) == 3 and row.split("\t")[0].isdigit()]
        if closure is None:
            closure = current
        assert current == closure
    assert sorted(assigned) == list(range(count))
    assert [int(row[0]) for row in closure] == list(range(count))
    assert [row[1] for row in closure] == list(expected)
    assert [Path(row[2]).resolve() for row in closure[:3]] == [
        source.resolve(), (tmp_path / "left.py").resolve(),
        (tmp_path / "right.py").resolve(),
    ]
    inputs = Path(str(codegen) + ".internal-inputs").read_text().splitlines()
    assert inputs[:2] == ["pcc.macho-internal-inputs.v1", str(count)]
    assert inputs[2:] == [
        "PCO\t" + str(Path(lines[6]) / f"module_{index}.direct.pco")
        for index in range(count)
    ]
    image = output.read_bytes()
    libraries = linked_libraries(image)
    if image.startswith(b"\x7fELF"):
        # Owned static ELF deliberately has no section headers or DT_NEEDED.
        # Independently verify the executable program headers so an unreadable
        # dependency table cannot masquerade as a valid static executable.
        import struct
        assert image[4:6] == b"\x02\x01"  # ELF64, little endian
        assert struct.unpack_from("<H", image, 16)[0] == 2  # ET_EXEC
        phoff = struct.unpack_from("<Q", image, 32)[0]
        phentsize, phnum = struct.unpack_from("<HH", image, 54)
        assert phentsize >= 56 and phnum > 0 and phoff + phentsize * phnum <= len(image)
        kinds = [struct.unpack_from("<I", image, phoff + i * phentsize)[0] for i in range(phnum)]
        assert 1 in kinds and 2 not in kinds and 3 not in kinds  # LOAD, no DYNAMIC/INTERP
        assert libraries == []
    else:
        assert image.startswith((b"\xcf\xfa\xed\xfe", b"MZ"))
        assert libraries
    assert not any("libpython" in name.lower() or "llvm" in name.lower() for name in libraries)
    assert reference.stdout == "42\n"
    for collector in (0,):
        environment["PCC_GC_BACKEND"] = str(collector)
        executed = subprocess.run(
            [str(output)], env=environment, capture_output=True, text=True, timeout=10,
        )
        assert executed.returncode == 0, (collector, executed.stderr)
        assert executed.stdout == reference.stdout + f"GC {collector}\n", (collector, executed.stdout)
        assert executed.stderr == "", executed.stderr


def test_bounded_pidx_batches_keep_exact_order_and_receipts(deferred_plan, monkeypatch):
    import hashlib
    from pcc.frontends.python import native_deferred, pipeline_frontend_parallel as parallel
    from pcc.backend.x86_64_asm_driver import assemble_file
    from pcc.backend.elf_x86_64 import emit_relocatable
    from pcc.frontends.python import pipeline_targets

    monkeypatch.setattr(pipeline_targets, "host_target_triple", lambda: "x86_64-unknown-linux-gnu")
    monkeypatch.setenv("PCC_DEFERRED_PIDX_BATCH", "2")
    plan, fields = deferred_plan
    parallel._write_deferred_codegen_plan(plan, safe_jobs=2, **fields)
    root = Path(fields["artifact_root"])
    payload = emit_relocatable(assemble_file(".intel_syntax noprefix\n.text\nret\n"))
    batches = []

    def schedule(commands, manifests, pco_commands, sidecars, oversized, jobs):
        assert not list(root.glob("*.direct.pidx"))
        batches.append((len(sidecars), oversized, jobs))
        for manifest, side in zip(manifests, sidecars):
            lines = Path(manifest).read_text().splitlines()
            index = int(lines[-1])
            Path(side).write_bytes(("frozen" + str(index)).encode())
            Path(side[:-5] + ".pco").write_bytes(payload)
            Path(lines[1]).write_text("OK\t" + str(index) + "\t0\t0\t0\t0\t0\tPIDX\t" + side + "\n")

    def link(output, manifest, runtime, extras):
        assert Path(manifest).read_text().splitlines()[2:] == [
            "PCO\t" + str(root / f"module_{i}.direct.pco") for i in range(3)]
        assert not list(root.glob("*.direct.pidx"))
        for i in range(3):
            proof = (root / f"module_{i}.direct.pidx.consumed").read_text().splitlines()
            assert proof == ["pcc.deferred-pidx-consumed.v1",
                             hashlib.sha256(("frozen" + str(i)).encode()).hexdigest(),
                             hashlib.sha256(payload).hexdigest()]

    monkeypatch.setattr(native_deferred, "run_frontend_pco_commands", schedule)
    monkeypatch.setattr(native_deferred, "_link", link)
    native_deferred.run(plan)
    assert batches == [(2, 1, 2), (1, 0, 2)]


def test_reclaim_rejects_malformed_object_without_deleting_input(tmp_path, monkeypatch):
    from pcc.frontends.python import native_deferred, pipeline_targets
    from pcc.backend.elf_x86_64 import ElfError

    monkeypatch.setattr(pipeline_targets, "host_target_triple", lambda: "x86_64-unknown-linux-gnu")
    sidecar = tmp_path / "module.direct.pidx"
    packed = tmp_path / "module.direct.pco"
    sidecar.write_bytes(b"retain")
    packed.write_bytes(b"not an object")
    with pytest.raises(ElfError):
        native_deferred._reclaim_completed_sidecar(str(sidecar), str(packed))
    assert sidecar.read_bytes() == b"retain"
    assert not (tmp_path / "module.direct.pidx.consumed").exists()


@pytest.mark.parametrize("setting", ["0", "33", "-1", "not-a-number"])
def test_bounded_pidx_rejects_invalid_setting_before_cleanup(deferred_plan, monkeypatch, setting):
    from pcc.frontends.python import native_deferred, pipeline_frontend_parallel as parallel

    plan, fields = deferred_plan
    parallel._write_deferred_codegen_plan(plan, safe_jobs=2, **fields)
    root = Path(fields["artifact_root"])
    stale = root / "module_2.direct.pidx"
    stale.write_bytes(b"still owned")
    monkeypatch.setenv("PCC_DEFERRED_PIDX_BATCH", setting)
    with pytest.raises(ValueError, match="invalid native deferred PIDX batch size"):
        native_deferred.run(plan)
    assert stale.read_bytes() == b"still owned"


def test_bounded_pidx_invalid_inventory_keeps_batch(deferred_plan, monkeypatch):
    from pcc.frontends.python import native_deferred, pipeline_frontend_parallel as parallel

    plan, fields = deferred_plan
    parallel._write_deferred_codegen_plan(plan, safe_jobs=2, **fields)
    monkeypatch.setenv("PCC_DEFERRED_PIDX_BATCH", "2")
    root = Path(fields["artifact_root"])

    def schedule(commands, manifests, pco_commands, sidecars, oversized, jobs):
        for manifest, side in zip(manifests, sidecars):
            lines = Path(manifest).read_text().splitlines()
            index = int(lines[-1])
            Path(side).write_bytes(b"still needed")
            Path(side[:-5] + ".pco").write_bytes(b"not validated")
            Path(lines[1]).write_text("OK\t" + str(index if index == 2 else 1) + "\t0\t0\t0\t0\t0\tPIDX\t" + side + "\n")

    monkeypatch.setattr(native_deferred, "run_frontend_pco_commands", schedule)
    with pytest.raises(ValueError, match="ownership mismatch"):
        native_deferred.run(plan)
    assert len(list(root.glob("*.direct.pidx"))) == 2
    assert not list(root.glob("*.consumed"))
