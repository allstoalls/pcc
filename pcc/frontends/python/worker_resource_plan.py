"""Byte reservations shared by host and native compiler worker schedulers.

A reservation is an estimate, never an RSS limit. The enclosing process-tree
watchdog remains the enforcement owner. Recognized host tasks have empirical
size priors; unsupported execution classes still calibrate exclusively. Completed
tasks supply measured envelopes for later, no-larger inputs in the same class. Estimates may rise while a worker is alive, but never
fall until that process and its descendants have retired.
"""

import os
import time


TREE_STATE_ENV = "PCC_WORKER_TREE_STATE_PATH"
TREE_RECOVERY_ENV = "PCC_WORKER_TREE_RECOVERY"
TREE_ADMISSION_STATE_ENV = "PCC_WORKER_POOL_ADMISSION_STATE"
# v1 timestamps use the same-machine CPython monotonic clock (Python >=3.13):
# Darwin mach_absolute_time / CLOCK_UPTIME_RAW, Linux CLOCK_MONOTONIC, and
# Windows QueryPerformanceCounter. The native platform clock must share both
# its epoch and suspend behavior. Wall time and process-relative clocks are
# not compatible; not_before is in this same domain. State is run-local.
TREE_STATE_SCHEMA = "pcc.worker-tree-rss.v1"
RESOURCE_REPORT_ENV = "PCC_WORKER_RESOURCE_REPORT"
RESOURCE_TOKEN_ENV = "PCC_WORKER_RESOURCE_TOKEN"
RESOURCE_REPORT_SCHEMA = "pcc.worker-resource.v2"
RSS_HEADROOM_BYTES = 134217728
# Existing 64 MiB base with the existing 5/4 margin and RSS headroom.
_INDEXED_BACKEND_FIXED_BYTES = 218103808
STATE_MAX_AGE_SECONDS = 2.0


class WorkerMemoryError(ValueError):
    pass


def tree_recovery_bounds(raw: str):
    """Validate the sampler's retry schedule and original monotonic deadline.

    A retry can wait for a new sample. It cannot change the maximum sample
    age or authorize a worker launch against a rejected observation.
    """
    try:
        fields = raw.split("\t")
        if len(fields) != 4 or fields[0] != "pcc.worker-tree-recovery.v1":
            raise ValueError("invalid recovery envelope")
        timeouts = []
        for value in fields[1].split(","):
            seconds = float(value)
            if not 0.0 < seconds < float("inf"):
                raise ValueError("invalid retry schedule")
            timeouts.append(seconds)
        allowance, deadline = float(fields[2]), float(fields[3])
        if not (0.0 < allowance < float("inf") and 0.0 < deadline < float("inf")):
            raise ValueError("invalid recovery bounds")
        if allowance != sum(timeouts):
            raise ValueError("recovery allowance differs from retry schedule")
        return allowance, deadline
    except (TypeError, ValueError, OverflowError) as exc:
        raise WorkerMemoryError("invalid worker tree recovery policy") from exc


def acquire_shared_pool_slot(tree_path: str, tree_budget: int):
    """Coordinate independent pools inside one explicitly selected guard.

    The state-path binding is run-local: an unrelated or deliberately nested
    measurement has its own state and does not inherit this scheduling lease.
    The outer watchdog still accounts all descendants and enforces the same
    memory/deadline. No memory forecast or freshness check is bypassed.
    """
    if not tree_path or os.environ.get(TREE_ADMISSION_STATE_ENV, "") != tree_path:
        return None
    if not os.path.isabs(tree_path):
        raise WorkerMemoryError("shared pool admission requires the absolute guard state path")
    raw_budget = os.environ.get("PCC_WORKER_TREE_BUDGET_BYTES", "")
    raw_recovery = os.environ.get(TREE_RECOVERY_ENV, "")
    try:
        if int(raw_budget) != tree_budget:
            raise ValueError("shared pool guard identity differs")
        _, deadline = tree_recovery_bounds(raw_recovery)
    except (TypeError, ValueError, OverflowError) as exc:
        raise WorkerMemoryError("invalid shared pool guard budget/deadline") from exc
    if time.monotonic() >= deadline:
        raise WorkerMemoryError("shared pool admission exhausted original guard deadline")
    # Never lock the sampled state inode: the guard atomically replaces it.
    # Never unlink this sibling rendezvous file while contenders may use it.
    stream = open(tree_path + ".pool-admission.lock", "a+b")
    try:
        if os.name == "nt":
            stream.seek(0)
            if stream.read(1) == b"":
                stream.write(b"0")
                stream.flush()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                raise WorkerMemoryError("shared pool admission exhausted original guard deadline")
            try:
                if os.name == "nt":
                    import msvcrt

                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return stream
            except (BlockingIOError, InterruptedError):
                pass
            except PermissionError:
                # Windows' nonblocking file-region lock reports a competing
                # owner as access denied. Opening/other POSIX errors still
                # fail; contention can only wait until the original deadline.
                if os.name != "nt":
                    raise
            time.sleep(min(0.02, remaining))
    except BaseException:
        stream.close()
        raise


def is_indexed_backend_prior_model(model) -> bool:
    """Backend priors sized from a sealed PIDX handoff (v1 bytes, v2/v3 shape)."""
    return (model == "host-indexed-backend-v1" or model == "host-indexed-backend-v2"
            or model == "host-indexed-backend-v3" or model == "host-indexed-backend-v4")


def peak_reservation(peak_bytes: int) -> int:
    if peak_bytes <= 0:
        raise WorkerMemoryError("worker peak RSS is unavailable")
    # The margin is the existing measured-worker calibration contract.
    return (int(peak_bytes) * 5 + 3) // 4 + RSS_HEADROOM_BYTES


def input_envelope_covers(observed_inputs, pending_inputs) -> bool:
    if len(observed_inputs) != len(pending_inputs):
        return False
    for before, after in zip(observed_inputs, pending_inputs):
        if before < after or after < 0:
            return False
    return True



