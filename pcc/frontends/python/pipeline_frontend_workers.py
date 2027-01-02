"""Worker admission, resident-memory observations, and frontend chunking policy."""

from __future__ import annotations

import json
import os
import sys

from pcc.extern import c_int64, extern
from pcc.frontends.python.symbol_names import set_program_modules


_native_current_rss_bytes = extern("pcc_os_current_rss_bytes", (), c_int64)
_native_peak_rss_bytes = extern("pcc_os_peak_rss_bytes", (), c_int64)
_native_posix_call = extern(
    "pcc_posix_call", (c_int64, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64), c_int64,
)
_DARWIN_MEMORY_HEADROOM = 1080
# pcc has one collector (number 0, docs/status.md "One collector"). Worker
# cost models and recorded execution-class keys keep that number, so priors
# recorded before the selector's removal keep their keys.
_ONE_COLLECTOR = 0


_TRUE_VALUES = ("1", "true", "yes", "on")
_AUTO_VALUES = ("auto", "on", "true", "yes")
WORKER_MANIFEST_V1 = "pcc.frontends.python.codegen_worker.v1"
WORKER_MANIFEST_V2 = "pcc.frontends.python.codegen_worker.v2"
WORKER_MANIFEST_V3 = "pcc.frontends.python.codegen_worker.v3"
WORKER_MANIFEST_V4 = "pcc.frontends.python.codegen_worker.v4"
WORKER_MANIFEST_V5 = "pcc.frontends.python.codegen_worker.v5"
WORKER_MANIFEST_V6 = "pcc.frontends.python.codegen_worker.v6"
# Keep small graphs inline. A large build may write several manifests per
# module, each otherwise containing every source path in the program.
_SHARED_TABLE_MIN_CHARS = 64 * 1024
WORKER_ERROR_MAX_BYTES = 16384

# Export batches retain all lifted ASTs until publication. Keep their size
# independent of the number of active processes. Codegen is one module per
# task on both execution owners, so both use the existing indexed export view
# and no completed module's allocator/IR state survives into the next task.
SOURCE_WORKER_MODULES_PER_CHUNK = 8

# Source size is a deliberately cheap, pre-codegen proxy for the retained
# frontend heap.  In the compiler closure, sources at or above this boundary
# include the large type-inference/codegen tables whose isolated codegen takes
# a few seconds but whose wall time grows by an order of magnitude when ten of
# them start together.  Run those short-lived processes without overlapping
# their peak heaps; the remaining shards can use a small bounded pool.
SOURCE_WORKER_OVERSIZED_BYTES = 200_000
SOURCE_WORKER_AUTO_SAFE_JOBS = 2
SOURCE_WORKER_AST_OVERSIZED_BYTES = 6_000_000

# Unified worker admission: jobs = min(cpu budget, hard risk cap, memory
# budget / measured per-worker peak).  Executor differences enter only through
# the measured peak constants; there is no per-stage special case.  Peaks were
# measured on the 224-module compiler closure (docs/goal/evidence/
# HARNESS-P0-STAGE2-MEMORY-SAFE-DEFAULT/002-stage2-critical-path-prediction.md):
# host CPython frontend worker 1.7 GiB, compiled pcc1 safe-band worker
# <=2.5 GiB (oversized-band pcc1 workers reach 6.0 GiB and stay serialized by
# the source/AST split above this pool).  The budget arrives through
# PCC_WORKER_TREE_BUDGET_BYTES; an absent or unparsable value means "unknown"
# and preserves the historical cpu/hard-cap behavior.
WORKER_TREE_BUDGET_ENV = "PCC_WORKER_TREE_BUDGET_BYTES"
HOST_SOURCE_WORKER_PEAK_BYTES = 2147483648
COMPILED_SAFE_WORKER_PEAK_BYTES = 3221225472
COMPILED_OVERSIZED_WORKER_PEAK_BYTES = 6442450944
WORKER_COORDINATOR_RESERVE_BYTES = 1073741824
# Reuse the existing frontend calibration's 128 MiB fixed launch/allocator
# allowance. A live parent is quiescent while the fixed-width pool runs; this
# covers pool command/env vectors and allocator rounding, not child memory.
WORKER_COORDINATOR_RSS_HEADROOM_BYTES = 134217728
HOST_SOURCE_WORKER_AUTO_CAP = 10

# Export workers parse/lift one module and summary workers decode one AST and
# publish one compact effect wire.  They are short-lived one-module processes,
# unlike codegen workers which retain inferred types, builder state and IR.
# All 392 compiler modules as singleton pcc1 export workers peaked at 310 MB
# RSS (pcc.frontends.c.parse.c_parsetab); 512 MiB per worker covers that by 25% + 128 MiB.
# The earlier 7 GiB reserve came from a coordinator that itself held ~6 GiB.
# In the current 392-module Stage2 the pcc1 coordinator stayed <= 1.51 GiB
# while export workers ran and <= 1.75 GiB during summaries (tree <= 2.50
# GiB), so 3 GiB covers it by 70%.  The 8 GiB envelope now admits 10 light
# workers without changing the 3 GiB codegen risk class.
COMPILED_EXPORT_WORKER_PEAK_BYTES = 536870912
COMPILED_EXPORT_COORDINATOR_RESERVE_BYTES = 3221225472
COMPILED_EXPORT_AUTO_CAP = 10
COMPILED_SUMMARY_WORKER_PEAK_BYTES = 536870912
COMPILED_SUMMARY_COORDINATOR_RESERVE_BYTES = 3221225472
COMPILED_SUMMARY_AUTO_CAP = 10
# Without a tree budget the free memory of the machine bounds the pools. The
# compiled codegen workers of Stage2 on Linux x86_64 (f4993006b), the largest
# modules of the compiler included, peaked at 1.31 GB (pcc.frontends.python.
# codegen.class_gen, 459 KB of source).
COMPILED_CODEGEN_WORKER_PEAK_BYTES = 1610612736
# Ordinary Darwin builds do not have a process-tree guard. In a cold
# Cython build we sampled up to 0.90 GB per regular codegen worker
# and 0.68 GB in the coordinator. Four at those sizes would stay under
# the 4.47 GB link peak. Eight reached 5.03 GB together. These are
# estimates for admission, not limits on a worker's actual memory.
DARWIN_CODEGEN_WORKER_CAP = 4


class FrontendWorkerContractError(ValueError):
    """A worker manifest or result violated the frontend process contract."""


def worker_tree_budget_bytes(raw: str) -> int:
    normalized = str(raw or "").strip()
    if not normalized:
        return 0
    try:
        budget = int(normalized)
    except ValueError:
        return 0
    if budget < 0:
        return 0
    return budget


def _host_coordinator_rss_bytes() -> int:
    """Keep the host compatibility entry outside native dependency discovery."""
    import sys as execution_runtime
    if execution_runtime.implementation.name != "pcc":
        from pcc.frontends.python.worker_resource_host_rss import coordinator_rss_bytes

        return coordinator_rss_bytes(sys, _host_windows_rss_bytes)
    raise RuntimeError("host RSS projection is unavailable under native pcc")


def _host_windows_rss_bytes(peak: bool) -> int:
    """Keep the host compatibility entry outside native dependency discovery."""
    import sys as execution_runtime
    if execution_runtime.implementation.name != "pcc":
        from pcc.frontends.python.worker_resource_host_rss import windows_rss_bytes

        return windows_rss_bytes(peak)
    raise RuntimeError("host RSS projection is unavailable under native pcc")


