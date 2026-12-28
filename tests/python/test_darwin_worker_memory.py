"""Ordinary macOS builds use memory observations without weakening guarded pools.

The Mach ABI is defined by mach/host_info.h and mach/vm_statistics.h.
https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/mach/vm_statistics.h
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from pcc.frontends.python import pipeline_frontend_workers as workers
from pcc.runtime.py import freestanding_darwin_posix as darwin


@pytest.mark.parametrize("symbol", (
    "sysctlbyname", "mach_host_self", "host_statistics64", "mach_port_deallocate",
))
def test_memory_observation_requires_the_declared_platform_abi(symbol):
    from pcc.frontends.python.pipeline_freestanding import freestanding_allowed_external_symbols

    declarations = [line for line in Path(darwin.__file__).read_text().splitlines()
                    if f'extern("{symbol}",' in line]
    binding, = declarations
    assert freestanding_allowed_external_symbols(binding) == {symbol}
    wrong = binding.rsplit(", ", 1)[0] + ", c_ptr)"
    assert symbol not in freestanding_allowed_external_symbols(wrong)


@pytest.mark.parametrize("fault", [
    "", "pressure", "pressure-call", "pressure-size", "page-size", "port",
    "statistics", "short", "release", "bad-free", "bad-external", "less-inactive",
])
def test_page_counter_abi_and_port_ownership(monkeypatch, fault):
    released = []
    task_addr = {0: 79}

    def pressure(name, value, length, buf, size):
        assert name == "kern.memorystatus_vm_pressure_level"
        assert (length[0], buf, size) == (4, 0, 0)
        length[0] = 2 if fault == "pressure-size" else 4
        value[0] = 2 if fault == "pressure" else 1
        return int(fault == "pressure-call")

    def statistics(host, flavor, info, count):
        assert (host, flavor, count[0]) == (72, 4, 38)
        count[0] = 24 if fault == "short" else 38
        if fault not in ("short", "statistics"):
            info[0] = 1 if fault == "bad-free" else 10
            info[8] = 4 if fault == "less-inactive" else 20
            info[92] = 3
            info[136] = 2 if fault == "bad-external" else 18
        return int(fault == "statistics")

    def deallocate(task, host):
        released.append((task, host))
        return int(fault == "release")

    for name, impl in {
        "stack_alloc": lambda size: {},
        "global_addr": {"mach_task_self_": task_addr}.__getitem__,
        "store_i32": dict.__setitem__, "store_i64": dict.__setitem__,
        "load_i32": dict.__getitem__, "load_i64": dict.__getitem__,
        "int_to_ptr": int, "cstr": str,
        "sysctlbyname_c": pressure,
        "sysconf_c": lambda index: -1 if fault == "page-size" else {29: 16384}[index],
        "mach_host_self_c": lambda: 0 if fault == "port" else 72,
        "host_statistics64_c": statistics, "mach_port_deallocate_c": deallocate,
    }.items():
        monkeypatch.setattr(darwin, name, impl)
    assert darwin.pcc_posix_call(1080, 0, 0, 0, 0, 0, 0) == {
        "": 25 * 16384, "less-inactive": 14 * 16384,
    }.get(fault, 0)
    before_host = ("pressure", "pressure-call", "pressure-size", "page-size", "port")
    assert released == ([] if fault in before_host else [(79, 72)])


def test_exact_memory_thresholds_and_explicit_budget_priority(monkeypatch, tmp_path):
    gib = 1024**3
    monkeypatch.setattr(workers, "sys", SimpleNamespace(
        platform="darwin", implementation=SimpleNamespace(name="pcc")))
    monkeypatch.delenv(workers.WORKER_TREE_BUDGET_ENV, raising=False)
    for observed, width, light in (
        (-78, 2, 2), (0, 2, 2),
        (10 * gib - 1, 2, 10), (10 * gib, 3, 10),
        (13 * gib - 1, 3, 10), (13 * gib, 4, 10),
        (25 * gib - 1, 4, 10), (25 * gib, 4, 10), (80 * gib, 4, 10),
    ):
        def observe(*args):
            assert args == (1080, 0, 0, 0, 0, 0, 0)
            return observed
        monkeypatch.setattr(workers, "_native_posix_call", observe)
        assert workers.compiled_native_auto_jobs(10) == width
        assert workers.compiled_native_export_jobs(10) == light
        assert workers.compiled_native_summary_jobs(10) == light
        assert workers.compiled_native_auto_jobs(3) == min(3, width)
        assert not workers.unguarded_codegen_overlaps(width)
        assert not workers.unguarded_codegen_overlaps(2)
        assert workers.compiled_native_auto_jobs(1) == 1

    def forbidden(*args):
        raise AssertionError("an explicit budget must not query the machine")

    monkeypatch.setattr(workers, "_native_posix_call", forbidden)
    monkeypatch.setattr(workers, "_coordinator_rss_bytes", lambda: gib // 2)
    monkeypatch.setenv(workers.WORKER_TREE_BUDGET_ENV, str(4 * gib))
    assert workers.compiled_native_auto_jobs(10) == 1
    assert workers.compiled_native_export_jobs(10) == 2
    assert workers.free_memory_bytes(str(tmp_path / "absent")) == 0


def test_ordinary_darwin_codegen_bounds_only_regular_workers(monkeypatch):
    from pcc.frontends.python import pipeline_frontend_parallel as parallel

    monkeypatch.setattr(workers, "sys", SimpleNamespace(
        platform="darwin", implementation=SimpleNamespace(name="pcc")))
    monkeypatch.setattr(workers, "_native_posix_call", lambda *args: 80 * 1024**3)
    monkeypatch.delenv(workers.WORKER_TREE_BUDGET_ENV, raising=False)
    width = parallel._codegen_safe_worker_jobs(10, True, 8, "")
    assert width == 4
    assert parallel._serial_codegen_prefix_count(2, True, width) == 2
    assert parallel._codegen_safe_worker_jobs(10, False, 8, "") == 10
    monkeypatch.setenv(workers.WORKER_TREE_BUDGET_ENV, str(16 * 1024**3))
    monkeypatch.setenv("PCC_WORKER_TREE_STATE_PATH", "/guard")
    assert parallel._codegen_safe_worker_jobs(10, True, 8, "") == 10
    assert parallel._serial_codegen_prefix_count(2, True, 10) == 0


def test_ordinary_darwin_can_keep_packed_output_for_serial_jobs(monkeypatch):
    from pcc.frontends.python import pipeline_frontend_parallel as parallel

    darwin_pcc = SimpleNamespace(platform="darwin", implementation=SimpleNamespace(name="pcc"))
    monkeypatch.setattr(workers, "sys", darwin_pcc)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    for name in (workers.WORKER_TREE_BUDGET_ENV, "PCC_WORKER_TREE_STATE_PATH",
                 "PCC_DIRECT_INDEXED_NATIVE_OBJECT", "PCC_DEFER_FRONTEND_CODEGEN_PLAN"):
        monkeypatch.delenv(name, raising=False)
    required = 7 * 1024**3
    calls = []

    def observe(*args):
        calls.append(args)
        return headroom

    monkeypatch.setattr(workers, "_native_posix_call", observe)
    for headroom in (required, required - 1, 0, 40 * 1024**3):
        for count in (1, 4, 16):
            calls.clear()
            assert parallel._serial_codegen_prefix_count(count, True, 4) == count
            assert parallel._oversized_assembly_handoff_required(True, count) == (headroom < required)
            assert calls == [(1080, 0, 0, 0, 0, 0, 0)]

    calls.clear()
    for name, value in (
        ("PCC_WORKER_TREE_STATE_PATH", "/guard"),
        (workers.WORKER_TREE_BUDGET_ENV, "invalid"),
        (workers.WORKER_TREE_BUDGET_ENV, str(8 * 1024**3)),
        ("PCC_DEFER_FRONTEND_CODEGEN_PLAN", "/plan"),
    ):
        monkeypatch.setenv(name, value)
        assert parallel._oversized_assembly_handoff_required(True, 2)
        monkeypatch.delenv(name)
    assert not parallel._oversized_assembly_handoff_required(False, 2)
    assert not parallel._oversized_assembly_handoff_required(True, 0)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_NATIVE_OBJECT", "0")
    assert not parallel._oversized_assembly_handoff_required(True, 2)
    monkeypatch.delenv("PCC_DIRECT_INDEXED_NATIVE_OBJECT")
    darwin_pcc.implementation.name = "cpython"
    assert parallel._oversized_assembly_handoff_required(True, 2)
    assert calls == []


@pytest.mark.parametrize("jobs", (1, 4))
def test_ordinary_linux_keeps_packed_output_within_the_measured_peak(monkeypatch, jobs):
    """Large jobs share the pool only where memory fits all of it, and then
    each writes its own object. Alone, one needs that peak once."""
    from pcc.frontends.python import pipeline_frontend_parallel as parallel

    monkeypatch.setattr(workers, "sys", SimpleNamespace(
        platform="linux", implementation=SimpleNamespace(name="pcc")))
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    for name in (workers.WORKER_TREE_BUDGET_ENV, "PCC_WORKER_TREE_STATE_PATH",
                 "PCC_DIRECT_INDEXED_NATIVE_OBJECT", "PCC_DEFER_FRONTEND_CODEGEN_PLAN"):
        monkeypatch.delenv(name, raising=False)
    alone = workers.WORKER_COORDINATOR_RESERVE_BYTES + workers.COMPILED_CODEGEN_WORKER_PEAK_BYTES
    shared = (workers.WORKER_COORDINATOR_RESERVE_BYTES
              + max(2, jobs) * workers.COMPILED_CODEGEN_WORKER_PEAK_BYTES)
    for free in (0, alone - 1, alone, shared - 1, shared):
        monkeypatch.setattr(workers, "free_memory_bytes", lambda: free)
        assert parallel._oversized_assembly_handoff_required(True, 3) == (free < alone)
        assert parallel._serial_codegen_prefix_count(3, True, jobs) == (0 if free >= shared else 3)


@pytest.mark.parametrize("jobs", [3, 4])
@pytest.mark.parametrize("large", [1, 4, 16])
def test_large_workers_can_share_only_one_regular_slot(monkeypatch, jobs, large):
    from pcc.frontends.python import pipeline_frontend_parallel as parallel
    from pcc.frontends.python import worker_process_pool as pool

    monkeypatch.setattr(workers, "sys", SimpleNamespace(
        platform="darwin", implementation=SimpleNamespace(name="pcc")))
    for name in (workers.WORKER_TREE_BUDGET_ENV, "PCC_WORKER_TREE_STATE_PATH",
                 "PCC_DEFER_FRONTEND_CODEGEN_PLAN"):
        monkeypatch.delenv(name, raising=False)
    regular = 3 * 1024**3
    available = jobs * regular + 1024**3
    monkeypatch.setattr(workers, "_native_posix_call", lambda *args: available)
    commands = ["worker-" + str(i) for i in range(large + jobs + 1)]
    weighted, fixed, phases = [], [], []
    monkeypatch.setattr(pool, "run_weighted_worker_processes",
                        lambda *args: weighted.append(args))

    def run(packed=True, width=jobs, count=large):
        fixed.clear()
        weighted.clear()
        phases.clear()
        parallel._run_regular_codegen_worker_pools(
            commands, count, count, width,
            lambda batch, max_parallel: fixed.append((list(batch), max_parallel)),
            {}, lambda profile: 1, lambda profile, name, start: phases.append(name),
            packed=packed,
        )

    run()
    assert fixed == []
    assert phases == ["multi_frontend_codegen_weighted_workers"]
    (batch, charges, width, capacity), = weighted
    assert (batch, width, capacity) == (commands, jobs, jobs * regular)
    heavy = charges[0]
    assert charges == [heavy] * large + [regular] * (jobs + 1)
    assert 2 * heavy > capacity and heavy >= 6 * 1024**3
    assert heavy + regular == capacity < heavy + 2 * regular
    available -= 1
    run()
    assert not weighted
    assert fixed == [(commands[:large], 1), (commands[large:], jobs)]
    available += 1
    for name, value in (
        (workers.WORKER_TREE_BUDGET_ENV, "0"),
        (workers.WORKER_TREE_BUDGET_ENV, "invalid"),
        (workers.WORKER_TREE_BUDGET_ENV, str(24 * 1024**3)),
        ("PCC_WORKER_TREE_STATE_PATH", "/guard"),
        ("PCC_DEFER_FRONTEND_CODEGEN_PLAN", "/plan"),
    ):
        monkeypatch.setenv(name, value)
        run()
        assert not weighted and fixed[0] == (commands[:large], 1)
        monkeypatch.delenv(name)
    for args in ({"packed": False}, {"width": 2}, {"count": 0}, {"count": len(commands)}):
        run(**args)
        assert not weighted and fixed
    workers.sys.platform = "linux"
    run()
    assert not weighted
    workers.sys.platform = "darwin"
    workers.sys.implementation.name = "cpython"
    run()
    assert not weighted


def test_packed_charges_follow_the_actual_regular_assignments(monkeypatch, tmp_path):
    from pcc.frontends.python import pipeline_frontend_parallel as parallel

    monkeypatch.setattr(workers, "own_worker_prefixes", lambda: [["/pcc1"]])
    sources = []
    for index, sizes in enumerate(((64 * 1024, 1024**2), (0, 8), (9, 0), (65537, 10),
                                   (8, 1024**2 + 1), (8, None), (None, 8), (12, 8))):
        source = tmp_path / f"part{index}.py"
        sources.append(str(source))
        tree = tmp_path / f"module_{index}.json"
        for path, size in zip((source, tree), sizes):
            if size is not None:
                with path.open("wb") as stream:
                    stream.truncate(size)
    exports = tmp_path / "native_exports.json"
    chunks = [[7], [3], [2], [1, 4], [0], [5], [6]]

    def charges(prefix="/pcc1"):
        return parallel._packed_module_charges([prefix], sources, chunks, str(tmp_path), str(exports))

    assert charges() == []
    exports.write_bytes(b"")
    assert charges() == []
    exports.write_bytes(b"index")
    assert charges("/other") == []
    gib = 1024**3
    assert charges() == [v * gib for v in (2, 3, 3, 3, 2, 3, 3)]
    chunks = [[4], [1], [0]]
    assert charges() == [3 * gib, 3 * gib, 2 * gib]
    # Even a source and AST inside their size limits can have a large export view.
    with exports.open("wb") as stream:
        stream.truncate(64 * 1024**2)
    assert charges() == [3 * gib] * 3


@pytest.mark.parametrize("jobs,ceiling,expected", [(3, 10, 4), (4, 10, 6), (4, 5, 5), (4, 0, 4)])
def test_small_workers_share_the_existing_budget(monkeypatch, jobs, ceiling, expected):
    from pcc.frontends.python import pipeline_frontend_parallel as parallel
    from pcc.frontends.python import worker_process_pool as pool

    monkeypatch.setattr(workers, "sys", SimpleNamespace(
        platform="darwin", implementation=SimpleNamespace(name="pcc")))
    for key in (workers.WORKER_TREE_BUDGET_ENV, "PCC_WORKER_TREE_STATE_PATH",
                "PCC_DEFER_FRONTEND_CODEGEN_PLAN"):
        monkeypatch.delenv(key, raising=False)
    gib = 1024**3
    available = (jobs * 3 + 1) * gib
    monkeypatch.setattr(workers, "free_memory_bytes", lambda: available)
    commands = [f"worker-{i}" for i in range(10)]
    mixed = [2 * gib] * 4 + [3 * gib] + [2 * gib] * 3
    weighted, fixed = [], []
    monkeypatch.setattr(pool, "run_weighted_worker_processes", lambda *args: weighted.append(args))

    def run(charges):
        weighted.clear()
        fixed.clear()
        return parallel._run_regular_codegen_worker_pools(
            commands, 2, 2, jobs, lambda batch, max_parallel: fixed.append((batch, max_parallel)),
            {}, lambda _: 0, lambda *args: None,
            packed=True, auto_jobs=ceiling, regular_charges=charges,
        )

    assert run(mixed) == expected
    (batch, charges, width, capacity), = weighted
    assert not fixed and batch == commands
    assert (width, capacity) == (expected, jobs * 3 * gib)
    assert charges[:2] == [(jobs - 1) * 3 * gib] * 2
    assert charges[2:] == (mixed if ceiling else [3 * gib] * 8)
    assert charges[0] + min(charges) <= capacity < charges[0] + 2 * min(charges)
    for rejected in (mixed[:-1], [3 * gib // 2] * 8):
        assert run(rejected) == jobs
        assert weighted[0][1][2:] == [3 * gib] * 8
    available -= 1
    assert run(mixed) == 0
    assert not weighted and fixed == [(commands[:2], 1), (commands[2:], jobs)]


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin",))
def test_native_program_can_size_workers_without_host_tools(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python_multi
    from scripts.verify_nolibpython import check_native_linkage

    source = tmp_path / "headroom.py"
    source.write_text('''from pcc.frontends.python.pipeline_frontend_workers import (
    free_memory_bytes, compiled_native_auto_jobs, compiled_native_export_jobs,
    unguarded_codegen_reservations,
)

def main():
    print(free_memory_bytes(), compiled_native_auto_jobs(10), compiled_native_export_jobs(10))
    weights, capacity = unguarded_codegen_reservations(2, 5, 4)
    print(capacity, *weights)

main()
''')
    app = tmp_path / "headroom"
    compile_python_multi(
        [str(Path(workers.__file__)), str(source)], str(app),
        module_names=[workers.__name__, "headroom"], entry_module="headroom",
        recursive_stdlib=True, runtime_archive=str(pcc_runtime_archive),
        backend="self", ir_scaffold_mode="on",
    )
    check_native_linkage(app)
    env = dict(PATH="/nonexistent", HOME=str(tmp_path), TMPDIR=str(tmp_path))
    result = subprocess.run([str(app)], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=20)
    assert (result.returncode, result.stderr) == (0, "")
    admission, charged = result.stdout.splitlines()
    memory, codegen, exports = map(int, admission.split())
    sizes = list(map(int, charged.split()))
    # The second Mach observation may detect pressure after the first.
    assert sizes in ([0], [v * 1024**3 for v in (12, 9, 9, 3, 3, 3)])
    assert 0 < memory <= os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGESIZE")
    assert memory % os.sysconf("SC_PAGESIZE") == 0
    assert 2 <= codegen <= 4 and codegen <= exports <= 10
    if memory > 12 * 1024**3:
        assert codegen >= 3 and exports == 10


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin",))
@pytest.mark.parametrize("regular", [4, 16, 64])
def test_ordinary_pcc1_keeps_all_mixed_size_workers(tmp_path, pcc_runtime_archive, regular):
    import json
    import sys

    from scripts.verify_nolibpython import check_native_linkage

    compiler = Path(os.environ["PCC1_BINARY"]).resolve(strict=True)
    check_native_linkage(compiler)
    src = tmp_path / "src"
    src.mkdir()
    calls, imports = [], []
    for i in range(regular):
        (src / f"part{i}.py").write_text(f"def adjust(x): return x + {i}\n")
        imports.append(f"from part{i} import adjust as step{i}")
        calls.append(f"    x = step{i}(x)")
    program = src / "main.py"
    program.write_text("\n".join([
        *imports, "def main():", "    x = 42", *calls, "    print(x)", "main()",
    ]) + "\n" + "# large source for worker admission\n" * 6500)
    expected = subprocess.check_output(
        [sys.executable, "-B", "-s", "-S", "-E", str(program)], cwd=src, timeout=10,
    )
    assert expected == f"{42 + sum(range(regular))}\n".encode()
    image = tmp_path / "example"
    profile = tmp_path / "profile.json"
    root = str(Path(__file__).resolve().parents[2])
    env = {
        "HOME": str(tmp_path), "TMPDIR": str(tmp_path), "PATH": "/nonexistent",
        "PCC_RUNTIME_ARCHIVE": str(pcc_runtime_archive), "PCC_SOURCE_ROOT": root,
        "PCC_REPO_ROOT": root, "PCC_HOST_PYTHON": "/nonexistent", "PCC_HOST_PCC": "/nonexistent",
    }
    result = subprocess.run(
        [str(compiler), "--profile-json", str(profile), str(program), "-o", str(image)],
        cwd=tmp_path, capture_output=True, timeout=90, env=env,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    check_native_linkage(image)
    assert subprocess.check_output([str(image)], env=env, cwd=tmp_path, timeout=10) == expected
    report = json.loads(profile.read_text())
    counts = report["counters"]
    assert counts["multi_files"] == regular + 1
    assert counts["multi_frontend_codegen_oversized_chunks"] == 1
    assert counts["multi_frontend_codegen_oversized_jobs"] == 1
    assert counts["multi_direct_ir_text_bytes"] == 0
    handoff = counts["multi_frontend_codegen_oversized_assembly_handoff"]
    assert handoff == counts.get("multi_direct_assembly_modules", 0)
    assert counts["multi_direct_native_object_modules"] + handoff == regular + 1
    phases = report["phase_totals_ms"]
    if "multi_frontend_codegen_weighted_workers" in phases:
        assert 3 <= counts["multi_frontend_codegen_safe_jobs"] <= 4
        safe = counts["multi_frontend_codegen_safe_jobs"]
        jobs = counts["multi_frontend_worker_requested_concurrency"]
        assert counts["multi_frontend_codegen_weighted_jobs"] == min(regular, jobs, safe * 3 // 2)
        assert handoff == 0
        assert "multi_frontend_codegen_oversized_workers" not in phases
        assert "multi_frontend_codegen_safe_workers" not in phases
    else:
        # Low-memory runs keep both serial and fixed-width groups.
        assert "multi_frontend_codegen_oversized_workers" in phases
        assert "multi_frontend_codegen_safe_workers" in phases