def task_startup_prior_bytes(task) -> int:
    """Return a soft host forecast, never an explicit or measured lower bound.

    The coefficients use completed cc5 samples; 137 completions are held out.
    They are not upper bounds: both runs censor their largest unfinished work.
    Export bytes were constant within each sampled reader, so their multiplier
    is a provisional scaling assumption. pcc's own native workers share these
    models: in the compiled prior-gate graph their padded peaks reached 0.70
    (export), 0.60 (summary) and 1.08 (codegen) of the forecast, an excess the
    completed-sample scale below absorbs.
    Live growth, the tree watchdog and bounded exclusive retries remain owners
    of memory safety. Completed modeled samples can only raise this forecast's
    scale; unsupported workers retain the legacy absolute-envelope maximum.
    """
    model = str(task.get("startup_prior_model", "") or "")
    if not model:
        return 0
    mib = 1024 * 1024
    if is_indexed_backend_prior_model(model):
        if not task.get("input_ready", False):
            return 0
        packed_bytes = task.get("prior_input_bytes", 0)
        if type(packed_bytes) is not int or packed_bytes <= 0:
            raise WorkerMemoryError("indexed worker prior needs verified packed bytes")
        if model == "host-indexed-backend-v1":
            return peak_reservation(64 * mib + 7 * packed_bytes)
        # v2 reads the sealed kernel shape: [header bytes, functions,
        # globals] then (total, largest-function) entry counts per 8-byte
        # arena. Emission state is per function, so the largest function
        # drives the peak: the module holding pcc's 2,000-line call
        # dispatcher outgrew the v1 forecast's margin by up to 1.47x, and the
        # completed-sample scale then raised every other backend by that
        # factor. Of 5,052 macOS CI backend completions (48 runs), 28
        # exceeded v1; none exceed v2, whose worst padded peak is 1.27x.
        shape = task["inputs"]
        if (len(shape) < 5 or len(shape) % 2 == 0
                or any(type(value) is not int or value < 0 for value in shape)):
            raise WorkerMemoryError("indexed worker prior needs the sealed kernel shape")
        if model == "host-indexed-backend-v4":
            # Experimental Darwin CPython shape model. Separate retained wire
            # metadata, total scalar arenas and the largest function instead
            # of scaling the entire v2 projection by one exceptional ratio.
            # Fit #661-663 completed peaks with upward-rounded 10% coefficient
            # margin; independent #673/#674 held-out completions were covered.
            variable = 78 * shape[0] + 123 * sum(shape[3::2]) + 119 * sum(shape[4::2])
            return peak_reservation(64 * mib + variable)
        variable = 40 * sum(shape[3::2]) + 48 * sum(shape[4::2])
        if model == "host-indexed-backend-v3":
            # CPython Darwin split backends: #661 max variable-only ratio
            # 5.81; round up to six. Both #662/#663 held-out runs covered
            # all 632 padded completion peaks. This is a soft forecast.
            variable *= 6
        return peak_reservation(64 * mib + variable)
    if model == "input-cost-v1":
        # The task's declared [fixed, per input MB] cost, charged on the size
        # of its one input once that input exists. Keep this forecast
        # separate from explicit minimums. Without a model, completed
        # samples used the covering envelope, which charged the largest
        # completed input's padded peak to every smaller one. Native Stage2
        # PCO at 002aeff9d: the 100 MB sidecar's 2.44 GB to each later
        # sidecar (median 14x its own peak), three workers in an 11 GB
        # budget. The cost covered all 523 completed padded peaks within
        # 1.07x; completed samples scale the rest.
        if not task.get("input_ready", False):
            return 0
        cost = task.get("input_cost", [])
        inputs = task["inputs"]
        if (type(cost) is not list or len(cost) != 2 or len(inputs) != 1
                or type(cost[0]) is not int or type(cost[1]) is not int
                or type(inputs[0]) is not int
                or cost[0] < 0 or cost[1] < 0 or inputs[0] < 0):
            raise WorkerMemoryError("input-cost prior needs one measured input and a [fixed, per-MB] cost")
        return cost[0] + inputs[0] * cost[1] // 1000000
    inputs = task["inputs"]
    if len(inputs) != 6 or any(type(value) is not int or value < 0 for value in inputs):
        raise WorkerMemoryError("host worker prior needs nonnegative source/AST/export bytes")
    source_bytes, ast_bytes, export_bytes = inputs[0], inputs[2], inputs[4]
    if model == "host-export-v1":
        working_bytes = 160 * mib + 160 * source_bytes
    elif model == "host-summary-v1":
        working_bytes = 192 * mib + 5 * (ast_bytes + export_bytes)
    elif model == "host-direct-module-v1":
        # In a cold 77-module Darwin linker build the 256 MiB intercept
        # serialized even 70 MiB workers. With an 80 MiB intercept and
        # the existing export charge, the largest measured residual was
        # 404 bytes per source + AST byte. Keep the full 5/4 margin,
        # per-worker headroom and upward-only completed-sample adjustment.
        if (inputs[5] != 1 or source_bytes != inputs[1] or ast_bytes != inputs[3]
                or not 0 < source_bytes <= 128 * 1024 or not 0 < ast_bytes <= mib
                or not mib < export_bytes <= 4 * mib):
            raise WorkerMemoryError("direct module prior outside measured input envelope")
        working_bytes = 80 * mib + 448 * (source_bytes + ast_bytes) + 4 * export_bytes
    elif model == "host-codegen-module-v1":
        # One module on a CPython or native pcc worker. Its export view is the root's
        # dependency closure, not the whole graph that v1 charges at 43 B
        # per export byte. A macOS Stage1 (445 completed workers, 30.7 MB
        # exports file, which every worker then decoded in full): peaks
        # 0.28-2.3 GB against v1 reservations of 2.1-6.9 GB, so 3-4
        # workers ran where 6 fit. Source bytes do not bound every peak:
        # pcc.frontends.python.py_ast (10 KB) reached 1.68 times its padded
        # forecast, and completed samples raise the scale as for v1.
        # Replaying that run's admission with its durations, the codegen
        # phase takes 1506 s under this model and 1823 s under v1.
        if inputs[5] != 1:
            raise WorkerMemoryError("module codegen prior needs exactly one module")
        working_bytes = 256 * mib + 256 * (source_bytes + ast_bytes) + 4 * export_bytes
    elif model == "host-codegen-module-v2":
        # The same worker on CPython, once it read only the rows of its
        # exports file that its module needs. 67 modules of a macOS Stage1
        # (936 modules, 59 MB exports), its largest among them: peaks 75-526
        # MiB, 209 MB on average, where v1 reserved 780 MB for a small
        # module and one or two workers ran under a 2.6 GB cap. The worst
        # padded peak was 1.18 times this forecast. Replaying that build's
        # codegen queue takes 946 s in place of 1757 s under that cap, and
        # 550 s in place of 845 s with 4 GB for six workers.
        if inputs[5] != 1:
            raise WorkerMemoryError("module codegen prior needs exactly one module")
        working_bytes = 160 * mib + 144 * (source_bytes + ast_bytes)
    elif model == "host-codegen-v1":
        if inputs[5] > 1:
            # Bounded host batches reserve the SUM of singleton forecasts.
            # Keep every member's fixed/export cost and margin; do not assume
            # that shared imports or sequential cleanup reduce peak demand.
            # 224 * 5 is divisible by 4, so the sum is exact for integer bytes.
            return (inputs[5] * peak_reservation(128 * mib + 43 * export_bytes)
                    + 280 * (source_bytes + ast_bytes))
        working_bytes = 128 * mib + 224 * (source_bytes + ast_bytes) + 43 * export_bytes
    elif model == "host-indexed-frontend-v1":
        working_bytes = 128 * mib + 80 * (source_bytes + ast_bytes) + 11 * export_bytes
    elif model == "host-indexed-frontend-v2":
        # Experimental Darwin CPython module reader. A larger fixed and
        # source/AST term keeps rare large frontends covered without charging
        # eleven copies of the shared export bytes to every small module.
        working_bytes = 224 * mib + 180 * (source_bytes + ast_bytes) + 3 * export_bytes
    else:
        raise WorkerMemoryError("unknown worker startup prior model: " + model)
    return peak_reservation(working_bytes)


def completed_task_observation(task, peak):
    """Bind a verified completion to its original model, never a live sample."""
    sample = (task["class"], list(task["inputs"]), peak)
    model = str(task.get("startup_prior_model", "") or "")
    if not model:
        return sample
    prior = task_startup_prior_bytes(task)
    if prior <= 0:
        raise WorkerMemoryError("completed modeled worker has no startup prior")
    return sample + ((model, prior),)


def estimated_task_bytes(task, observations) -> int:
    """Return a soft estimate or zero for an uncalibrated task.

    Samples are local to this invocation and execution class. They cannot be
    reused across machines, compilers, collectors, options, or export readers.
    Modeled samples raise the entire size predictor by the greatest measured
    padded-peak/original-prior ratio. A large task's absolute peak is not copied
    to every smaller task. This remains extrapolation, not an RSS upper bound.
    Legacy three-field samples retain their old covering-envelope maximum.
    """
    prior = task_startup_prior_bytes(task)
    model = str(task.get("startup_prior_model", "") or "")
    estimate = max(0, int(task["estimate_bytes"]), prior)
    incomplete_peak = int(task.get("incomplete_peak_bytes", 0))
    if incomplete_peak > 0:
        # A cancelled attempt establishes only a lower bound. It must never
        # become a completed-task sample that authorizes concurrent retries.
        estimate = max(estimate, peak_reservation(incomplete_peak))
    for sample in observations:
        if len(sample) not in (3, 4):
            raise WorkerMemoryError("worker observation shape differs")
        key, inputs, peak = sample[:3]
        if key != task["class"]:
            continue
        if model and len(sample) == 4:
            fitted = sample[3]
            if (type(fitted) is not tuple or len(fitted) != 2
                    or fitted[0] != model or type(fitted[1]) is not int
                    or fitted[1] <= 0):
                raise WorkerMemoryError("worker observation prior binding differs")
            # Arbitrary-precision integer ceil avoids float precision loss,
            # division by zero, and fixed-width intermediate overflow.
            if model == "host-indexed-backend-v3" or model == "host-indexed-backend-v4":
                if fitted[1] < _INDEXED_BACKEND_FIXED_BYTES:
                    raise WorkerMemoryError("worker observation prior binding differs")
                padded = peak_reservation(peak)
                if prior == 0:
                    scaled = 0
                elif fitted[1] == _INDEXED_BACKEND_FIXED_BYTES:
                    # Zero-variable observations cannot define a variable slope.
                    # An excess uses the conservative original whole ratio.
                    scaled = (prior * padded + fitted[1] - 1) // fitted[1]
                else:
                    variable_prior = prior - _INDEXED_BACKEND_FIXED_BYTES
                    variable_fit = fitted[1] - _INDEXED_BACKEND_FIXED_BYTES
                    variable_peak = max(0, padded - _INDEXED_BACKEND_FIXED_BYTES)
                    scaled = _INDEXED_BACKEND_FIXED_BYTES + (variable_prior * variable_peak + variable_fit - 1) // variable_fit
            else:
                scaled = (prior * peak_reservation(peak) + fitted[1] - 1) // fitted[1]
            estimate = max(estimate, scaled)
        elif input_envelope_covers(inputs, task["inputs"]):
            estimate = max(estimate, peak_reservation(peak))
    return estimate