def _coordinator_rss_bytes() -> int:
    if sys.implementation.name == "pcc":
        # This is the existing owned Darwin/Linux boundary, not a host oracle.
        return _native_current_rss_bytes()
    return _host_coordinator_rss_bytes()


def _worker_peak_rss_bytes() -> int:
    if sys.implementation.name == "pcc":
        return _native_peak_rss_bytes()
    return _host_coordinator_rss_bytes()


def _worker_collector() -> int:
    # Host and native workers run the same one collector; the runtime no
    # longer reads PCC_GC_BACKEND, so neither does this projection.
    return _ONE_COLLECTOR


def _resident_coordinator_reserve(configured_floor: int, observed_rss: int) -> int:
    if observed_rss <= 0:
        raise FrontendWorkerContractError(
            "budgeted worker admission requires coordinator RSS; "
            "RSS observation is unavailable on this platform"
        )
    return max(int(configured_floor), int(observed_rss) + WORKER_COORDINATOR_RSS_HEADROOM_BYTES)



def compiled_native_worker_budget(tree_budget_bytes: int, coordinator_floor_bytes: int) -> int:
    """Available bytes observed by the process which will actually spawn."""
    if tree_budget_bytes <= 0:
        return 0
    reserve = _resident_coordinator_reserve(coordinator_floor_bytes, _coordinator_rss_bytes())
    available = int(tree_budget_bytes) - reserve
    if available <= 0:
        raise FrontendWorkerContractError(
            "worker tree budget leaves no child memory: budget=" + str(tree_budget_bytes)
            + " coordinator=" + str(reserve)
        )
    return available


def _phase_budget_jobs(cpu_budget: int, memory_budget_bytes: int,
                       worker_peak_bytes: int, coordinator_reserve_bytes: int,
                       hard_cap: int) -> int:
    if worker_peak_bytes <= 0 or coordinator_reserve_bytes < 0:
        raise FrontendWorkerContractError("worker memory reservations must be positive")
    jobs = max(1, min(int(cpu_budget), int(hard_cap)))
    if memory_budget_bytes > 0:
        remaining = int(memory_budget_bytes) - int(coordinator_reserve_bytes)
        by_memory = remaining // int(worker_peak_bytes)
        if by_memory < 1:
            raise FrontendWorkerContractError(
                "worker memory budget cannot admit one task: budget="
                + str(memory_budget_bytes) + " coordinator="
                + str(coordinator_reserve_bytes) + " worker=" + str(worker_peak_bytes)
            )
        jobs = min(jobs, by_memory)
    return jobs


def budget_jobs(
    cpu_budget: int,
    memory_budget_bytes: int,
    per_worker_peak_bytes: int,
    hard_cap: int,
) -> int:
    return _phase_budget_jobs(
        cpu_budget, memory_budget_bytes, per_worker_peak_bytes,
        WORKER_COORDINATOR_RESERVE_BYTES, hard_cap,
    )


def frontend_jobs(job_count_hint: int, raw: str, cpu_budget: int) -> int:
    normalized = str(raw or "").strip().lower()
    if not normalized:
        normalized = "auto"
    if normalized in ("0", "off", "false", "no"):
        return 1
    if normalized in _AUTO_VALUES:
        # This is a CPU ceiling. Real admission belongs to the spawning
        # process, once actual graph/AST inputs and its resident RSS are known.
        jobs = max(1, min(int(cpu_budget), HOST_SOURCE_WORKER_AUTO_CAP))
    else:
        try:
            jobs = int(normalized)
        except ValueError:
            jobs = 1
    if jobs < 2 or job_count_hint < 2:
        return 1
    if jobs > job_count_hint:
        jobs = job_count_hint
    return jobs


def _labelled_number(path: str, label: str) -> int:
    """The number after *label* in a kernel text table, or -1."""
    with open(path, "r", encoding="ascii") as stream:
        for line in stream:
            fields = line.split()
            if len(fields) >= 2 and fields[0] == label and fields[1].isdigit():
                return int(fields[1])
    return -1


def _cgroup_free_bytes(root: str = "/sys/fs/cgroup") -> int:
    """What a container's memory limit leaves, or -1 without one. The kernel
    gives inactive file pages back before it enforces the limit."""
    try:
        with open(root + "/memory.max", "r", encoding="ascii") as stream:
            limit = stream.read().strip()
        with open(root + "/memory.current", "r", encoding="ascii") as stream:
            used = stream.read().strip()
        if not limit.isdigit() or not used.isdigit():
            return -1  # "max"
        cached = _labelled_number(root + "/memory.stat", "inactive_file")
    except OSError:
        return -1
    return max(0, int(limit) - int(used) + max(0, cached))


def free_memory_bytes(meminfo: str = "/proc/meminfo") -> int:
    """The memory that new processes can use without swapping, or 0 where the
    platform does not tell."""
    if meminfo == "/proc/meminfo" and sys.platform == "darwin" and sys.implementation.name == "pcc":
        return max(0, _native_posix_call(_DARWIN_MEMORY_HEADROOM, 0, 0, 0, 0, 0, 0))
    try:
        free = _labelled_number(meminfo, "MemAvailable:") * 1024
    except OSError:
        return 0
    if free <= 0:
        return 0
    limit = _cgroup_free_bytes()
    return free if limit < 0 else min(free, limit)


def unguarded_source_package_jobs(jobs: int, native_wheel: bool) -> int:
    """Leave room for the coordinator plus each independently isolated worker.

    Reserve the full oversized band per worker on a native wheel graph.
    An unknown headroom estimate cannot admit a second worker.
    """
    free = free_memory_bytes()
    peak = COMPILED_OVERSIZED_WORKER_PEAK_BYTES if native_wheel else COMPILED_SAFE_WORKER_PEAK_BYTES
    if free < WORKER_COORDINATOR_RESERVE_BYTES + 2 * peak:
        return 1
    cap = DARWIN_CODEGEN_WORKER_CAP if sys.platform == "darwin" else HOST_SOURCE_WORKER_AUTO_CAP
    return budget_jobs(jobs, free, peak, cap)