def _modeled_observation_ratio(observations, execution_class, model):
    """Fold a plain modeled snapshot, or defer all validation to the reader.

    This is only an acceleration hint for one sort or callback-free fit scan.
    Never reject here: legacy envelopes, malformed rows and non-builtin objects
    retain the original estimator's lazy validation and exception ordering.
    Only immutable class/model/peak/prior fields participate in the ratio;
    modeled observations do not read their mutable input-envelope list.
    """
    if type(observations) is not list and type(observations) is not tuple:
        return None
    numerator = 0
    denominator = 1
    for sample in observations:
        if type(sample) is not tuple or len(sample) not in (3, 4):
            return None
        if type(sample[0]) is not str:
            return None
        if sample[0] != execution_class:
            continue
        if len(sample) != 4:
            return None
        fitted = sample[3]
        peak = sample[2]
        if (type(fitted) is not tuple or len(fitted) != 2
                or type(fitted[0]) is not str or fitted[0] != model
                or type(fitted[1]) is not int or fitted[1] <= 0
                or type(peak) is not int or peak <= 0):
            return None
        padded = peak_reservation(peak)
        fit = fitted[1]
        if model == "host-indexed-backend-v3" or model == "host-indexed-backend-v4":
            if fit < _INDEXED_BACKEND_FIXED_BYTES:
                return None
            if fit == _INDEXED_BACKEND_FIXED_BYTES:
                if padded > fit:
                    return None  # Whole-ratio fallback cannot share this fold.
                continue
            fit -= _INDEXED_BACKEND_FIXED_BYTES
            padded = max(0, padded - _INDEXED_BACKEND_FIXED_BYTES)
        if padded * denominator > numerator * fit:
            numerator = padded
            denominator = fit
    return numerator, denominator