def unguarded_native_jobs(jobs: int, worker_peak_bytes: int, hard_cap: int) -> int:
    """The width of a compiled-worker pool in an ordinary run, which declares
    no tree budget: as many processors as free memory has room for workers of
    this class, and the old fixed width where that is unknown or less."""
    free = free_memory_bytes() - WORKER_COORDINATOR_RESERVE_BYTES
    width = max(SOURCE_WORKER_AUTO_SAFE_JOBS, free // int(worker_peak_bytes))
    return max(1, min(int(jobs), int(hard_cap), width))


def unguarded_oversized_object_fits() -> bool:
    """Whether a large compiled worker can emit its packed object itself
    beside the live coordinator.

    Even if all workers are serialized, emitting the packed object in the
    worker can overlap its frontend heap. On Darwin use the full large-worker
    estimate above. Elsewhere large jobs that share the pool were admitted by
    ``unguarded_codegen_overlaps`` with the measured peak of a worker that
    writes objects, and those that run alone need that peak once.
    """
    if sys.implementation.name != "pcc":
        return False
    peak = COMPILED_OVERSIZED_WORKER_PEAK_BYTES if sys.platform == "darwin" else COMPILED_CODEGEN_WORKER_PEAK_BYTES
    return free_memory_bytes() >= WORKER_COORDINATOR_RESERVE_BYTES + peak


def unguarded_codegen_overlaps(jobs: int) -> bool:
    """Whether an ordinary run's largest modules can share the pool of the
    others. Where free memory gives only the old width they run alone first."""
    if sys.platform == "darwin" and sys.implementation.name == "pcc":
        # Do not pool several large workers. A packed job may share
        # one ordinary slot under the weighted policy below.
        return False
    free = free_memory_bytes() - WORKER_COORDINATOR_RESERVE_BYTES
    return free >= max(SOURCE_WORKER_AUTO_SAFE_JOBS, int(jobs)) * COMPILED_CODEGEN_WORKER_PEAK_BYTES


def unguarded_codegen_reservations(large: int, count: int, jobs: int):
    """Give a large packed worker all but one ordinary slot.

    At width three or four this admits at most one large worker and
    one regular neighbour. The same budget pays for the full regular
    width when no large job remains. Recheck pressure at dispatch.
    """
    if (not 0 < large < count or not 3 <= jobs <= DARWIN_CODEGEN_WORKER_CAP
            or sys.platform != "darwin" or sys.implementation.name != "pcc"
            or os.environ.get(WORKER_TREE_BUDGET_ENV, "")
            or os.environ.get("PCC_WORKER_TREE_STATE_PATH", "")
            or os.environ.get("PCC_DEFER_FRONTEND_CODEGEN_PLAN", "")):
        return [], 0
    regular = COMPILED_SAFE_WORKER_PEAK_BYTES
    capacity = jobs * regular
    heavy = max(COMPILED_OVERSIZED_WORKER_PEAK_BYTES, capacity - regular)
    if free_memory_bytes() < WORKER_COORDINATOR_RESERVE_BYTES + capacity:
        return [], 0
    return [heavy] * large + [regular] * (count - large), capacity


def compiled_native_auto_jobs(jobs: int) -> int:
    """Bound an automatic compiled-worker lane by its memory contract."""
    budget = worker_tree_budget_bytes(os.environ.get(WORKER_TREE_BUDGET_ENV, ""))
    if budget <= 0:
        if sys.platform == "darwin" and sys.implementation.name == "pcc":
            return unguarded_native_jobs(jobs, COMPILED_SAFE_WORKER_PEAK_BYTES, DARWIN_CODEGEN_WORKER_CAP)
        return unguarded_native_jobs(jobs, COMPILED_CODEGEN_WORKER_PEAK_BYTES, HOST_SOURCE_WORKER_AUTO_CAP)
    reserve = _resident_coordinator_reserve(WORKER_COORDINATOR_RESERVE_BYTES, _coordinator_rss_bytes())
    return _phase_budget_jobs(
        jobs, budget, COMPILED_SAFE_WORKER_PEAK_BYTES,
        reserve, SOURCE_WORKER_AUTO_SAFE_JOBS,
    )


def _compiled_native_light_jobs(
    jobs: int,
    worker_peak_bytes: int,
    coordinator_reserve_bytes: int,
    hard_cap: int,
) -> int:
    selected = max(1, min(int(jobs), int(hard_cap)))
    budget = worker_tree_budget_bytes(os.environ.get(WORKER_TREE_BUDGET_ENV, ""))
    if budget <= 0:
        return unguarded_native_jobs(selected, worker_peak_bytes, hard_cap)
    reserve = _resident_coordinator_reserve(
        coordinator_reserve_bytes, _coordinator_rss_bytes(),
    )
    # Fixed-width admission uses estimates, not enforceable RSS leases. The
    # enclosing process-tree guard remains required if a worker exceeds them.
    return _phase_budget_jobs(selected, budget, worker_peak_bytes, reserve, hard_cap)


def compiled_native_export_jobs(jobs: int) -> int:
    """Derive the compiled export width from its measured memory class."""

    return _compiled_native_light_jobs(
        jobs,
        COMPILED_EXPORT_WORKER_PEAK_BYTES,
        COMPILED_EXPORT_COORDINATOR_RESERVE_BYTES,
        COMPILED_EXPORT_AUTO_CAP,
    )


def compiled_native_summary_jobs(jobs: int) -> int:
    """Baseline summary cap; the input-aware path uses summary_plan below."""

    return _compiled_native_light_jobs(
        jobs,
        COMPILED_SUMMARY_WORKER_PEAK_BYTES,
        COMPILED_SUMMARY_COORDINATOR_RESERVE_BYTES,
        COMPILED_SUMMARY_AUTO_CAP,
    )


def summary_worker_peak_bytes(ast_bytes: int, export_bytes: int, collector: int) -> int:
    """Sample-calibrated reservation, not an enforced resident-memory limit.

    The same largest eight-module batch was replayed. Coefficients
    20/40/40/26/44 bytes per input byte cover all observed peaks before the
    existing 25% + 128 MiB margin. Include both AST and shared effect wire;
    exports-size extrapolation remains an estimate. See the retained fixture.
    """
    if ast_bytes < 0 or export_bytes < 0:
        raise FrontendWorkerContractError("negative summary input size")
    if collector == 0:
        expansion = 20
    elif collector == 1 or collector == 2:
        expansion = 40
    elif collector == 3:
        expansion = 26
    elif collector == 4:
        expansion = 44
    else:
        raise FrontendWorkerContractError("invalid summary collector identity")
    working = 134217728 + (int(ast_bytes) + int(export_bytes)) * expansion
    reservation = (working * 5 + 3) // 4 + 134217728
    return max(COMPILED_SUMMARY_WORKER_PEAK_BYTES, reservation)


def _summary_memory_chunks(ast_sizes, export_bytes: int, collector: int,
                           available_bytes: int):
    chunks = []
    chunk = []
    ast_bytes = 0
    for index in range(len(ast_sizes)):
        size = int(ast_sizes[index])
        if size < 0:
            raise FrontendWorkerContractError("negative summary AST size")
        peak = summary_worker_peak_bytes(ast_bytes + size, export_bytes, collector)
        if chunk and (len(chunk) >= 8 or (available_bytes >= 0 and peak > available_bytes)):
            chunks.append(chunk)
            chunk = []
            ast_bytes = 0
            peak = summary_worker_peak_bytes(size, export_bytes, collector)
        if available_bytes >= 0 and peak > available_bytes:
            raise FrontendWorkerContractError(
                "summary budget cannot admit one module: index=" + str(index)
                + " ast_bytes=" + str(size) + " worker=" + str(peak)
                + " available=" + str(available_bytes)
            )
        chunk.append(index)
        ast_bytes += size
    if chunk:
        chunks.append(chunk)
    return chunks


def compiled_native_summary_plan(jobs: int, ast_sizes, export_bytes: int):
    """Plan semantic-preserving batches and one conservative fixed pool width."""
    budget = worker_tree_budget_bytes(os.environ.get(WORKER_TREE_BUDGET_ENV, ""))
    collector = _worker_collector()
    reserve = COMPILED_SUMMARY_COORDINATOR_RESERVE_BYTES
    observed_rss = -1
    available = -1
    if budget > 0:
        observed_rss = _coordinator_rss_bytes()
        reserve = _resident_coordinator_reserve(reserve, observed_rss)
        available = max(0, budget - reserve)
    chunks = _summary_memory_chunks(ast_sizes, export_bytes, collector, available)
    largest = 0
    for chunk in chunks:
        size = 0
        for index in chunk:
            size += int(ast_sizes[index])
        largest = max(largest, summary_worker_peak_bytes(size, export_bytes, collector))
    selected = min(max(1, int(jobs)), COMPILED_SUMMARY_AUTO_CAP)
    if budget > 0 and chunks:
        selected = _phase_budget_jobs(selected, budget, largest, reserve, COMPILED_SUMMARY_AUTO_CAP)
    elif budget <= 0:
        selected = unguarded_native_jobs(selected, max(largest, COMPILED_SUMMARY_WORKER_PEAK_BYTES),
                                         COMPILED_SUMMARY_AUTO_CAP)
    details = {
        "schema": "pcc.summary-worker-admission.v1", "collector": collector,
        # Keep the admission schema without sending a retired selector.
        "worker_env": "",
        "tree_budget_bytes": budget, "coordinator_rss_bytes": observed_rss,
        "coordinator_reserve_bytes": reserve, "worker_peak_reservation_bytes": largest,
        "effect_wire_bytes": int(export_bytes), "chunks": len(chunks), "jobs": selected,
        "rss_enforcement": "outer-process-tree-guard", "pool": "fixed-width",
        "rss_source": "owned-current" if sys.implementation.name == "pcc" else "host-high-water",
    }
    return chunks, selected, details


def numeric_jobs_override(raw: str) -> bool:
    normalized = str(raw or "").strip().lower()
    return bool(normalized and normalized not in _AUTO_VALUES)


def worker_timing_enabled(raw: str) -> bool:
    return str(raw or "").strip().lower() in _TRUE_VALUES


def worker_env_prefix(*, timing_enabled: bool) -> str:
    prefix = "PCC_PY_FRONTEND_JOBS=1"
    if timing_enabled:
        prefix += " PCC_PY_FRONTEND_WORKER_TIMING=1"
    return prefix


def ast_wire_enabled(raw: str) -> bool:
    return str(raw or "").strip().lower() in _TRUE_VALUES


def is_native_worker_executable(path: str) -> bool:
    try:
        with open(path, "rb") as stream:
            magic = stream.read(4)
    except OSError:
        return True
    if magic == b"\x7fELF":
        return True
    if magic in (
        b"\xfe\xed\xfa\xce",
        b"\xce\xfa\xed\xfe",
        b"\xfe\xed\xfa\xcf",
        b"\xcf\xfa\xed\xfe",
        b"\xca\xfe\xba\xbe",
        b"\xbe\xba\xfe\xca",
    ):
        return True
    if magic.startswith(b"#!"):
        return False
    return True


def worker_executable_candidates(
    sys_executable: str,
    argv_zero: str,
) -> tuple[str, ...]:
    # A PATH launch (including uv run) can give native sys.executable and
    # argv[0] the same bare name. Resolve it once for both worker dispatch
    # and admission. A same-named file in the project is not the worker.
    if sys_executable and sys_executable == argv_zero and not os.path.dirname(sys_executable):
        # A worker process starts without these modules, a quarter of its start.
        import shutil

        installed = shutil.which(sys_executable)
        if not installed:
            return ()
        return (os.path.abspath(installed),)
    candidates = []
    for candidate in (sys_executable, argv_zero):
        text = str(candidate or "")
        if not text or text in candidates:
            continue
        candidates.append(text)
    return tuple(candidates)


def own_worker_prefixes(implementation=None, executable=None, argv_zero=None) -> list:
    """Command prefixes this compiler spawns for its own frontend workers.

    CPython runs ``python -m pcc``; a native pcc runs its own executable, which
    the pipeline selects from ``sys.executable`` and ``argv[0]``. Arguments
    default to the running process.
    """
    if implementation is None:
        implementation = sys.implementation.name
    if executable is None:
        try:
            executable = str(getattr(sys, "executable", "") or "")
        except Exception:
            executable = ""
    if argv_zero is None:
        argv_zero = ""
        try:
            if len(sys.argv) > 0:
                argv_zero = str(sys.argv[0] or "")
        except Exception:
            pass
    if implementation == "cpython":
        return [[executable, "-m", "pcc"]] if executable else []
    if implementation != "pcc":
        return []
    return [[candidate] for candidate in worker_executable_candidates(executable, argv_zero)]


def native_worker_name(executable: str) -> bool:
    """A native compiler may itself be the installed python3 command."""
    base = os.path.basename(executable).lower()
    if base.endswith(".py"):
        return False
    if not base.startswith("python"):
        return True
    if sys.implementation.name != "pcc":
        return False
    launched = str(sys.executable or "")
    return executable in worker_executable_candidates(launched, launched)


def select_native_worker_executable(
    candidates: tuple[str, ...],
    *,
    native_predicate,
) -> str:
    for executable in candidates:
        if not native_worker_name(executable):
            continue
        if os.path.isfile(executable) and native_predicate(executable):
            return executable
    return ""


# Below this much source in all, the compiler's own fixed costs exceed the
# program's: another pcc1 process costs 40 ms, a full collection of the loaded
# compiler 30 ms, and neither has anything of the program's to save.
SMALL_PROGRAM_SOURCE_BYTES = 32 * 1024


def small_program(src_paths) -> bool:
    """Whether the program's whole source is under the fixed-cost bound."""
    source_bytes = 0
    for src_path in src_paths:
        try:
            source_bytes += os.path.getsize(src_path)
        except OSError:
            return False
        if source_bytes > SMALL_PROGRAM_SOURCE_BYTES:
            return False
    return True


def codegen_chunks(src_paths, jobs: int):
    weighted = []
    index = 0
    while index < len(src_paths):
        try:
            with open(src_paths[index], "r", encoding="utf-8") as stream:
                weight = len(stream.read())
        except OSError:
            weight = 1
        insert_at = 0
        while insert_at < len(weighted) and weighted[insert_at][0] >= weight:
            insert_at += 1
        weighted.insert(insert_at, (weight, index))
        index += 1

    if jobs >= len(src_paths):
        # Singleton ownership is a cardinality contract, not a positive-cost
        # assumption. Empty package markers have zero source weight and must
        # not share the same still-zero bucket. Retain the weighted order used
        # by nonempty singleton assignments; admission width is unchanged.
        return [[source_index] for _weight, source_index in weighted]

    chunks = []
    totals = []
    index = 0
    while index < jobs:
        chunks.append([])
        totals.append(0)
        index += 1
    for weight, source_index in weighted:
        target = 0
        scan = 1
        while scan < len(totals):
            if totals[scan] < totals[target]:
                target = scan
            scan += 1
        chunks[target].append(source_index)
        totals[target] += weight

    result = []
    for chunk in chunks:
        if chunk:
            chunk.sort()
            result.append(chunk)
    return result


def split_codegen_chunks_by_source_size(
    src_paths,
    chunks,
    threshold_bytes: int = SOURCE_WORKER_OVERSIZED_BYTES,
    *,
    sidecar_dir: str = "",
    sidecar_threshold_bytes: int = SOURCE_WORKER_AST_OVERSIZED_BYTES,
):
    """Extract oversized source/AST inputs into descending singleton chunks.

    ``chunks`` already owns stable, source-order indices.  Safe residual
    chunks retain that order. Oversized modules are largest-first so
    admission can reserve their memory before lighter jobs. Once export has
    published AST sidecars, their byte size supplements source size: generated
    compact source can expand into a much larger compiler object graph.  A
    missing source/sidecar remains a normal worker error later rather than
    being hidden by scheduling policy.
    """

    threshold = int(threshold_bytes)
    if threshold < 1:
        threshold = 1
    oversized = []
    safe_chunks = []
    for chunk in chunks:
        safe_chunk = []
        for source_index in chunk:
            try:
                source_bytes = os.path.getsize(src_paths[source_index])
            except OSError:
                source_bytes = 0
            sidecar_bytes = 0
            if sidecar_dir:
                sidecar_path = os.path.join(
                    sidecar_dir,
                    "module_" + str(source_index) + ".json",
                )
                try:
                    sidecar_bytes = os.path.getsize(sidecar_path)
                except OSError:
                    sidecar_bytes = 0
            oversized_weight = source_bytes
            is_oversized = source_bytes >= threshold
            if sidecar_bytes >= int(sidecar_threshold_bytes):
                is_oversized = True
                if sidecar_bytes > oversized_weight:
                    oversized_weight = sidecar_bytes
            if is_oversized:
                oversized.append((oversized_weight, int(source_index)))
            else:
                safe_chunk.append(source_index)
        if safe_chunk:
            safe_chunks.append(safe_chunk)
    oversized.sort(key=lambda item: (-item[0], item[1]))
    return [[source_index] for _size, source_index in oversized], safe_chunks


def codegen_chunk_count(
    src_count: int,
    jobs: int,
    worker_prefix,
    *,
    native_predicate,
) -> int:
    src_count = int(src_count)
    jobs = int(jobs)
    if src_count <= 1:
        return 1
    # A smaller machine must not receive larger heaps or a different export
    # view. Singleton host/native workers share the same dependency closure.
    return src_count


def _module_table(src_paths, module_names, sibling_inits):
    lines = [str(len(sibling_inits)) + "\n"]
    for name in sibling_inits:
        lines.append(str(name) + "\n")
    lines.append(str(len(src_paths)) + "\n")
    for index, source in enumerate(src_paths):
        lines.append(str(index) + "\t" + str(module_names[index]) + "\t" + str(source) + "\n")
    return "".join(lines)


def _module_table_path(manifest, digest):
    return os.path.join(os.path.dirname(manifest), "modules-" + digest + ".table")


class WorkerManifestBatch:
    """Share large source tables only within a compiler-owned worker directory."""

    def __init__(self):
        self.inputs = None
        self.table = ""
        self.table_digest = ""
        self.table_path = ""

    def write(self, *args, **options):
        options["_batch"] = self
        write_worker_manifest(*args, **options)

    def module_table(self, src_paths, module_names, sibling_inits):
        # The producer owns lists of strings. Snapshot the sequences so an
        # in-place change cannot make the next worker use an earlier graph.
        inputs = tuple(src_paths), tuple(module_names), tuple(sibling_inits)
        if inputs != self.inputs:
            table = _module_table(src_paths, module_names, sibling_inits)
            self.inputs = inputs
            self.table = table
            self.table_digest = ""
            self.table_path = ""
        return self.table

    def publish_table(self, manifest):
        import hashlib

        if not self.table_digest:
            self.table_digest = hashlib.sha256(self.table.encode("utf-8")).hexdigest()
        path = _module_table_path(manifest, self.table_digest)
        if path != self.table_path:
            # The coordinator writes before dispatch. A later phase can find
            # an earlier batch's table, which must still match byte for byte.
            data = self.table.encode("utf-8")
            try:
                with open(path, "xb") as stream:
                    if stream.write(data) != len(data):
                        raise OSError("short write of frontend worker module table")
            except FileExistsError:
                if _read_module_table(manifest, self.table_digest) != self.table:
                    raise FrontendWorkerContractError("conflicting frontend worker module table")
            self.table_path = path
        return self.table_digest


def write_worker_manifest(
    path: str,
    result_path: str,
    ir_dir: str,
    exports_path: str,
    ast_dir: str,
    src_paths,
    module_names,
    assigned_indices,
    *,
    entry_module: str,
    sibling_inits,
    ir_scaffold_mode: str,
    verbose: bool,
    job_kind: str = "codegen",
    checkpoint_root: str = "",
    checkpoint_build_digest: str = "",
    checkpoint_graph_digest: str = "",
    checkpoint_skip_indices=(),
    standalone: bool = False,
    _batch=None,
) -> None:
    if checkpoint_root:
        _validate_checkpoint_manifest(
            checkpoint_root,
            checkpoint_build_digest,
            checkpoint_graph_digest,
            assigned_indices,
            checkpoint_skip_indices,
            len(module_names),
            job_kind,
        )
    table = (_module_table(src_paths, module_names, sibling_inits) if _batch is None
             else _batch.module_table(src_paths, module_names, sibling_inits))
    version = WORKER_MANIFEST_V5 if checkpoint_root else WORKER_MANIFEST_V4
    if _batch is not None and not standalone and not checkpoint_root and len(table) >= _SHARED_TABLE_MIN_CHARS:
        version = WORKER_MANIFEST_V6
        table = _batch.publish_table(path) + "\n"
    with open(path, "w", encoding="utf-8") as stream:
        stream.write(version + "\n")
        stream.write(result_path + "\n")
        stream.write(ir_dir + "\n")
        stream.write(exports_path + "\n")
        stream.write(job_kind + "\n")
        stream.write(ast_dir + "\n")
        stream.write(entry_module + "\n")
        stream.write(ir_scaffold_mode + "\n")
        stream.write("1\n" if verbose else "0\n")
        stream.write(table)
        stream.write(str(len(assigned_indices)) + "\n")
        for index in assigned_indices:
            stream.write(str(index) + "\n")
        if checkpoint_root:
            stream.write(checkpoint_root + "\n")
            stream.write(checkpoint_build_digest + "\n")
            stream.write(checkpoint_graph_digest + "\n")
            stream.write(str(len(checkpoint_skip_indices)) + "\n")
            for index in checkpoint_skip_indices:
                stream.write(str(index) + "\n")


def _validate_checkpoint_manifest(
    root, build_digest, graph_digest, assigned_indices, skip_indices,
    module_count, job_kind,
) -> None:
    if (
        job_kind != "codegen"
        or not os.path.isabs(root)
        or "\n" in root
        or "\r" in root
    ):
        raise FrontendWorkerContractError("invalid Stage1 checkpoint worker root")
    for digest in (build_digest, graph_digest):
        if len(digest) != 64 or any(
            char not in "0123456789abcdef" for char in digest
        ):
            raise FrontendWorkerContractError("invalid Stage1 checkpoint identity")
    seen = set()
    for index in assigned_indices:
        if type(index) is not int or index < 0 or index >= module_count or index in seen:
            raise FrontendWorkerContractError("invalid Stage1 checkpoint assignment")
        seen.add(index)
    if not seen:
        raise FrontendWorkerContractError("empty Stage1 checkpoint assignment")
    skipped = set()
    for index in skip_indices:
        if type(index) is not int or index not in seen or index in skipped:
            raise FrontendWorkerContractError("invalid Stage1 checkpoint skip mask")
        skipped.add(index)


def _read_module_table(manifest, digest):
    import hashlib

    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise FrontendWorkerContractError("invalid frontend worker module table digest")
    path = _module_table_path(manifest, digest)
    if os.path.islink(path) or not os.path.isfile(path):
        raise FrontendWorkerContractError("missing frontend worker module table")
    with open(path, "rb") as stream:
        data = stream.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise FrontendWorkerContractError("frontend worker module table digest mismatch")
    return data.decode("utf-8")


def _worker_manifest_text(path):
    """Expand a private v6 reference before parsing or reusing any v4 fields."""
    with open(path, "r", encoding="utf-8") as stream:
        text = stream.read()
    if not text.startswith(WORKER_MANIFEST_V6 + "\n"):
        return text
    fields = text.split("\n", 10)
    if len(fields) != 11:
        raise FrontendWorkerContractError("truncated frontend worker module table reference")
    table = _read_module_table(path, fields[9])
    return WORKER_MANIFEST_V4 + "\n" + "\n".join(fields[1:9]) + "\n" + table + fields[10]


def read_worker_manifest(path: str):
    return _parse_worker_manifest(_worker_manifest_text(path).splitlines())


class _AdmissionManifests:
    """A pool-private reader for repeated singleton v4 inputs.

    Only the result path and final ordinal may differ. Read every file,
    compare the entire intervening text and keep hashing each original
    file. A different table goes through the normal parser and reinstalls
    its symbol mapping. No partially verified table survives a failure.
    """

    def __init__(self):
        self.table = ""
        self.manifest = None

    def read(self, path):
        text = _worker_manifest_text(path)
        header = WORKER_MANIFEST_V4 + "\n"
        start = len(header)
        if text.startswith(header) and text.endswith("\n"):
            end = text.find("\n", start)
            if end >= start:
                result = text[start:end]
                if self.table and text.startswith(self.table, end):
                    index = text[end + len(self.table):-1]
                    if (index.isascii() and index.isdigit() and len(index) <= 18
                            and result.splitlines() == [result]):
                        current = dict(self.manifest)
                        current["result_path"] = result
                        current["assigned_indices"] = [int(index)]
                        return current
        self.table = ""
        self.manifest = None
        current = _parse_worker_manifest(text.splitlines())
        indices = current["assigned_indices"]
        if len(indices) == 1:
            first = header + current["result_path"]
            last = str(indices[0]) + "\n"
            if text.startswith(first + "\n") and text.endswith("\n1\n" + last):
                self.table = text[len(first):-len(last)]
                self.manifest = current
        return current


def _parse_worker_manifest(lines):
    position = 0
    if not lines or lines[0] not in (
        WORKER_MANIFEST_V1,
        WORKER_MANIFEST_V2,
        WORKER_MANIFEST_V3,
        WORKER_MANIFEST_V4,
        WORKER_MANIFEST_V5,
    ):
        raise FrontendWorkerContractError(
            "invalid frontend codegen worker manifest"
        )
    version = lines[position]
    position += 1
    try:
        result_path = lines[position]
        position += 1
        ir_dir = lines[position]
        position += 1
        exports_path = ""
        if version == WORKER_MANIFEST_V2:
            exports_path = lines[position]
            position += 1
        job_kind = "codegen"
        ast_dir = ""
        if version == WORKER_MANIFEST_V3:
            exports_path = lines[position]
            position += 1
            job_kind = lines[position]
            position += 1
        if version in (WORKER_MANIFEST_V4, WORKER_MANIFEST_V5):
            exports_path = lines[position]
            position += 1
            job_kind = lines[position]
            position += 1
            ast_dir = lines[position]
            position += 1
        entry_module = lines[position]
        position += 1
        ir_scaffold_mode = lines[position]
        position += 1
        verbose = lines[position] == "1"
        position += 1
        sibling_count = int(lines[position])
        position += 1
        sibling_inits = []
        index = 0
        while index < sibling_count:
            sibling_inits.append(lines[position])
            position += 1
            index += 1
        module_count = int(lines[position])
        position += 1
        src_paths = []
        module_names = []
        index = 0
        while index < module_count:
            parts = lines[position].split("\t", 2)
            if len(parts) != 3:
                raise FrontendWorkerContractError(
                    "invalid frontend worker module entry"
                )
            if version == WORKER_MANIFEST_V5 and parts[0] != str(index):
                raise FrontendWorkerContractError("invalid Stage1 checkpoint module ordinal")
            src_paths.append(parts[2])
            module_names.append(parts[1])
            position += 1
            index += 1
        assigned_count = int(lines[position])
        position += 1
        assigned_indices = []
        index = 0
        while index < assigned_count:
            assigned_indices.append(int(lines[position]))
            position += 1
            index += 1
        checkpoint_root = ""
        checkpoint_build_digest = ""
        checkpoint_graph_digest = ""
        checkpoint_skip_indices = []
        if version == WORKER_MANIFEST_V5:
            checkpoint_root = lines[position]
            checkpoint_build_digest = lines[position + 1]
            checkpoint_graph_digest = lines[position + 2]
            position += 3
            skip_count = int(lines[position])
            position += 1
            if skip_count < 0:
                raise ValueError("negative checkpoint skip count")
            index = 0
            while index < skip_count:
                checkpoint_skip_indices.append(int(lines[position]))
                position += 1
                index += 1
            _validate_checkpoint_manifest(
                checkpoint_root,
                checkpoint_build_digest,
                checkpoint_graph_digest,
                assigned_indices,
                checkpoint_skip_indices,
                len(module_names),
                job_kind,
            )
    except (IndexError, ValueError) as exc:
        raise FrontendWorkerContractError(
            "truncated or malformed frontend codegen worker manifest"
        ) from exc
    if position != len(lines):
        raise FrontendWorkerContractError(
            "frontend codegen worker manifest has trailing records"
        )
    set_program_modules(module_names)
    result = {
        "result_path": result_path,
        "ir_dir": ir_dir,
        "exports_path": exports_path,
        "ast_dir": ast_dir,
        "job_kind": job_kind,
        "entry_module": entry_module,
        "ir_scaffold_mode": ir_scaffold_mode,
        "verbose": verbose,
        "sibling_inits": tuple(sibling_inits),
        "src_paths": src_paths,
        "module_names": module_names,
        "assigned_indices": assigned_indices,
        "checkpoint_root": checkpoint_root,
        "checkpoint_build_digest": checkpoint_build_digest,
        "checkpoint_graph_digest": checkpoint_graph_digest,
        "checkpoint_skip_indices": checkpoint_skip_indices,
    }
    return result


def write_worker_error(result_path: str, message: str) -> None:
    safe = str(message).replace("\t", " ").replace("\n", " ").replace("\r", " ")
    with open(result_path, "w", encoding="utf-8") as stream:
        stream.write("ERR\t" + safe + "\n")


#: How the report of a worker starts when something is wrong with the source.
SOURCE_ERROR = "LiftError: "


def read_worker_error(result_path: str) -> str:
    """Read only a complete, bounded failure record from an owned result.

    A failed process may leave no result, a partial write, or completed OK
    rows. None is a diagnostic. Invalid artifacts must not replace the
    coordinator's original worker-failure exception with a reader error.
    """
    try:
        with open(result_path, "rb") as stream:
            data = stream.read(WORKER_ERROR_MAX_BYTES + 1)
        if len(data) > WORKER_ERROR_MAX_BYTES:
            return ""
        text = data.decode("utf-8")
    except (OSError, UnicodeError):
        return ""
    if not text.startswith("ERR\t") or not text.endswith("\n"):
        return ""
    # Host text writers translate LF to CRLF on Windows. Remove exactly one
    # complete wire terminator; embedded CR/control characters remain invalid.
    if text.endswith("\r\n"):
        message = text[4:-2]
    else:
        message = text[4:-1]
    has_content = False
    for char in message:
        codepoint = ord(char)
        # Match the full wire line/control rejection set explicitly. Native
        # splitlines only handles CR/LF, so it cannot own this validation.
        if (
            codepoint < 32 or codepoint == 127
            or codepoint == 0x85 or codepoint == 0x2028 or codepoint == 0x2029
        ):
            return ""
        # These are the remaining CPython Unicode whitespace codepoints
        # after the controls above are rejected. Owned strip is ASCII-only.
        # Track content without trimming or skipping later invalid characters.
        if not (
            codepoint == 0x20 or codepoint == 0xA0 or codepoint == 0x1680
            or (codepoint >= 0x2000 and codepoint <= 0x200A)
            or codepoint == 0x202F or codepoint == 0x205F or codepoint == 0x3000
        ):
            has_content = True
    if not has_content:
        return ""
    return message


def read_worker_ir(ir_path: str, module_name: str) -> str:
    with open(ir_path, "r", encoding="utf-8") as stream:
        ir_text = stream.read()
    if len(ir_text) == 0:
        raise FrontendWorkerContractError(
            "frontend codegen worker produced empty LLVM IR for module "
            + module_name
        )
    return ir_text


def safe_exception_text(exc) -> str:
    try:
        text = str(exc)
    except Exception:
        text = ""
    if text is None:
        return ""
    return text


def shell_quote_arg(text: str) -> str:
    text = str(text)
    if text == "":
        return "''"
    safe = True
    index = 0
    while index < len(text):
        char = text[index]
        ok = (
            ("a" <= char <= "z")
            or ("A" <= char <= "Z")
            or ("0" <= char <= "9")
            or char in "/._-+=:,@%"
        )
        if not ok:
            safe = False
            break
        index += 1
    if safe:
        return text
    output = "'"
    index = 0
    while index < len(text):
        char = text[index]
        if char == "'":
            output += "'\"'\"'"
        else:
            output += char
        index += 1
    return output + "'"


def run_worker_commands(commands, max_parallel=None, stage2_checkpoint=None, finished=None) -> None:
    commands = list(commands)
    if not commands:
        return
    if max_parallel is None:
        max_parallel = len(commands)
    try:
        max_parallel = int(max_parallel)
    except (TypeError, ValueError):
        max_parallel = 1
    if max_parallel < 1:
        max_parallel = 1
    if max_parallel > len(commands):
        max_parallel = len(commands)

    from pcc.frontends.python.worker_process_pool import (
        run_resource_worker_processes, run_worker_processes,
    )

    budget = worker_tree_budget_bytes(os.environ.get(WORKER_TREE_BUDGET_ENV, ""))
    if budget > 0:
        tasks = resource_tasks_for_commands(commands)
        if tasks is not None:
            trace_path = str(tasks[0]["report_path"]) + ".admission.tsv"
            if stage2_checkpoint is None:
                run_resource_worker_processes(
                    commands, tasks, max_parallel, budget, trace_path=trace_path,
                )
            else:
                run_resource_worker_processes(
                    commands, tasks, max_parallel, budget, trace_path=trace_path,
                    stage2_checkpoint=stage2_checkpoint,
                )
            return
    if stage2_checkpoint is not None:
        raise FrontendWorkerContractError("Stage2 checkpoint requires resource-admitted workers")
    run_worker_processes(commands, max_parallel, finished)


def run_weighted_worker_commands(commands, reservations, max_parallel,
                                 undeclared_budget_bytes) -> None:
    """Run ordered commands, admitting each by its reserved peak bytes.

    A declared worker tree budget pays for the resident coordinator first;
    the caller's undeclared budget applies otherwise.  The pool starts the
    first pending command that fits, so callers order heaviest first.
    """
    commands = list(commands)
    if not commands:
        return
    try:
        width = int(max_parallel)
    except (TypeError, ValueError):
        width = 1
    width = max(1, min(width, len(commands)))
    from pcc.frontends.python import worker_process_pool

    budget = worker_tree_budget_bytes(os.environ.get(WORKER_TREE_BUDGET_ENV, ""))
    if budget > 0:
        available = compiled_native_worker_budget(budget, WORKER_COORDINATOR_RESERVE_BYTES)
    else:
        available = int(undeclared_budget_bytes)
    worker_process_pool.run_weighted_worker_processes(
        commands, list(reservations), width, available,
    )


def _artifact_size(path: str) -> int:
    with open(path, "rb") as stream:
        stream.seek(0, 2)
        return int(stream.tell())


def native_backend_emit_broker_enabled() -> bool:
    """Only the owned native compiler under a process-tree guard."""
    return (
        sys.implementation.name == "pcc"
        and worker_tree_budget_bytes(os.environ.get(WORKER_TREE_BUDGET_ENV, "")) > 0
        and bool(os.environ.get("PCC_WORKER_TREE_STATE_PATH", ""))
        # A resource-owned child may carry its parent's live shared-pool
        # lease. Do not recursively acquire that lease while the owner waits.
        and not os.environ.get("PCC_WORKER_RESOURCE_REPORT", "")
        and bool(own_worker_prefixes())
    )


def _native_backend_emit_tasks(commands, own_prefixes):
    """Describe private, one-item, sub-threshold owned PCO emit workers."""
    from pcc.frontends.python.pipeline_stage1_checkpoint import file_sha256
    import shlex

    flag = "--pcc-self-backend-emit-batch-worker"
    version = "pcc.self_backend.emit_batch.v1"
    tasks = []
    paths = set()
    oversized_count = 0
    for command in commands:
        argv = shlex.split(command)
        if len(argv) < 3 or argv[-2] != flag:
            raise FrontendWorkerContractError("mixed native emit inventory")
        path = argv[-1]
        if argv not in [prefix + [flag, path] for prefix in own_prefixes]:
            raise FrontendWorkerContractError("native emit worker owner mismatch")
        with open(path, "r", encoding="utf-8") as stream:
            lines = stream.read().splitlines()
        if len(lines) != 5 or lines[0] != version:
            raise FrontendWorkerContractError("native emit requires one manifest item")
        ir_path, result_path, obj_path, cc = lines[1:]
        directory = os.path.dirname(path)
        basename = os.path.basename(path)
        if basename.startswith("self_backend_emit_oversized_"):
            oversized_count += 1
        elif not any(basename.startswith("self_backend_emit_" + lane + "_")
                     for lane in ("small", "medium", "huge")):
            raise FrontendWorkerContractError("native emit manifest lane is unknown")
        if (not os.path.isabs(path) or cc or not obj_path.endswith(".pco")
                or not all(os.path.dirname(item) == directory
                           for item in (ir_path, result_path, obj_path))
                or len({path, ir_path, result_path, obj_path}) != 4
                or any(item in paths for item in (path, ir_path, result_path, obj_path))):
            raise FrontendWorkerContractError("native emit manifest is not private owned PCO")
        paths.update((path, ir_path, result_path, obj_path))
        size = _artifact_size(ir_path)
        tasks.append({
            "class": directory + "|" + " ".join(argv[:-2]) + "|native-backend-emit|"
                     + str(_ONE_COLLECTOR),
            "inputs": [size],
            "estimate_bytes": 0,
            "report_path": path + ".rss",
            "observation_owner": directory,
            "diagnostic_phase": "backend-emit",
            "diagnostic_modules": [os.path.basename(ir_path)],
            "diagnostic_indices": [],
            "restartable": True,
            "source_identity": file_sha256(path) + "|" + file_sha256(ir_path),
        })
    # The oversized lane retains its existing separate admission policy.
    if oversized_count:
        if oversized_count != len(tasks):
            raise FrontendWorkerContractError("mixed native emit size lanes")
        return None
    if tasks:
        largest = max(range(len(tasks)), key=lambda index: tasks[index]["inputs"][0])
        tasks[largest]["calibrate_before_peers"] = True
    return tasks


def resource_tasks_for_commands(commands):
    """Describe the actual worker inputs without changing their export view.

    Source, AST and export sizes are demand features, not RSS bytes. The
    compiler's own worker commands, CPython or native pcc, get a soft empirical
    prior, separate from explicit reservations. Unknown owners retain exclusive
    measured calibration.
    """
    import shlex
    from pcc.frontends.python.pipeline_stage1_checkpoint import file_sha256
    from pcc.frontends.python.worker_process_pool import _command_spec

    worker_arg = "--pcc-python-multi-codegen-worker"
    own_prefixes = own_worker_prefixes()
    guarded_direct = (
        sys.implementation.name == "cpython" and sys.platform == "darwin"
        and bool(os.environ.get("PCC_WORKER_TREE_STATE_PATH"))
        and bool(os.environ.get("PCC_WORKER_TREE_RECOVERY"))
        and 0 < worker_tree_budget_bytes(os.environ.get("PCC_WORKER_TREE_BUDGET_BYTES", "")) <= 1024 ** 3
        and os.environ.get("PCC_DIRECT_INDEXED_KERNEL_CAPTURE") == "1"
        and os.environ.get("PCC_DIRECT_INDEXED_KERNEL_EMIT") == "1"
        and os.environ.get("PCC_DIRECT_INDEXED_NATIVE_OBJECT", "1") == "1"
        and os.environ.get("PCC_HOST_INDEXED_PROCESS_SPLIT", "").strip().lower() not in _TRUE_VALUES
        and not os.environ.get("PCC_DIRECT_INDEXED_SIDECAR")
        and not os.environ.get("PCC_DIRECT_INDEXED_KERNEL_VALIDATE")
        and not os.environ.get("PCC_TEXT_INDEXED_KERNEL_EMIT")
    )
    if native_backend_emit_broker_enabled():
        emit_arg = "--pcc-self-backend-emit-batch-worker"
        if any(emit_arg in shlex.split(command) for command in commands):
            return _native_backend_emit_tasks(commands, own_prefixes)
    tasks = []
    input_hashes = {}
    read_manifest = read_worker_manifest
    if sys.implementation.name == "pcc" and len(commands) > 1:
        read_manifest = _AdmissionManifests().read
    for command in commands:
        argv = shlex.split(command)
        if worker_arg not in argv:
            return None
        position = argv.index(worker_arg)
        if position < 1 or argv.count(worker_arg) != 1 or len(argv) != position + 2:
            raise FrontendWorkerContractError("frontend worker requires one manifest argument")
        path = argv[position + 1]
        manifest = read_manifest(path)
        indices = manifest["assigned_indices"]
        source_sizes = [_artifact_size(manifest["src_paths"][index]) for index in indices]
        ast_sizes = []
        ast_dir = str(manifest.get("ast_dir", "") or "")
        if manifest["job_kind"] != "export" and ast_dir:
            ast_sizes = [_artifact_size(os.path.join(ast_dir, "module_" + str(index) + ".json"))
                         for index in indices]
        exports_path = str(manifest.get("exports_path", "") or "")
        export_bytes = _artifact_size(exports_path) if exports_path else 0
        identity_paths = [path] + [manifest["src_paths"][index] for index in indices]
        if manifest["job_kind"] != "export" and ast_dir:
            identity_paths.extend(os.path.join(ast_dir, "module_" + str(index) + ".json") for index in indices)
        if exports_path:
            identity_paths.append(exports_path)
        identities = []
        for input_path in identity_paths:
            if input_path not in input_hashes:
                input_hashes[input_path] = file_sha256(input_path)
            identities.append(input_hashes[input_path])
        # The command prefix identifies the execution owner, including a
        # selected native compiler; the private manifest directory isolates
        # samples from another compile with different source/options.
        owner = " ".join(argv[:position])
        execution_class = (
            os.path.dirname(path) + "|" + owner + "|" + manifest["job_kind"]
            + "|" + ("module-indexed" if len(indices) == 1 else "full-graph")
            + "|" + str(_ONE_COLLECTOR)
            + "|" + str(os.environ.get("PCC_PYTHON_IR_PASSES", ""))
            + "|" + str(os.environ.get("PCC_DIRECT_INDEXED_SIDECAR", ""))
            + "|" + str(os.environ.get("PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND", ""))
        )
        tasks.append({
            "class": execution_class,
            "inputs": [sum(source_sizes), max(source_sizes, default=0),
                       sum(ast_sizes), max(ast_sizes, default=0), export_bytes, len(indices)],
            "estimate_bytes": 0,
            "report_path": path + ".rss",
            "observation_owner": os.path.dirname(path),
            "diagnostic_phase": manifest["job_kind"],
            "diagnostic_modules": [manifest["module_names"][index] for index in indices],
            "diagnostic_indices": list(indices),
            "restartable": True,
            "source_identity": "|".join(identities),
        })
        # Match the exact prefix this compiler spawns for its own workers. A
        # wrapper, custom command, other executable or different interpreter
        # cannot inherit these peak assumptions just because its manifest has
        # the same size.
        if (_command_spec(command)[0] in [prefix + [worker_arg, path] for prefix in own_prefixes]
                and manifest["job_kind"] in ("export", "summary", "codegen")):
            tasks[-1]["startup_prior_model"] = "host-" + manifest["job_kind"] + "-v1"
            if manifest["job_kind"] == "codegen" and len(indices) > 1:
                tasks[-1]["class"] += "|host-codegen-batch:" + str(len(indices))
            elif manifest["job_kind"] == "codegen" and exports_path:
                # A worker for one module, CPython or native pcc. Native
                # Stage2 at 002aeff9d (766 workers, 48 MB exports): v1 held
                # 2960 MB on average against 290 MB peaks; this model's
                # worst padded peak was 1.24x, absorbed by completed samples.
                # The peaks of v2 are those of CPython workers.
                tasks[-1]["startup_prior_model"] = (
                    "host-codegen-module-v2" if sys.implementation.name == "cpython"
                    else "host-codegen-module-v1"
                )
                if (guarded_direct and ast_dir and 0 < source_sizes[0] <= 128 * 1024
                        and 0 < ast_sizes[0] <= 1024 ** 2 and 1024 ** 2 < export_bytes <= 4 * 1024 ** 2):
                    tasks[-1]["startup_prior_model"] = "host-direct-module-v1"
                    tasks[-1]["class"] += "|host-direct-module-v1"
    return tasks