def _choose_task_estimate(task, observations, ratio_cache) -> int:
    """Keep exact whole-prior forecasts without rescanning modeled history."""
    if type(task) is not dict:
        ratio_cache.clear()
        return estimated_task_bytes(task, observations)
    model = task.get("startup_prior_model", "")
    execution_class = task.get("class")
    if (type(model) is not str or not model
            or type(execution_class) is not str):
        ratio_cache.clear()
        return estimated_task_bytes(task, observations)
    inputs = task.get("inputs")
    if ((type(inputs) is not list and type(inputs) is not tuple)
            or any(type(value) is not int for value in inputs)
            or type(task.get("estimate_bytes")) is not int
            or type(task.get("incomplete_peak_bytes", 0)) is not int
            or type(task.get("input_ready", False)) is not bool
            or type(task.get("prior_input_bytes", 0)) is not int):
        # Custom conversions/iterators may mutate history while being read.
        # Do not let that compatibility path leave a cached ratio behind.
        ratio_cache.clear()
        return estimated_task_bytes(task, observations)
    key = execution_class, model
    if key not in ratio_cache:
        ratio_cache[key] = _modeled_observation_ratio(
            observations, execution_class, model,
        )
    ratio = ratio_cache[key]
    if ratio is None:
        ratio_cache.clear()
        return estimated_task_bytes(task, observations)
    prior = task_startup_prior_bytes(task)
    estimate = max(0, int(task["estimate_bytes"]), prior)
    incomplete_peak = int(task.get("incomplete_peak_bytes", 0))
    if incomplete_peak > 0:
        estimate = max(estimate, peak_reservation(incomplete_peak))
    # ceil is monotone, so max(ceil(P * each ratio)) equals this one ceil.
    # Keep arbitrary-precision cross products and the existing raw/fixed floors.
    numerator, denominator = ratio
    if (model == "host-indexed-backend-v3" or model == "host-indexed-backend-v4") and prior > 0:
        return max(estimate, _INDEXED_BACKEND_FIXED_BYTES + ((prior - _INDEXED_BACKEND_FIXED_BYTES) * numerator + denominator - 1) // denominator)
    return max(estimate, (prior * numerator + denominator - 1) // denominator)



def _sort_modeled_tasks(pending, tasks, observations):
    """Share modeled ratios only while computing this sort's integer keys.

    After the sort, guards and selection re-read the original observations.
    Custom sequence/index callbacks retain the uncached sorting path too.
    """
    if ((type(pending) is not list and type(pending) is not tuple)
            or (type(tasks) is not list and type(tasks) is not tuple)
            or any(type(index) is not int for index in pending)):
        return sorted(pending, key=lambda index: (
            -estimated_task_bytes(tasks[index], observations), index,
        ))
    ratio_cache = {}
    return sorted(pending, key=lambda index: (
        -_choose_task_estimate(tasks[index], observations, ratio_cache), index,
    ))


def _foldable_fit_estimate(task, observations, ratio_cache):
    """Return a callback-free estimate, or leave the original call untouched.

    Unlike the sort helper, this probe never invokes an unsupported fallback.
    The caller must deoptimize its whole remaining scan before a callback can
    replace tasks/indices/history or retain custom comparison state.
    """
    if type(task) is not dict or any(type(key) is not str for key in task):
        return None
    model = task.get("startup_prior_model", "")
    execution_class = task.get("class")
    inputs = task.get("inputs")
    if (type(model) is not str or not model
            or type(execution_class) is not str
            or (type(inputs) is not list and type(inputs) is not tuple)
            or any(type(value) is not int for value in inputs)
            or type(task.get("estimate_bytes")) is not int
            or type(task.get("incomplete_peak_bytes", 0)) is not int
            or type(task.get("input_ready", False)) is not bool
            or type(task.get("prior_input_bytes", 0)) is not int):
        return None
    key = execution_class, model
    if key not in ratio_cache:
        ratio = _modeled_observation_ratio(observations, execution_class, model)
        if ratio is None:
            return None
        ratio_cache[key] = ratio
    return _choose_task_estimate(task, observations, ratio_cache)


def minimum_task_bytes(task) -> int:
    """Retain explicit reservations and this task's observed lower bound.

    Completed peaks borrowed from other inputs and their safety margins are
    forecasts. They cannot prove that this unmeasured task exceeds the budget.
    An incomplete same-task peak is actual evidence and remains a floor.
    """
    return max(0, int(task["estimate_bytes"]),
               int(task.get("incomplete_peak_bytes", 0)))


def available_worker_bytes(tree_budget: int, owner_rss: int,
                           outside_owner_rss: int = 0) -> int:
    if tree_budget <= 0 or owner_rss <= 0 or outside_owner_rss < 0:
        raise WorkerMemoryError("positive tree budget and measured owner RSS are required")
    reserve = int(owner_rss) + int(outside_owner_rss) + RSS_HEADROOM_BYTES
    available = int(tree_budget) - reserve
    if available <= 0:
        raise WorkerMemoryError(
            "worker memory budget cannot admit one task: budget=" + str(tree_budget)
            + " owner=" + str(owner_rss) + " other_processes=" + str(outside_owner_rss)
            + " headroom=" + str(RSS_HEADROOM_BYTES)
            + " owner_reservation_bytes=" + str(reserve)
            + "; task demand is not yet known"
        )
    return available


def require_task_fits(task_index: int, demand: int, available: int,
                      tree_budget: int) -> None:
    if demand <= 0:
        raise WorkerMemoryError("worker byte reservation must be positive")
    if demand > available:
        raise WorkerMemoryError(
            "worker memory budget cannot admit task=" + str(task_index)
            + " worker_reservation_bytes=" + str(demand)
            + " available_worker_bytes=" + str(available)
            + " estimated_minimum_budget_bytes=" + str(tree_budget - available + demand)
            + " budget=" + str(tree_budget)
            + "; this reservation is not a guaranteed full-task peak"
        )


def _sparse_native_cover_order(tasks, pending, bands) -> bool:
    """Recognize cold cohorts with no measured-peer parallelism to preserve.

    This only selects an order. Full completed-sample coverage, byte admission,
    growth handling and exclusive retries remain the scheduler's responsibility.
    A large completed peak can still overcharge small inputs; this is not a
    bound on memory or an elapsed-time guarantee.
    """
    frontier = []
    cohorts = {}
    for index in pending:
        task = tasks[index]
        if (task["estimate_bytes"] != 0
                or task.get("incomplete_peak_bytes", 0) != 0
                or task.get("retry_calibration", False)
                or task.get("calibrate_before_peers", False)
                or any(type(value) is not int for value in task["inputs"])):
            return False
        # Descending total input size means a later input cannot strictly
        # cover an earlier one. Scan the whole inventory, retaining at most
        # two incomparable witnesses, with exact six-component coverage.
        if not any(input_envelope_covers(tasks[peer]["inputs"], task["inputs"])
                   for peer in frontier):
            frontier.append(index)
            if len(frontier) > 2:
                return False
        cohorts.setdefault(bands[index], []).append(index)
    if len(frontier) >= len(tasks):
        return False
    for cohort in cohorts.values():
        # Source and AST are the only variable components in this already
        # validated singleton class. Sorting source first lets the largest
        # preceding AST witness any earlier cover in O(n log n), not O(n^2).
        cohort.sort(key=lambda index: (
            -tasks[index]["inputs"][0], -tasks[index]["inputs"][2], index,
        ))
        best = -1
        covered = 0
        for position, index in enumerate(cohort):
            inputs = tasks[index]["inputs"]
            earlier = best >= 0 and input_envelope_covers(tasks[best]["inputs"], inputs)
            # Equal vectors cover each other: both tasks count, not just the
            # later tie. A later unequal vector cannot cover this input.
            later = position + 1 < len(cohort) and input_envelope_covers(
                tasks[cohort[position + 1]]["inputs"], inputs,
            )
            if earlier or later:
                covered += 1
                if covered > 1:
                    return False
            if best < 0 or inputs[2] > tasks[best]["inputs"][2]:
                best = index
    return True


def resource_task_order(tasks, guarded_calibration: bool = False,
                        native_cold_cover: bool = False):
    """Schedule modeled host work largest-first; retain legacy native cohorts.

    Source/AST bytes vary per singleton; full-export bytes and module count
    do not. Split each power-of-two size band at its arithmetic midpoint,
    limiting a cohort to a size ratio below 1.5 instead of 2. The largest
    input in each half-band calibrates first, with the existing componentwise
    coverage and maximum-peak estimator unchanged. Task indices never move.
    Other phases, mixed classes and dependency-bearing tasks keep their old
    priority and readiness rules. native_cold_cover is set only by a native
    caller with no completed observation in this execution class.
    """
    pending = sorted(range(len(tasks)), key=lambda index: (
        -sum(tasks[index]["inputs"]), index,
    ))
    if not tasks:
        return pending, []
    if any(task.get("startup_prior_model", "") for task in tasks):
        # Host priors replace the small-cohort drain. Indices and dependency
        # edges stay intact; lazy backend inputs are re-ranked when ready.
        return sorted(pending, key=lambda index: (
            -task_startup_prior_bytes(tasks[index]),
            -sum(tasks[index]["inputs"]), index,
        )), []
    execution_class = tasks[0]["class"]
    bands = []
    for task in tasks:
        inputs = task["inputs"]
        if (task.get("diagnostic_phase", "") != "codegen"
                or task["class"] != execution_class
                or len(task.get("diagnostic_indices", [])) != 1
                or len(inputs) != 6 or inputs[5] != 1
                or inputs[0] != inputs[1] or inputs[2] != inputs[3]
                or inputs[4] != tasks[0]["inputs"][4]
                or any(value < 0 for value in inputs)
                or task.get("depends_on", -1) >= 0
                or task.get("input_path", "")):
            return pending, []
        size = inputs[0] + inputs[2]
        size_total = size
        band = 0
        upper = 1
        while size > 0:
            size //= 2
            upper *= 2
            band += 1
        if size == 0 and size_total > 0:
            # [2**k, 2**(k+1)) splits at 3*2**(k-1). Keep the
            # original quotient loop and skip this split if it ends in NaN.
            band = 2 * band + (1 if 4 * size_total >= 3 * upper else 0)
        bands.append(band)
    # A singleton-only inventory has no within-band peers to amortize its
    # calibration: smallest-first would calibrate every input exclusively.
    # If one input covers every other input under the existing estimator,
    # calibrate it first and let that same-run completed observation admit
    # peers. No live/incomplete sample or foreign invocation is reused.
    # Only the guarded path permits oversized borrowed forecasts to calibrate
    # exclusively against current RSS instead of rejecting an otherwise-fit
    # task. Unguarded inventories retain their original ordering.
    # Repeated bands keep the small-first policy that avoids charging a large
    # module's peak to the many small modules of a bootstrap build.
    if guarded_calibration and len(tasks) > 1 and len(set(bands)) == len(tasks):
        largest = pending[0]
        if all(input_envelope_covers(tasks[largest]["inputs"], task["inputs"])
               for task in tasks):
            return pending, []
    # Sparse repeated cohorts can otherwise require almost every input to
    # calibrate alone. Do not disturb dense cohorts with two known peers,
    # warm invocations, explicit reservations, or the established host path.
    if (guarded_calibration and native_cold_cover
            and len(set(bands)) < len(tasks)
            and _sparse_native_cover_order(tasks, pending, bands)):
        return pending, []
    pending = sorted(pending, key=lambda index: (
        bands[index], -sum(tasks[index]["inputs"]), index,
    ))
    return pending, bands


def ready_resource_cohort(ready, pending, active_indices, bands):
    """Drain the smallest unfinished cohort, including its live workers."""
    if not bands:
        return ready
    current = min(bands[index] for index in pending + active_indices)
    return [index for index in ready if bands[index] == current]


def validate_handoff_slots(tasks):
    """Opt-in slots pair one unchained FE with its own sealed-handoff BE.

    Legacy tasks without slot metadata keep their dependency semantics.
    Reject malformed pairs before starting any child, rather than leaking
    capacity or letting an unrelated completion release another FE's slot.
    """
    members = {}
    for index, task in enumerate(tasks):
        if "handoff_slot" not in task:
            continue
        slot = task["handoff_slot"]
        if type(slot) is not int or slot < 0 or slot >= len(tasks):
            raise WorkerMemoryError("invalid resource handoff slot owner")
        members.setdefault(slot, []).append(index)
    for slot, pair in members.items():
        if (len(pair) != 2 or slot not in pair
                or tasks[slot].get("depends_on", -1) != -1
                or tasks[slot].get("handoff_request", "")):
            raise WorkerMemoryError("invalid resource handoff slot pair")
        backend = pair[1] if pair[0] == slot else pair[0]
        dependency = tasks[backend].get("depends_on", -1)
        if (type(dependency) is not int or dependency != slot
                or not tasks[backend].get("handoff_request", "")):
            raise WorkerMemoryError("invalid resource handoff slot release")


def indexed_adaptive_prior_bytes(model: str, inputs: list[int]) -> int:
    """Recent measured indexed-worker shape forecast, not an RSS bound.

    Fit #686/#689 completed peaks with nonnegative size coefficients and
    upward-rounded 10% coefficient margin; #691 is an independent held-out
    inventory. The older #682 backend has counterexamples, so this forecast
    is never used solely because the model was requested. The common live
    scheduler first requires two current completed covering observations.
    """
    if type(model) is not str or type(inputs) is not list or any(type(v) is not int or v < 0 for v in inputs):
        return 0
    mib = 1024 * 1024
    if model == "host-indexed-frontend-v1":
        if len(inputs) != 6 or inputs[0] != inputs[1] or inputs[2] != inputs[3] or inputs[5] != 1:
            return 0
        return peak_reservation(141 * mib + 194 * (inputs[0] + inputs[2]) + 6 * inputs[4])
    if model == "host-indexed-backend-v4":
        if len(inputs) != 47:
            return 0
        return peak_reservation(71 * mib + 15 * inputs[0] + 82 * sum(inputs[3::2]) + 137 * sum(inputs[4::2]))
    return 0


def _indexed_cover_digest(value):
    return type(value) is str and len(value) == 64 and all(char in "0123456789abcdef" for char in value)


class ReadyWorkerHeads:
    """Avoid re-sorting a fresh pool of ordinary tasks for every launch.

    For a class with one whole-prior model and no hard floors, demand is
    max(p, ceil(p * r)) where r is common to the class. This is strictly
    increasing for integer p, including when r exceeds one. The largest
    prior, breaking ties by task index, stays first as workers retire.
    """

    def __init__(self):
        self.heaps = {}
        self.ratios = {}
        self.ready = set()
        self.following = {}
        self.incoming = []

    @classmethod
    def create(cls, tasks, observations):
        # Only the pool owns these plain records until it cancels a task.
        # Calibrations, hard reservations, legacy observations and indexed
        # handoffs retain the general scheduler.
        if type(tasks) is not list or type(observations) is not list or observations:
            return None
        queue = cls()
        models = {}
        for index, task in enumerate(tasks):
            if type(task) is not dict or any(type(key) is not str for key in task):
                return None
            model = task.get("startup_prior_model")
            owner = task.get("class")
            if (type(model) is not str or type(owner) is not str or not owner
                    or task.get("restartable") is not True
                    or type(task.get("estimate_bytes")) is not int or task["estimate_bytes"] != 0
                    or "retry_calibration" in task or "incomplete_peak_bytes" in task
                    or "handoff_slot" in task or "handoff_request" in task
                    or "calibrate_before_peers" in task or "prior_input_bytes" in task
                    or type(task.get("inputs")) is not list
                    or any(type(n) is not int or n < 0 for n in task["inputs"])):
                return None
            if model == "input-cost-v1":
                parent = task.get("depends_on")
                cost = task.get("input_cost")
                if (type(parent) is not int or not 0 <= parent < index
                        or task["inputs"] != [0]
                        or type(cost) is not list or len(cost) != 2
                        or any(type(n) is not int or n < 0 for n in cost) or cost[0] <= 0
                        or task.get("input_ready") is not False
                        or type(task.get("input_path")) is not str or not task["input_path"]):
                    return None
                queue.following.setdefault(parent, []).append(index)
            elif (model in ("host-codegen-module-v1", "host-export-v1", "host-summary-v1")
                    and len(task["inputs"]) == 6
                    and "depends_on" not in task and "input_path" not in task and "input_ready" not in task):
                queue.ready.add(index)
                queue.heaps.setdefault(owner, []).append((-task_startup_prior_bytes(task), index))
            else:
                return None
            if models.setdefault(owner, model) != model:
                return None
        import heapq

        for heap in queue.heaps.values():
            heapq.heapify(heap)
        return queue

    def completed(self, index, observation):
        owner, _, peak, fitted = observation
        key = owner, fitted[0]
        numerator, denominator = self.ratios.get(key, (0, 1))
        padded = peak_reservation(peak)
        if padded * denominator > numerator * fitted[1]:
            self.ratios[key] = padded, fitted[1]
        if index in self.following:
            self.incoming.extend(self.following.pop(index))

    def fitting_head(self, tasks, remaining):
        """Return the normal largest-first choice or defer to the full scan."""
        import heapq

        for index in self.incoming:
            task = tasks[index]
            heap = self.heaps.setdefault(task["class"], [])
            heapq.heappush(heap, (-task_startup_prior_bytes(task), index))
            self.ready.add(index)
        self.incoming = []
        best = -1
        largest = 0
        for heap in self.heaps.values():
            while heap and heap[0][1] not in self.ready:
                heapq.heappop(heap)
            if heap:
                index = heap[0][1]
                demand = _choose_task_estimate(tasks[index], (), self.ratios)
                if demand > largest or demand == largest and index < best:
                    best, largest = index, demand
        if best >= 0 and largest <= remaining:
            return best, largest, False
        return None


class CompletedDeferredPriorCover:
    """Narrow native forecasts only after two covering retirements per phase.

    Native sidecars have one size coordinate. The second largest verified
    input therefore answers every coverage query without a scan of history.
    Keep the original observations and costs for retries and other pools.
    """

    def __init__(self, tasks, first):
        self.tasks = tasks
        self.first = first
        self.largest = 0
        self.second = 0
        self.completed = set()
        self.valid = True
        self.frontend_inputs = []
        self.frontend_witnesses = []
        self.frontend_peak = 0

    def _bind_frontends(self, specs, observations, executable):
        # Bound this projection to small singleton jobs sharing one verified
        # export view. Larger graphs can still calibrate the separate PCO lane.
        if self.first > 64:
            return
        owner = self.tasks[0].get("class", "")
        if not owner or any(row[0] == owner for row in observations):
            return
        shapes = []
        manifests = set()
        export_hash = ""
        for index in range(self.first):
            task = self.tasks[index]
            argv = specs[index][0]
            shape = task.get("inputs", [])
            hashes = task.get("source_identity", "").split("|")
            if (task.get("class") != owner or task.get("startup_prior_model") != "host-codegen-module-v1"
                    or task.get("diagnostic_phase") != "codegen" or task.get("restartable") is not True
                    or len(argv) != 3 or argv[0] != executable or argv[1] != "--pcc-python-multi-codegen-worker"
                    or argv[2] in manifests or task.get("report_path") != argv[2] + ".rss"
                    or len(hashes) != 4 or not all(_indexed_cover_digest(h) for h in hashes)
                    or (index and hashes[3] != export_hash) or len(shape) != 6
                    or not 0 < shape[0] == shape[1] <= 65536 or not 0 < shape[2] == shape[3] <= 524288
                    or not 0 < shape[4] <= 1048576 or shape[5] != 1):
                return
            export_hash = hashes[3]
            manifests.add(argv[2])
            shapes.append(list(shape))
        self.frontend_inputs = shapes

    @classmethod
    def create(cls, tasks, specs, observations, executable):
        if (not executable or len(tasks) < 6 or len(tasks) % 2
                or len(specs) != len(tasks)):
            return None
        first = len(tasks) // 2
        owner = tasks[first].get("class", "")
        if not owner.endswith("|native-pco|0") or any(row[0] == owner for row in observations):
            return None
        paths = set()
        for index in range(first, len(tasks)):
            task = tasks[index]
            path = task.get("input_path", "")
            if (task.get("class") != owner or task.get("startup_prior_model") != "input-cost-v1"
                    or task.get("depends_on") != index - first or task.get("input_ready") is not False
                    or task.get("restartable") is not True or task.get("retry_calibration", False)
                    or task.get("incomplete_peak_bytes", 0) or task.get("estimate_bytes", 0)
                    or not path.endswith(".direct.pidx") or path in paths
                    or owner != os.path.dirname(path) + "|native-pco|0"
                    or task.get("report_path") != path + ".pco-rss"
                    or specs[index][0] != [executable, "--pcc-self-backend-indexed-emit-worker",
                                           path, path[:-5] + ".pco", "PCO"]):
                return None
            paths.add(path)
        cover = cls(tasks, first)
        cover._bind_frontends(specs, observations, executable)
        return cover

    def _forecast(self, size):
        # Three 785-module Darwin inventories: after padding each observed
        # peak by 25% + 128 MiB, the largest residual at 12 MiB/MB was
        # 249 MiB. Round up both terms. Older compilers exceed this line,
        # so any excess revokes the adjustment for the entire invocation.
        return 256 * 1048576 + size * (13 * 1048576) // 1000000

    def record(self, index, task, peak):
        if not self.valid or (index < self.first and not self.frontend_inputs):
            return
        if (index in self.completed or task is not self.tasks[index]
                or task.get("incomplete_peak_bytes", 0) or task.get("retry_calibration", False)):
            self.valid = False
            return
        self.completed.add(index)
        if index < self.first:
            if task["inputs"] != self.frontend_inputs[index]:
                self.valid = False
                return
            # The first two completions define a rectangle of covered
            # source/AST sizes. Keep the larger padded high-water mark.
            if len(self.frontend_witnesses) < 2:
                self.frontend_witnesses.append(self.frontend_inputs[index])
                self.frontend_peak = max(self.frontend_peak, peak_reservation(peak))
            elif peak_reservation(peak) > self.frontend_peak:
                self.frontend_inputs = []
            return
        size = task["inputs"][0]
        if (not task.get("input_ready") or not _indexed_cover_digest(task.get("source_identity"))
                or not 0 < size <= 100000000 or peak_reservation(peak) > self._forecast(size)):
            self.valid = False
            return
        self.second = max(self.second, min(self.largest, size))
        self.largest = max(self.largest, size)

    def overrides(self, pending, tasks):
        result = {}
        if not self.valid or tasks is not self.tasks:
            return result
        if self.frontend_inputs and len(self.frontend_witnesses) == 2:
            for index in pending:
                if index < self.first and index not in self.completed:
                    shape = self.frontend_inputs[index]
                    if (shape == tasks[index]["inputs"] and not tasks[index].get("incomplete_peak_bytes", 0)
                            and all(input_envelope_covers(peer, shape) for peer in self.frontend_witnesses)):
                        result[index] = self.frontend_peak
        if self.second:
            for index in pending:
                if index >= self.first and index not in self.completed:
                    task = tasks[index]
                    size = task["inputs"][0]
                    if (0 < size <= self.second and task.get("input_ready")
                            and task.get("source_identity") and not task.get("incomplete_peak_bytes", 0)
                            and not task.get("retry_calibration", False)):
                        result[index] = self._forecast(size)
        return result


class CompletedIndexedPriorCover:
    """One invocation-local ledger of actual verified completed handoffs.

    The original calibrated scheduler owns every launch. A lower soft
    forecast is authorized only for a sealed ready task with two distinct
    same-class complete input envelopes. Every original cap, headroom,
    explicit floor and bounded live-growth cancellation remains in force.
    Neither external/preexisting observations nor incomplete/live RSS can
    authorize a lower reservation. An observed candidate excess disables the
    exact class for the rest of this invocation; any retry revokes the owner.
    """

    def __init__(self, tasks):
        self.tasks = tasks
        self.valid = True
        self.signatures = {}
        self.cursors = {}
        self.completed = set()
        self.records = {}
        self.bad = set()

    @classmethod
    def create(cls, tasks, observations):
        if (type(tasks) is not list or not 4 <= len(tasks) <= 4096 or len(tasks) % 2
                or type(observations) is not list):
            return None
        frontend_classes = set()
        backend_classes = set()
        for index in range(len(tasks)):
            task = tasks[index]
            if (type(task) is not dict or any(type(key) is not str for key in task)
                    or task.get("adaptive_indexed_prior") is not True
                    or type(task.get("class")) is not str
                    or type(task.get("startup_prior_model")) is not str
                    or type(task.get("diagnostic_phase")) is not str
                    or task.get("restartable") is not True
                    or type(task.get("estimate_bytes")) is not int or task["estimate_bytes"] != 0
                    or task.get("retry_calibration", False)
                    or task.get("incomplete_peak_bytes", 0) != 0):
                return None
            if index % 2 == 0:
                if (task.get("diagnostic_phase") != "indexed-frontend"
                        or task.get("startup_prior_model") != "host-indexed-frontend-v1"
                        or task.get("handoff_slot") != index or task.get("depends_on") != -1
                        or task.get("handoff_request", "")):
                    return None
                frontend_classes.add(task["class"])
            else:
                if (task.get("diagnostic_phase") != "indexed-backend"
                        or task.get("startup_prior_model") != "host-indexed-backend-v4"
                        or task.get("handoff_slot") != index - 1 or task.get("depends_on") != index - 1
                        or not task.get("handoff_request", "")
                        or task.get("input_ready") is not False):
                    return None
                backend_classes.add(task["class"])
        # The new downward permission cannot borrow prior samples, even from
        # the same textual execution owner. Keep the ordinary upward history.
        for sample in observations:
            if type(sample) is not tuple or len(sample) not in (3, 4) or type(sample[0]) is not str:
                return None
            if sample[0] in frontend_classes or any(sample[0].startswith(key + "|indexed-handoff|") for key in backend_classes):
                return None
        cover = cls(tasks)
        sources = set()
        for index in range(0, len(tasks), 2):
            task = tasks[index]
            signature = cover._signature(index, task)
            if signature is None or signature[3] in sources:
                return None
            sources.add(signature[3])
            backend = tasks[index + 1]
            if (type(backend.get("handoff_request")) is not str
                    or backend.get("handoff_source_identity") != task["source_identity"]):
                return None
        return cover

    def _signature(self, index, task):
        if (not self.valid or type(index) is not int or not 0 <= index < len(self.tasks)
                or self.tasks[index] is not task or type(task) is not dict
                or task.get("adaptive_indexed_prior") is not True
                or task.get("retry_calibration", False) or task.get("incomplete_peak_bytes", 0) != 0
                or type(task.get("class")) is not str or type(task.get("source_identity")) is not str
                or type(task.get("estimate_bytes")) is not int or task["estimate_bytes"] != 0):
            return None
        model = task.get("startup_prior_model", "")
        inputs = task.get("inputs")
        forecast = indexed_adaptive_prior_bytes(model, inputs)
        if not forecast:
            return None
        if index % 2 == 0:
            if (task.get("diagnostic_phase") != "indexed-frontend"
                    or model != "host-indexed-frontend-v1"
                    or task.get("handoff_slot") != index or task.get("depends_on") != -1):
                return None
            source = task["source_identity"].split("|")
            if len(source) != 4 or any(not _indexed_cover_digest(value) for value in source):
                return None
            seal = ""
        else:
            if (task.get("diagnostic_phase") != "indexed-backend"
                    or model != "host-indexed-backend-v4" or task.get("input_ready") is not True
                    or task.get("handoff_slot") != index - 1 or task.get("depends_on") != index - 1
                    or task.get("handoff_source_identity") != self.tasks[index - 1].get("source_identity")
                    or type(task.get("prior_input_bytes")) is not int or task["prior_input_bytes"] <= 0
                    or not _indexed_cover_digest(task["source_identity"])):
                return None
            seal = task.get("handoff_seal_sha256", "")
            if not _indexed_cover_digest(seal) or "|indexed-handoff|" not in task["class"]:
                return None
        signature = (task["class"], model, tuple(inputs), task["source_identity"], seal, forecast)
        before = self.signatures.get(index)
        if before is not None and before != signature:
            return None
        self.signatures[index] = signature
        return signature

    def record(self, index, task, peak):
        # Only the process pool's fresh PID/token-bound successful retire path
        # invokes this method. Repeated identities cannot count twice.
        if not self.valid:
            return
        signature = self._signature(index, task)
        if signature is None or index in self.completed or type(peak) is not int or peak <= 0:
            self.valid = False
            return
        self.completed.add(index)
        execution_class, _model, inputs, _source, _seal, forecast = signature
        if peak_reservation(peak) > forecast:
            self.bad.add(execution_class)
            return
        self.records.setdefault(execution_class, []).append(inputs)

    def overrides(self, ready, tasks):
        if not self.valid or tasks is not self.tasks or type(ready) is not list:
            return {}
        result = {}
        for index in ready:
            if type(index) is not int or not 0 <= index < len(tasks):
                self.valid = False
                return {}
            signature = self._signature(index, tasks[index])
            if signature is None or index in self.completed:
                self.valid = False
                return {}
            execution_class, _model, inputs, _source, _seal, forecast = signature
            if execution_class in self.bad:
                continue
            records = self.records.get(execution_class, [])
            cursor, covered = self.cursors.get(index, (0, 0))
            # Each ready task examines each new completed envelope only
            # once; after two witnesses it need not scan history again.
            while covered < 2 and cursor < len(records):
                if input_envelope_covers(records[cursor], inputs):
                    covered += 1
                cursor += 1
            self.cursors[index] = (cursor, covered)
            if covered >= 2:
                result[index] = forecast
        return result


def choose_task(pending, tasks, observations, active_reservations,
                width: int, available: int, guarded_calibration: bool = False,
                _indexed_cover: CompletedIndexedPriorCover | CompletedDeferredPriorCover | None = None):
    """Pick a fitting task or reserve idle capacity for a calibration.

    Modeled host tasks use empirical byte priors, refreshed for each ready
    input. Unsupported shapes retain exclusive calibration; its measured peak
    can admit later workers whose full input envelope it covers.
    A cancelled attempt needs the same exclusive space for its bounded retry;
    stop admitting peers until the active workers have drained. Preserve any
    known minimum above that space so the caller refuses before launching.
    """
    if len(active_reservations) >= width:
        return -1, 0, False
    for index in pending:
        if tasks[index].get("retry_calibration", False):
            if active_reservations:
                return -1, 0, False
            return index, max(available, estimated_task_bytes(tasks[index], observations)), True
    covered_demands = None
    if guarded_calibration and (type(_indexed_cover) is CompletedIndexedPriorCover
                                or type(_indexed_cover) is CompletedDeferredPriorCover):
        overrides = _indexed_cover.overrides(pending, tasks)
        if overrides:
            # One common decision path: lower only the proven soft forecast;
            # never lower explicit reservations or an incomplete task floor.
            covered_demands = {}
            ratio_cache = {}
            for index in pending:
                demand = _choose_task_estimate(tasks[index], observations, ratio_cache)
                if index in overrides:
                    demand = max(minimum_task_bytes(tasks[index]), min(demand, overrides[index]))
                covered_demands[index] = demand
    if any(tasks[index].get("startup_prior_model", "") for index in pending):
        # Re-evaluate after dependency/input preparation and after every live
        # observation. Select the largest fitting ready forecast, not a stale
        # initial ordering with zero-sized backend placeholders.
        if covered_demands is None:
            pending = _sort_modeled_tasks(pending, tasks, observations)
        else:
            pending = sorted(pending, key=lambda index: (-covered_demands[index], index))
        if pending and guarded_calibration and available > 0 and tasks[pending[0]].get("startup_prior_model", ""):
            index = pending[0]
            head = (estimated_task_bytes(tasks[index], observations) if covered_demands is None
                    else covered_demands[index])
            if head > available:
                if active_reservations:
                    return -1, 0, False
                return index, head, True
    # Split dependency heads must not wait behind an indefinitely refilled
    # known-work lane. Only ready, explicitly marked, genuinely unknown tasks
    # participate; retry calibration above keeps its original priority.
    calibration = -1
    for index in pending:
        if (tasks[index].get("calibrate_before_peers", False)
                and estimated_task_bytes(tasks[index], observations) == 0
                and (calibration < 0 or index < calibration)):
            calibration = index
    if calibration >= 0:
        if active_reservations or available <= 0:
            return -1, 0, False
        return calibration, available, True
    remaining = available - sum(active_reservations)
    # Calibration hooks and reservation arithmetic may mutate observations.
    # Start a separate snapshot only after both have completed. Keep custom
    # sequences, indices and comparison controls on the original lazy path.
    fit_ratio_cache = None
    if ((type(tasks) is list or type(tasks) is tuple)
            and (type(pending) is list or type(pending) is tuple)
            and all(type(index) is int for index in pending)
            and type(remaining) is int and type(available) is int
            and type(guarded_calibration) is bool):
        fit_ratio_cache = {}
    unknown = -1
    forecast_only = -1
    for index in pending:
        if type(index) is not int:
            fit_ratio_cache = None
        demand = None
        if covered_demands is not None:
            demand = covered_demands[index]
        elif fit_ratio_cache is not None:
            demand = _foldable_fit_estimate(tasks[index], observations, fit_ratio_cache)
        if demand is None:
            # Deoptimize permanently before any fallback callback. Retain the
            # original expression and temporary lifetime, not a task alias.
            fit_ratio_cache = None
            demand = estimated_task_bytes(tasks[index], observations)
        if demand == 0:
            if unknown < 0:
                unknown = index
        elif demand <= remaining:
            return index, demand, False
        elif (guarded_calibration and demand > available and forecast_only < 0
              and minimum_task_bytes(tasks[index]) <= available):
            forecast_only = index
    if not active_reservations and unknown >= 0 and available > 0:
        return unknown, available, True
    if not active_reservations and forecast_only >= 0 and available > 0:
        # Keep the complete forecast visible while reserving the entire idle
        # lane. Fresh guard accounting must supervise this calibration.
        return forecast_only, estimated_task_bytes(tasks[forecast_only], observations), True
    return -1, 0, False


def _open_worker_resource(path: str):
    # The adjacent local binding and simple implementation guard are also the
    # native dependency scanner's boundary. Keep the Win32 adapter host-only.
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if execution_runtime.platform == "win32":
            from pcc.frontends.python.worker_resource_host_windows import (
                open_worker_resource,
            )
            return open_worker_resource(path)
    return open(path, "r", encoding="utf-8")


def worker_resource_diagnostics(path):
    """Explicit synthetic-fixture journal; never enabled by an environment key."""
    return {"path": path, "records": 0, "bytes": 0, "incomplete": ""}


def _diagnostic_integer(value):
    return type(value) is int and -9223372036854775808 <= value <= 9223372036854775807


def _diagnostic_text(value, limit):
    return type(value) is str and len(value) <= limit


def _diagnostic_payload_fits(event, payload):
    # Check exact builtin types and lengths BEFORE repr/encode. This journal
    # is deliberately limited to the small synthetic fixture protocol, not
    # arbitrary production task inputs or user-defined representation methods.
    if type(event) is not str or type(payload) is not tuple:
        return False
    if event == "published":
        return (len(payload) in (4, 5) and _diagnostic_text(payload[0], 384)
                and all(_diagnostic_integer(value) for value in payload[1:]))
    if event == "accepted":
        return (len(payload) == 6 and _diagnostic_integer(payload[0])
                and _diagnostic_text(payload[1], 64) and _diagnostic_text(payload[2], 32)
                and _diagnostic_integer(payload[3]) and _diagnostic_integer(payload[4])
                and _diagnostic_text(payload[5], 384))
    if event != "observation" or len(payload) != 4:
        return False
    if (not _diagnostic_integer(payload[0]) or not _diagnostic_integer(payload[1])
            or not _diagnostic_text(payload[2], 64)):
        return False
    sample = payload[3]
    if type(sample) is not tuple or len(sample) not in (3, 4):
        return False
    if (not _diagnostic_text(sample[0], 256) or type(sample[1]) is not list
            or len(sample[1]) > 8 or not all(_diagnostic_integer(value) for value in sample[1])
            or not _diagnostic_integer(sample[2])):
        return False
    if len(sample) == 3:
        return True
    binding = sample[3]
    return (type(binding) is tuple and len(binding) == 2
            and _diagnostic_text(binding[0], 64) and _diagnostic_integer(binding[1]))


def record_worker_resource_diagnostic(diagnostics, event, payload):
    """Bounded best-effort evidence, with no sampling or scheduler decisions.

    A missing final status or a nonempty incomplete reason means the journal
    is not a complete history. The fixture owns a fresh private path per PID
    and one driver path; production callers never construct this state.
    """
    if diagnostics["incomplete"]:
        return
    try:
        if diagnostics["records"] >= 256 or diagnostics["bytes"] >= 262144:
            diagnostics["incomplete"] = "limit"
            return
        if not _diagnostic_payload_fits(event, payload):
            diagnostics["incomplete"] = "shape-limit"
            return
        line = repr((event, payload)) + "\n"
        encoded = line.encode("utf-8")
        size = len(encoded)
        if size > 1024 or diagnostics["bytes"] + size > 262144:
            diagnostics["incomplete"] = "limit"
            return
        # Binary append writes exactly the bytes just bounded, including on
        # Windows. Native py_file_write accepts bytes and uses raw fwrite.
        with open(diagnostics["path"], "ab") as stream:
            stream.write(encoded)
        diagnostics["records"] += 1
        diagnostics["bytes"] += size
    except Exception:
        # Ordinary evidence failure must not change the report outcome.
        # KeyboardInterrupt/SystemExit retain their cancellation semantics.
        diagnostics["incomplete"] = "write-error"


def finish_worker_resource_diagnostics(diagnostics, preserve_error=False):
    # Missing/unreadable status is incomplete too, including a killed child.
    try:
        with open(diagnostics["path"] + ".status", "wb") as stream:
            stream.write((repr((diagnostics["records"], diagnostics["bytes"],
                                diagnostics["incomplete"])) + "\n").encode("utf-8"))
    except Exception:
        pass
    except BaseException:
        if not preserve_error:
            raise


def read_worker_resource(path: str, expected_pid: int, expected_token: str = "",
                         diagnostics=None):
    if not path:
        return None
    try:
        with _open_worker_resource(path) as stream:
            if diagnostics is None:
                rows = stream.read().splitlines()
            else:
                report_text = stream.read()
                rows = report_text.splitlines()
        if len(rows) != 6 or rows[0] != RESOURCE_REPORT_SCHEMA or rows[5] != expected_token:
            return None
        pid, current, peak = int(rows[1]), int(rows[3]), int(rows[4])
        if pid != expected_pid or current <= 0 or peak < current:
            return None
        if diagnostics is not None:
            record_worker_resource_diagnostic(
                diagnostics, "accepted",
                (expected_pid, expected_token, rows[2], current, peak, report_text),
            )
        return rows[2], current, peak
    except (OSError, ValueError):
        return None


def _set_tree_state_diagnostic(
    diagnostic, reason, sampled_at, checked_at, age, not_before, tree_budget,
    observed_budget, owner_pid, owner_parent, owner_rss, active_pid,
    active_parent, active_rss, line_count, row_number,
):
    # Keep this publication body out of the reader's finally AST: every early
    # return otherwise regenerates its dict construction and method calls.
    # The caller retains the original optional-evidence exception boundary.
    diagnostic.clear()
    diagnostic.update({
        "reason": reason, "sampled_at": sampled_at,
        "checked_at": checked_at, "age": age, "not_before": not_before,
        "expected_budget": tree_budget, "observed_budget": observed_budget,
        "owner_pid": owner_pid, "owner_parent": owner_parent, "owner_rss": owner_rss,
        "active_pid": active_pid, "active_parent": active_parent, "active_rss": active_rss,
        "line_count": line_count, "row_number": row_number,
    })


def read_tree_state(path: str, tree_budget: int, owner_pid: int, active_pids,
                    not_before: float = 0.0, include_owner: bool = False,
                    diagnostic=None):
    """Read the guard's synchronized accounting without shelling out.

    Return (outside-owner-and-worker bytes, worker-subtree bytes). Missing,
    stale, malformed and mismatched state is unavailable, never zero RSS.
    This optional observation transport does not provide the RSS guard.
    With include_owner, the RSS map also contains the owner's current RSS;
    all active roots must be positively measured direct children. Every value
    comes from this one atomically published process-table sample, not from
    independently timed high-water marks or a second file read. Optional
    diagnostic output describes this read; -1 marks fields not yet parsed.
    """
    reason = "empty_path"
    sampled_at = checked_at = age = -1.0
    observed_budget = owner_parent = owner_rss = -1
    active_pid = active_parent = active_rss = -1
    row_number = line_count = 0
    try:
        if not path:
            return None
        reason = "read"
        with open(path, "r", encoding="utf-8") as stream:
            lines = stream.read().splitlines()
        line_count = len(lines)
        reason = "header"
        if len(lines) < 4 or lines[0] != TREE_STATE_SCHEMA:
            return None
        reason = "timestamp"
        sampled_at = float(lines[1])
        reason = "clock"
        checked_at = time.monotonic()
        age = checked_at - sampled_at
        reason = "age"
        if not (0 <= age <= STATE_MAX_AGE_SECONDS):
            return None
        reason = "before_barrier"
        if sampled_at < not_before:
            return None
        reason = "budget"
        observed_budget = int(lines[2])
        if observed_budget != tree_budget:
            return None
        rows = {}
        for line in lines[3:]:
            row_number += 1
            values = line.split("\t")
            reason = "row_fields"
            if len(values) != 3:
                return None
            reason = "row_integer"
            pid, parent, rss = int(values[0]), int(values[1]), int(values[2])
            reason = "row_identity"
            if pid <= 0 or parent < 0 or rss < 0 or pid in rows:
                return None
            rows[pid] = (parent, rss)
        reason = "owner_missing"
        if owner_pid not in rows:
            return None
        owner_parent, owner_rss = rows[owner_pid]
        reason = "owner_rss"
        if owner_rss <= 0:
            return None
        children = {}
        for pid in active_pids:
            if include_owner:
                active_pid = pid
                active_parent = active_rss = -1
                reason = "active_owner"
                if pid == owner_pid:
                    return None
                reason = "active_missing"
                if pid not in rows:
                    return None
                active_parent, active_rss = rows[pid]
                reason = "active_parent"
                if active_parent != owner_pid:
                    return None
                reason = "active_rss"
                if active_rss <= 0:
                    return None
            children[pid] = 0
        reason = "accounting"
        outside = 0
        for pid, row in rows.items():
            if pid == owner_pid:
                continue
            cursor = pid
            seen = set()
            worker = 0
            while cursor in rows and cursor not in seen:
                if cursor in children:
                    worker = cursor
                    break
                seen.add(cursor)
                cursor = rows[cursor][0]
            if worker:
                children[worker] += row[1]
            else:
                outside += row[1]
        if include_owner:
            children[owner_pid] = rows[owner_pid][1]
        reason = "accepted"
        return outside, children
    except (OSError, ValueError):
        return None
    finally:
        if diagnostic is not None:
            try:
                _set_tree_state_diagnostic(
                    diagnostic, reason, sampled_at, checked_at, age, not_before,
                    tree_budget, observed_budget, owner_pid, owner_parent,
                    owner_rss, active_pid, active_parent, active_rss,
                    line_count, row_number,
                )
            except Exception:
                pass  # Optional evidence must never change the reader outcome.


def _replace_worker_resource(temporary: str, path: str) -> None:
    # The host adapter needs extended Windows replacement semantics. Preserve
    # the adjacent local binding/simple guard for native dependency discovery.
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if execution_runtime.platform == "win32":
            from pcc.frontends.python.worker_resource_host_windows import (
                replace_worker_resource,
            )
            replace_worker_resource(temporary, path)
            return
    if execution_runtime.implementation.name != "pcc":
        os.replace(temporary, path)
        return
    # This internal native operation deliberately selects the owned primitive,
    # not a mutable os-provider attribute. Its inputs are report path strings.
    if not isinstance(temporary, str) or not isinstance(path, str):
        raise TypeError("worker RSS publication paths must be strings")
    if "\0" in temporary or "\0" in path:
        raise ValueError("worker RSS publication path contains a null character")
    from pcc.extern import c_int64, c_obj, c_str, extern

    if execution_runtime.platform == "win32":
        # c_str leases both owners before exposing either UTF-8 view. Ordinary
        # MoveFileEx does not request extended replace-open-destination
        # semantics, even when the reader grants all three sharing modes.
        from pcc.unsafe import load_i64, stack_alloc

        # This record belongs to this call, even if string-lease cleanup reenters.
        # Runtime layout: failure stage@0, primary DWORD@8, close DWORD@16.
        # Application stack_alloc yields an integer address; c_int64 unboxes
        # that address. c_ptr would instead pass the managed integer object.
        diagnostic = stack_alloc(24)
        native_publish = extern("pcc_worker_resource_replace_detailed", (c_str, c_str, c_int64), c_int64)
        status = native_publish(temporary, path, diagnostic)
        detail = ""
        if status != 0:
            stage_code = load_i64(diagnostic, 0)
            stage = "unknown"
            if stage_code == 1:
                stage = "destination_full_path"
            elif stage_code == 2:
                stage = "source_full_path"
            elif stage_code == 3:
                stage = "source_validation"
            elif stage_code == 4:
                stage = "rename_buffer_allocation"
            elif stage_code == 5:
                stage = "open_source"
            elif stage_code == 6:
                stage = "rename"
            elif stage_code == 7:
                stage = "close"
            elif stage_code == 8:
                stage = "source_information"
            detail = (" stage=" + stage
                      + " winerror=" + str(load_i64(diagnostic, 8))
                      + " handle_cleanup_winerror=" + str(load_i64(diagnostic, 16)))
        if status < 0:
            # Keep the errno/type and absent winerror attribute used by the
            # existing native retry policy; raw DWORDs are diagnostic text only.
            raise OSError(-status, "worker RSS atomic replacement failed:" + detail,
                          temporary, None, path)
        if status > 0:
            primary_errno = status // 65536
            cleanup_errno = status % 65536
            committed = "True" if primary_errno == 0 else "False"
            raise RuntimeError(
                "worker RSS handle cleanup failed: publication_committed=" + committed
                + " primary_errno=" + str(primary_errno)
                + " handle_cleanup_errno=" + str(cleanup_errno) + detail)
        return

    native_replace = extern("py_os_replace", (c_obj, c_obj), c_obj)
    native_error_pending = extern("py_err_occurred", (), c_int64)
    result = native_replace(temporary, path)
    if native_error_pending():
        raise
    # c_obj owns a managed result (the immortal None on success). Keep it
    # rooted until the pending-error check; never use a raw address lane.
    del result


def _previous_worker_resource_peak(path: str, expected_pid: int, expected_token: str) -> int:
    # Each attempt has one writer. The coordinator removes the old report
    # before spawning a new attempt, and readers only observe atomic snapshots.
    # Retain committed high water, not uncommitted samples or another attempt.
    # Do not use the public reader: its tolerant None would hide an unreadable
    # or damaged previous publication and allow this attempt's peak to fall.
    try:
        stream = _open_worker_resource(path)
    except OSError as error:
        if error.errno == 2:
            return 0
        raise
    with stream:
        report_text = stream.read()
    rows = report_text.splitlines()
    if not report_text.endswith("\n") or len(rows) != 6 or rows[0] != RESOURCE_REPORT_SCHEMA:
        raise WorkerMemoryError("previous worker RSS publication is malformed")
    try:
        pid, current, peak = int(rows[1]), int(rows[3]), int(rows[4])
    except ValueError:
        raise WorkerMemoryError("previous worker RSS publication is malformed")
    if pid <= 0 or current <= 0 or peak < current:
        raise WorkerMemoryError("previous worker RSS publication is malformed")
    if pid != expected_pid or rows[5] != expected_token:
        return 0
    return peak


def publish_worker_resource(phase: str, diagnostics=None) -> None:
    """Publish self high-water RSS at existing worker phase boundaries."""
    path = str(os.environ.get(RESOURCE_REPORT_ENV, "") or "")
    if not path:
        return
    from pcc.frontends.python.pipeline_frontend_workers import (
        _coordinator_rss_bytes, _worker_peak_rss_bytes,
    )

    current = _coordinator_rss_bytes()
    if diagnostics is None:
        peak = max(current, _worker_peak_rss_bytes())
    else:
        raw_peak = _worker_peak_rss_bytes()
        peak = max(current, raw_peak)
    if current <= 0 or peak <= 0:
        raise WorkerMemoryError("worker RSS observation is unavailable")
    pid = os.getpid()
    token = str(os.environ.get(RESOURCE_TOKEN_ENV, "") or "")
    previous_peak = _previous_worker_resource_peak(path, pid, token)
    peak = max(peak, previous_peak)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as stream:
        if diagnostics is None:
            stream.write(
                RESOURCE_REPORT_SCHEMA + "\n" + str(pid) + "\n" + phase
                + "\n" + str(current) + "\n" + str(peak)
                + "\n" + token + "\n"
            )
        else:
            report_text = (
                RESOURCE_REPORT_SCHEMA + "\n" + str(pid) + "\n" + phase
                + "\n" + str(current) + "\n" + str(peak)
                + "\n" + token + "\n"
            )
            stream.write(report_text)
    # CPython's Windows reader can deny delete sharing while reading the old
    # snapshot. Keep that valid snapshot until atomic replacement succeeds;
    # never truncate it or treat a failed final publication as completion.
    # Bound contention below STATE_MAX_AGE_SECONDS. The independent tree RSS
    # guard and the reader's PID/token/completion checks remain authoritative.
    deadline = time.monotonic() + 1.0
    try:
        while True:
            try:
                _replace_worker_resource(temporary, path)
                break
            except PermissionError as error:
                remaining = deadline - time.monotonic()
                # CPython reports the sharing violation as winerror 5 or 32;
                # any other PermissionError is unrelated. The pcc runtime has
                # no winerror and raises the errno its Windows layer maps those
                # codes to (EACCES), so only there does errno decide.
                import sys as execution_runtime
                winerror = getattr(error, "winerror", None)
                if winerror is None and execution_runtime.implementation.name == "pcc":
                    retryable = execution_runtime.platform == "win32" and error.errno == 13
                else:
                    retryable = winerror in (5, 32)
                if not retryable or remaining <= 0:
                    raise
                time.sleep(min(0.01, remaining))
    except BaseException:
        # Do not leave a failed attempt's unpublished snapshot for a retry.
        # Preserve the publication error if cleanup itself is unavailable.
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    if diagnostics is not None:
        record_worker_resource_diagnostic(
            diagnostics, "published", (report_text, current, raw_peak, peak, previous_peak),
        )
