#!/usr/bin/env python3
"""Rank observed bootstrap costs offline. Never run a compiler or infer a speedup."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.research.compare_stage1_modules import PREFIXES, parse_log
from scripts.research.deferred_module_costs import (
    deferred_link, host_handoffs, join_chain, replay_host_prior,
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def duration(row, key):
    value = row.get(key)
    require(type(value) is int and value >= 0, f"expected nonnegative integer {key}")
    return value


def read_file(path, hashes, key):
    raw = path.read_bytes()
    hashes[key] = hashlib.sha256(raw).hexdigest()
    return raw


def read_json(path, hashes, key, schema=None):
    data = json.loads(read_file(path, hashes, key))
    require(isinstance(data, dict), f"invalid {key}")
    if schema:
        require(data.get("schema") == schema, f"unexpected {key} schema")
    return data


def _bootstrap_environment(command, recorded):
    """Apply a direct env prefix to the guard's recorded parent environment.

    The guard records its own settings before exec. Inspect only the
    prefix, never a command's arguments or the contents of a shell string.
    Leave the settings unknown for wrappers that use other env options.
    """
    if not command or Path(command[0]).name != "env":
        return recorded
    env = dict(recorded)
    i = 1
    while i < len(command):
        arg = command[i]
        i += 1
        if arg == "--":
            break
        if arg in ("-i", "--ignore-environment", "-"):
            env.clear()
        elif arg == "-u" and i < len(command):
            env.pop(command[i], None)
            i += 1
        elif arg.startswith("--unset="):
            env.pop(arg.partition("=")[2], None)
        elif arg.startswith("-"):
            return None
        else:
            i -= 1
            break
    for arg in command[i:]:
        key, separator, value = arg.partition("=")
        if not separator:
            break
        env[key] = value
    return env


def stage_samples(folder, number, result, identity, hashes):
    """Only an outer, single-stage guard observes the native smoke as well as the build."""
    samples = folder / "samples.tsv"
    rows = []
    if samples.is_file():
        lines = read_file(samples, hashes, "samples").decode().splitlines()
        require(lines and lines[0].split("\t") == [
            "elapsed_s", "tree_rss_bytes", "process_count", "largest_pid",
            "largest_rss_bytes", "largest_command",
        ], "unexpected process sample header")
        rows = [line.split("\t", 5) for line in lines[1:]]
        require(all(len(row) == 6 for row in rows), "incomplete process sample")
    guard_path = folder / "result.json"
    if not guard_path.is_file():
        return rows, None
    guard = read_json(guard_path, hashes, "process_guard", "pcc.process_tree_sample.v1")
    require(guard.get("status") == "COMPLETE" and duration(guard, "returncode") == 0
            and guard["elapsed_s"] * 1000 >= result["wall_ms"], f"incomplete Stage{number} guard")
    if samples.is_file():
        require(duration(guard, "sample_count") == len(rows), "incomplete process samples")
    command = guard.get("command", [])
    env = guard.get("environment")
    if not (isinstance(env, dict) and isinstance(command, list)
            and any(Path(arg).name == "bootstrap.py" for arg in command)
            and command.count("--out-dir") == command.count("--stage") == 1):
        return rows, None
    output = command[command.index("--out-dir") + 1:][:1]
    stage = command[command.index("--stage") + 1:][:1]
    require(stage == [str(number)] and output == [result["output"].rpartition("/")[0]],
            f"stale Stage{number} guard")
    if number == 1:
        effective = _bootstrap_environment(command, env)
        if effective is not None:
            identity["guard_disables_bytecode_writes"] = bool(effective.get("PYTHONDONTWRITEBYTECODE"))
            identity["guard_sets_pycache_prefix"] = bool(effective.get("PYTHONPYCACHEPREFIX"))
    if not rows or "peak_tree_rss_bytes" not in guard:
        return rows, None
    # The compiler alone or its largest worker cannot establish tree parity.
    peak = duration(guard, "peak_tree_rss_bytes")
    limit = duration(guard, "max_tree_rss_bytes")
    interval = guard["interval_s"]
    require(peak > 0 and peak == max(int(row[1]) for row in rows)
            and identity.get("peak_tree_rss_bytes", peak) == peak, "inconsistent stage tree RSS")
    if not limit or guard.get("post_exit_cleanup_pids") or guard.get("terminal_processes"):
        return rows, None
    require(peak <= limit and type(interval) in (int, float) and math.isfinite(interval)
            and interval > 0, "invalid stage tree RSS guard")
    return rows, dict(peak_tree_rss_bytes=peak, max_tree_rss_bytes=limit, interval_s=interval)


def stage_metadata(folder, number, result, hashes):
    """Only use the runtime line from the same successful, single-stage log."""
    identity = {"backend": result["backend"]}
    if (folder / "stdout").is_file():
        output = read_file(folder / "stdout", hashes, "stdout").decode()
        results = [line for line in output.splitlines() if line.startswith("PCC_BOOTSTRAP_STAGE_RESULT ")]
        expected = (f"stage={number} elapsed_ms={result['wall_ms']} "
                    f"output={result['output']} rc=0")
        require(results == ["PCC_BOOTSTRAP_STAGE_RESULT " + expected], "mixed or stale stdout")
        runtime = [line for line in output.splitlines() if line.startswith("runtime: ")]
        require(len(runtime) <= 1, "ambiguous pass policy")
        if runtime:
            fields = re.findall(r"(PCC_\w+)=([^\s]+)", runtime[0])
            env = dict(fields)
            require(len(env) == len(fields), "duplicate runtime field")
            identity["python_ir_passes"] = env.get("PCC_PYTHON_IR_PASSES")
            identity["backend_jobs"] = env.get("PCC_SELF_BACKEND_JOBS")
            identity["link_jobs"] = env.get("PCC_MACHO_LINK_JOBS")

    # Qualification directories contain a shared, locally recorded manifest.
    # Never follow artifact paths stored in receipts.
    manifest_path = folder.parent / "manifest.json"
    if folder.name == f"stage{number}" and manifest_path.is_file():
        manifest = read_json(manifest_path, hashes, "manifest")
        matches = [s for s in manifest["stages"] if s["stage"] == number]
        require(len(matches) == 1 and manifest["backend"] == result["backend"],
                "manifest stage or backend mismatch")
        row = matches[0]
        require(row["image"] == Path(result["output"]).name and
                type(row["seconds"]) in (int, float) and
                round(row["seconds"] * 1000) == result["wall_ms"], "stale manifest")
        for key, length in (("source", 40), ("compiler_commit", 40), ("runtime_sha256", 64)):
            require(re.fullmatch(f"[0-9a-f]{{{length}}}", manifest[key]), f"invalid {key}")
            identity[key] = manifest[key]
        require(re.fullmatch("[0-9a-f]{64}", row["sha256"]), "invalid image digest")
        require(isinstance(manifest["host"], str) and manifest["host"], "missing target")
        identity.update(target=manifest["host"], image_sha256=row["sha256"])
        if "peak_tree_rss_bytes" in row:
            identity["peak_tree_rss_bytes"] = duration(row, "peak_tree_rss_bytes")
    return identity


def module_metrics(lines, identity, count):
    """Join the pass-independent indexed rows, including older sidecar traces."""
    prefixes = tuple(PREFIXES[key] for key in ("worker", "kernel", "capture", "phase"))
    if not any(line.startswith(prefixes) for line in lines):
        return {}
    deferred = {}
    modules = parse_log(lines, indexed_only=True, deferred_phases=deferred)
    require(count is None or len(modules) == count, "partial worker module set")
    targets = {m["phase"]["target"] for m in modules.values()}
    require(len(targets) == 1, "mixed worker targets")
    if "target" in identity:
        require(identity["target"] in targets, "worker target mismatch")
    require(len({m["worker"]["index"] for m in modules.values()}) == len(modules),
            "ambiguous worker module index")
    identity["target"] = targets.pop()
    result = {}
    for name, module in modules.items():
        phase = module["phase"]
        backend = module.get("host_backend", phase)
        result[name] = {
            "module": name, "index": module["worker"]["index"], "route": phase["route"],
            "codegen_ms": module["worker"]["codegen_ms"],
            "infer_ms": module["worker"]["infer_ms"],
            "instructions": module["kernel"]["instructions"],
            "blocks": module["kernel"]["blocks"],
            "capture_ms": module["capture"]["elapsed_ms"],
            "fallback_records": module["capture"]["fallback_records"],
            "frontend_generate_ms": phase["frontend_generate_ns"] / 1e6,
            "backend_inclusive_ms": backend["backend_call_inclusive_ns"] / 1e6,
            "stackmap_plan_ms": backend["stackmap_plan_ns"] / 1e6,
            "function_emit_inclusive_ms": backend["function_emit_inclusive_ns"] / 1e6,
        }
        worker = module["worker"]
        for field in ("manifest_read", "export_view"):
            if field + "_ns" in worker:
                result[name][field + "_ms"] = duration(worker, field + "_ns") / 1e6
        if "parse_ms" in worker:
            result[name]["parse_ms"] = duration(worker, "parse_ms")
        if not deferred:
            result[name].update(_emission_times(backend))
        if "host_backend" in module:
            result[name].update(backend_route=backend["route"],
                                backend_finalize_ms=duration(backend, "backend_finalize_ns") / 1e6)
    if deferred:
        join_deferred(lines, result, deferred, identity["target"])
    return result


def _emission_times(phase):
    # Older profiles did not name every component. Absence is not zero.
    fields = ("prepare_verify", "prepare_layout", "backend_finalize", "object_encode", "object_write")
    return {field + "_ms": duration(phase, field + "_ns") / 1e6
            for field in fields if field + "_ns" in phase}


def join_deferred(lines, modules, phases, target):
    """A deferred phase names the PIDX artifact, not the original source."""
    decodes = {}
    passes = {}
    for line in lines:
        if line.startswith("pcc indexed deferred decode "):
            match = re.fullmatch(
                r"pcc indexed deferred decode artifact=(\S+) target=(\S+) clock_ok=1 duration_ns=(\d+)",
                line)
            require(match and match[2] == target and match[1] not in decodes,
                    "bad or duplicate deferred decode")
            decodes[match[1]] = int(match[3])
        elif line.startswith("pcc direct owned passes "):
            fields = dict(re.findall(r"(\w+)=(\S+)", line))
            name = fields["module"]
            require(name in modules and name not in passes and fields["representation"] == "indexed",
                    "mixed pass evidence")
            passes[name] = fields["passes"]
    expected = {f"module_{row['index']}.direct.pidx" for row in modules.values()}
    require(expected == phases.keys() and (not decodes or expected == decodes.keys()),
            "incomplete or mixed deferred artifacts")
    for name, row in modules.items():
        artifact = f"module_{row['index']}.direct.pidx"
        be = phases[artifact]
        require(row["route"] == "indexed-sidecar" and be["target"] == target
                and be["clock_ok"] == be["codegen_complete"] == 1,
                "deferred route, target or clock mismatch")
        row.update(_emission_times(be))
        row.update(backend_route=be["route"], observed_passes=passes.get(name),
                   decode_ms=decodes[artifact] / 1e6 if decodes else None,
                   backend_inclusive_ms=be["backend_call_inclusive_ns"] / 1e6,
                   stackmap_plan_ms=be["stackmap_plan_ns"] / 1e6,
                   function_emit_inclusive_ms=be["function_emit_inclusive_ns"] / 1e6,
                   backend_finalize_ms=duration(be, "backend_finalize_ns") / 1e6)


# Task numbers are reused by different pools. A retire must match the same
# phase, task and process. Additional mapping pages repeat the same event.
_ADMISSION = re.compile(
    r"pcc frontend admission event=(\S+) task=(\d+) pid=(\d+) phase='([^']+)' "
    r".* mapping_offset=(\d+) .* monotonic_s=(\S+)"
)
_GROUPS = {"codegen", "indexed-frontend", "indexed-backend", "unknown"}


def worker_window(lines, profile_ms, deferred, expected, *, width=None):
    """Sweep concurrent intervals, retaining unlabelled time as unknown."""
    require(width is None or type(width) is int and width > 0, "invalid worker width")
    starts = {}
    launches = Counter()
    completed = []
    events = defaultdict(Counter)
    attempts = Counter()
    anchors = []
    for line in lines:
        if line.startswith("pcc pipeline phase ") and " name=compile_python_total " in line:
            fields = dict(re.findall(r"(\w+)=(\d+)", line))
            anchors.append((int(fields["start_ms"]), int(fields["end_ms"]), fields["pid"]))
        if not line.startswith("pcc frontend admission "):
            continue
        match = _ADMISSION.match(line)
        require(match, "malformed admission event")
        action, task, pid, phase, offset, raw = match.groups()
        if offset != "0" or phase not in _GROUPS:
            continue
        stamp = float(raw)
        require(math.isfinite(stamp) and stamp >= 0, "invalid worker clock")
        key = phase, task, pid
        if action in ("start", "calibrate"):
            require(key not in starts, "duplicate worker start")
            starts[key] = stamp
            launches[stamp] += 1
        else:
            require(action in ("retire", "cancel") and key in starts, "unmatched worker end")
            start = starts.pop(key)
            require(stamp >= start, "worker clock reversed")
            attempts[action] += 1
            if action == "retire":
                completed.append((phase, pid, start, stamp))
            events[start][phase] += 1
            events[stamp][phase] -= 1
    require(not starts, "unfinished worker attempts")
    require(len(anchors) <= 1, "multiple coordinator attempts")
    if not events:
        return {}, []
    first, last = min(events), max(events)
    previous = first
    active = Counter()
    occupancy = Counter()
    alone = Counter()
    launched = 0
    idle = {"initial": 0.0, "interior": 0.0, "drain": 0.0}
    count = sum(launches.values())
    for stamp in sorted(events):
        delta = stamp - previous
        live = sum(active.values())
        occupancy[live] += delta
        if width is not None:
            require(live <= width, "admission concurrency exceeds supplied width")
            # Count elapsed time once for each empty slot. Even when admission
            # never fills the pool the first width starts delimit the ramp.
            if launched == count:
                period = "drain"
            elif launched < width:
                period = "initial"
            else:
                period = "interior"
            idle[period] += (width - live) * delta
        launched += launches[stamp]
        if len(active) == 1:
            alone[next(iter(active))] += delta
        active.update(events[stamp])
        active = +active
        previous = stamp

    span = round((last - first) * 1000)
    # Deferred commands run after the coordinator returns. Without a clock
    # anchor we cannot subtract a worker span from unprofiled compile time.
    anchored = False
    if deferred and anchors:
        start, stop, _ = anchors[0]
        require(stop - start == profile_ms, "profile and coordinator clocks disagree")
        require(first * 1000 >= stop, "worker interval overlaps coordinator profile")
        require(last * 1000 - stop <= expected + 1 and span <= expected, "workers outside compile window")
        anchored = True
    window = {
        "span_ms": span, "anchored_after_profile": anchored,
        "wall_ms_by_active_workers": {str(k): round(v * 1000) for k, v in sorted(occupancy.items())},
        "wall_ms_with_only_one_phase_active": {k: round(v * 1000) for k, v in sorted(alone.items())},
        "worker_elapsed_sum_ms": round(sum(k * v for k, v in occupancy.items()) * 1000),
        "attempts": dict(attempts),
    }
    if width is not None:
        window["capacity"] = {
            "width": width, "launches": count,
            "unused_worker_ms": round(sum(idle.values()) * 1000),
            "unused_worker_ms_by_period": {k: round(v * 1000) for k, v in idle.items()},
        }
    if anchored:
        window["coordinator_pid"] = anchors[0][2]
        window["delay_before_first_worker_ms"] = round(first * 1000 - stop)
    return window, completed


def sampled_emission(rows, result, window, tasks, modules, top):
    """Attribute only observed deferred PIDX -> PCO commands, never all unknown tasks."""
    if not (window.get("anchored_after_profile") and modules and rows):
        return {}
    by_index = {m["index"]: m["module"] for m in modules.values()}
    # PID alone can be reused. Require the exact output stem, coordinator
    # PID and matching input/output indices inside this single worker trace.
    directory = re.escape(result["output"] + ".pcc-pco." + window["coordinator_pid"])
    pattern = re.compile(
        rf" --pcc-self-backend-indexed-emit-worker {directory}/module_(\d+)\.direct\.pidx "
        rf"{directory}/module_\1\.direct\.pco PCO$"
    )
    seen = {}
    for fields in rows:
        match = pattern.search(fields[5])
        if match:
            index = int(match[1])
            pid = fields[3]
            require(index in by_index and seen.get(pid, index) == index, "ambiguous sampled module")
            seen[pid] = index
    if not seen:
        return {}
    require(len(set(seen.values())) == len(seen), "repeated sampled module")
    occurrences = Counter(pid for _, pid, _, _ in tasks)
    require(all(occurrences[pid] == 1 for pid in seen), "ambiguous sampled worker PID")
    frontend = [end for phase, _, _, end in tasks if phase in ("codegen", "indexed-frontend")]
    require(frontend, "no frontend completion before sampled emission")
    cutoff = max(frontend)
    spans = []
    candidates = []
    for phase, pid, start, end in tasks:
        if pid not in seen:
            continue
        require(phase in ("indexed-backend", "unknown"), "inconsistent sampled worker phase")
        name = by_index[seen.pop(pid)]
        candidates.append({"module": name, "task_ms": round((end - start) * 1000),
                           "after_frontend_ms": round(max(0, end - max(start, cutoff)) * 1000)})
        if end > cutoff:
            spans.append((max(start, cutoff), end))
    require(not seen, "sampled emission has no matching worker")
    covered, previous = 0, cutoff
    for start, end in sorted(spans):
        covered += max(0, end - max(previous, start))
        previous = max(previous, end)
    return {
        "sampled_tasks": len(candidates),
        "worker_tail_after_frontend_ms": round((max(t[3] for t in tasks) - cutoff) * 1000),
        "tail_with_sampled_emit_task_ms": round(covered * 1000),
        "longest_sampled_tasks": sorted(candidates, key=lambda c: (-c["task_ms"], c["module"]))[:top],
        "longest_in_tail": sorted((c for c in candidates if c["after_frontend_ms"]),
                                  key=lambda c: (-c["after_frontend_ms"], c["module"]))[:top],
        "scope": "Largest-RSS samples identify a biased subset. Task lifetimes include waits and overlap.",
    }


# These timers are sequential siblings in pipeline_frontend_parallel.py.
# Export includes summary. The codegen_parallel timer
# includes export AND worker_commands. Never sum all phase_totals_ms.
EXPORT = "multi_frontend_export_parallel"
SUMMARY = "multi_frontend_summary_workers"
WORKERS = "multi_frontend_codegen_worker_commands"
LINKS = ("link_self_direct_native_object_driver", "link_self_direct_mixed_artifact_driver")
NEXT_CHECK = {
    "worker_window": "Replay the largest matched modules and separate worker CPU, admission gaps and the last worker tail.",
    "exports_other": "Split export worker time from coordinator merging and wire I/O.",
    "summary_workers": "Compare effect-summary worker spans on unchanged AST input.",
    "link_driver": "Replay the frozen object list and inspect relocation, layout and signing timings.",
}


def rank_windows(phases, profile_ms, compile_ms, window, gap, link=None):
    costs = {}
    if EXPORT in phases:
        summary = phases.get(SUMMARY, 0)
        costs["exports_other"] = phases[EXPORT] - summary
        costs["summary_workers"] = summary
    costs["link_driver"] = sum(phases.get(key, 0) for key in LINKS)
    costs["worker_window"] = phases.get(WORKERS, 0)
    require(min(costs.values()) >= 0 and sum(costs.values()) <= profile_ms,
            "inconsistent coordinator phase bounds")
    if window.get("anchored_after_profile"):
        require(WORKERS not in phases, "ambiguous direct and deferred workers")
        costs["worker_window"] = window["span_ms"]
        if link:
            require(not costs["link_driver"] and
                    profile_ms + window["span_ms"] + window["delay_before_first_worker_ms"]
                    + link["wall_ms"] <= compile_ms + 1, "inconsistent deferred link window")
            costs["link_driver"] = link["wall_ms"]
    require(sum(costs.values()) <= compile_ms, "timed windows exceed compilation")
    ranked = []
    for name, ms in sorted(costs.items(), key=lambda item: (-item[1], item[0])):
        if ms:
            ranked.append({
                "window": name, "wall_ceiling_ms": ms, "saving_if_window_halved_ms": ms / 2,
                "remaining_gap_if_halved_ms": max(0, gap - ms / 2),
                "remaining_gap_if_eliminated_ms": max(0, gap - ms),
                "next_check": NEXT_CHECK[name],
            })
    return ranked


def load_stage(path, number, target_ms, top, compiler_dir=None, handoffs=None):
    hashes = {}
    prefix = f"stage{number}"
    folder = path.parent if path.is_file() else path
    profile = folder / "profile" if (folder / "profile").is_dir() else folder
    folder = profile.parent if profile.name == "profile" else profile
    result_path = profile / f"{prefix}.result.json"
    require(path in (folder, profile, result_path), f"expected {prefix} directory or result file")
    result = read_json(result_path, hashes, "result", "pcc.bootstrap_stage_result.v1")
    require(duration(result, "stage") == number and result.get("backend") == "self",
            f"wrong stage or backend for {prefix}")
    require(isinstance(result.get("output"), str) and result["output"], "missing output")
    require(duration(result, "returncode") == duration(result, "publish_barrier_returncode") == 0,
            f"{prefix} failed compilation or execution checks")
    wall = duration(result, "wall_ms")
    compile_ms = duration(result, "compile_wall_ms")
    barrier = duration(result, "publish_barrier_ms")
    require(wall == compile_ms + barrier and compile_ms > 0, "inconsistent stage wall time")
    gap = max(0, wall - target_ms)
    identity = stage_metadata(folder, number, result, hashes)
    samples, process_tree = stage_samples(folder, number, result, identity, hashes)
    notes = []
    profile_file = profile / f"{prefix}.json"
    phases, counters, total = {}, {}, None
    if profile_file.exists():
        data = read_json(profile_file, hashes, "profile", "pcc.profile.v1")
        meta = data["metadata"]
        require(isinstance(meta, dict) and meta.get("output_path") == result["output"]
                and meta.get("backend") == result["backend"],
                "profile output or backend mismatch")
        total = duration(data, "total_ms")
        require(total <= compile_ms, "profile exceeds compile wall time")
        raw = data["phase_totals_ms"]
        counters = data["counters"]
        require(isinstance(raw, dict) and isinstance(counters, dict), "invalid phases or counters")
        phases = {key: duration(raw, key) for key in raw}
    else:
        notes.append("Missing coordinator profile. Retain stageN.json with the result.")
    for key in ("multi_files", "multi_frontend_jobs", "multi_frontend_action_cache_hits"):
        if key in counters:
            identity[key] = duration(counters, key)
    if not identity.get("python_ir_passes"):
        notes.append("Missing actual Python IR pass policy. Retain single-stage stdout.")
    if identity.get("guard_disables_bytecode_writes"):
        notes.append("Guard sets PYTHONDONTWRITEBYTECODE. Match bytecode settings and cache state across host runs.")
    deferred = None
    if "multi_frontend_codegen_deferred" in counters:
        deferred = duration(counters, "multi_frontend_codegen_deferred") > 0
    lines = []
    if (folder / "stderr").is_file():
        lines = read_file(folder / "stderr", hashes, "stderr").decode().splitlines()
    modules = module_metrics(lines, identity, identity.get("multi_files"))
    host_split = any(m.get("backend_route") == "indexed-sidecar-backend" for m in modules.values())
    require(not host_split or number == 1, "host indexed handoff outside Stage1")
    window, tasks = worker_window(lines, total, deferred and total is not None, compile_ms - (total or 0))
    emission = sampled_emission(samples, result, window, tasks, modules, top)
    detail = {}
    link = None
    if handoffs is not None:
        host = host_handoffs(handoffs, result["output"], identity["multi_files"], phases[WORKERS], hashes)
        require(host["target"] == identity.get("target", host["target"]), "host target mismatch")
        if host_split:
            require({m["module"]: m["index"] for m in host["modules"]}
                    == {name: m["index"] for name, m in modules.items()},
                    "host receipt and worker inventory disagree")
        identity["target"] = host["target"]
        detail["host_handoffs"] = host
    if compiler_dir is not None:
        tail = join_chain(compiler_dir, result["output"], window.get("coordinator_pid"),
                          lines, _ADMISSION, modules, hashes)
        require(identity.get("image_sha256", hashes["compiled_image"]) == hashes["compiled_image"],
                "Stage2 binary and manifest disagree")
        identity["image_sha256"] = hashes["compiled_image"]
        link = deferred_link(lines)
        if link:
            detail["deferred_link"] = link
        rows = sorted(modules.values(), key=lambda row: (-row["backend_task_ms"], row["module"]))
        detail["chained_emission"] = {
            "modules": rows, "worker_tail_after_frontend_ms": tail,
            "worker_sums_ms": {key: sum(row[key] for row in rows) for key in (
                "frontend_task_ms", "backend_task_ms", "frontend_cancelled_ms",
                "backend_cancelled_ms", "function_emit_inclusive_ms",
                "stackmap_plan_ms", "backend_finalize_ms")},
            "observed_passes": dict(Counter(row["observed_passes"] or "unobserved" for row in rows)),
            "totals": {key: sum(row[key] for row in rows) for key in (
                "pidx_bytes", "pco_bytes", "text_bytes", "stackmap_bytes", "relocations")},
        }
    if not modules:
        notes.append("Missing indexed module timings. Capture PCC_PY_FRONTEND_WORKER_TIMING=1.")
    elif any(m["route"] == "indexed-sidecar" and "backend_route" not in m for m in modules.values()):
        notes.append("Sidecar codegen excludes the later native emitter. Retain its worker timings separately.")
    if deferred and not window.get("anchored_after_profile"):
        notes.append("Deferred workers lack a matched coordinator clock and admission trace.")
    if not detail and "unknown" in window.get("wall_ms_with_only_one_phase_active", {}):
        notes.append("Unlabelled tasks require a worker identity trace before backend attribution.")
    ranked = rank_windows(phases, total or 0, compile_ms, window, gap, link)
    outside = None if total is None else compile_ms - total
    if outside is not None and window.get("anchored_after_profile"):
        outside -= window["span_ms"]
    if outside is not None and outside - (link["wall_ms"] if link else 0) > 1000:
        notes.append("Time outside measured windows has no proven owner.")
    cpu = None
    if result.get("compile_user_ms") is not None and result.get("compile_sys_ms") is not None:
        cpu = duration(result, "compile_user_ms") + duration(result, "compile_sys_ms")
    hot = sorted(modules.values(), key=lambda m: (-m["codegen_ms"], m["module"]))
    return {
        "stage": number, "identity": identity, "evidence_sha256": hashes,
        "wall_ms": wall, "gap_ms": gap, "compile_wall_ms": compile_ms, "process_tree": process_tree,
        "compile_cpu_ms": cpu, "publish_and_check_ms": barrier,
        "coordinator_profile_ms": total, "deferred": deferred,
        "profile_routes": dict(Counter(m["route"] for m in modules.values())),
        "outside_profile_and_worker_window_ms": outside,
        "unranked_compile_ms": compile_ms - sum(r["wall_ceiling_ms"] for r in ranked),
        "worker_window": window, "sampled_emission": emission, "ranked_windows": ranked,
        "module_count_observed": len(modules), "hot_modules": hot[:top],
        "codegen_worker_sum_ms": sum(m["codegen_ms"] for m in hot) if hot else None,
        "fallback_records": sum(m["fallback_records"] for m in hot) if hot else None,
        "missing_evidence": notes, **detail,
    }, modules


def compare(first, second, left, right, top):
    """Keep a workload observation separate from an isolated causal A/B."""
    a, b = first["identity"], second["identity"]
    missing = []
    for key in ("source", "compiler_commit", "target", "runtime_sha256",
                "python_ir_passes", "multi_files", "multi_frontend_action_cache_hits"):
        if a.get(key) is None or b.get(key) is None:
            missing.append(key)
        else:
            require(a[key] == b[key], f"stage identity mismatch: {key}")
    if left and right:
        require(left.keys() == right.keys(), "stage module sets differ")
    differences = []
    for key in ("multi_frontend_jobs", "backend_jobs", "link_jobs"):
        if a.get(key) is None or b.get(key) is None:
            missing.append(key)
        elif a[key] != b[key]:
            differences.append(key)
    if left and right and any(left[k]["route"] != right[k]["route"] for k in left):
        differences.append("worker_route")
    comparison = {"missing_identity": missing, "different_settings": differences,
                  "status": "insufficient_identity" if missing else "observation_only"}
    if missing:
        return comparison
    comparison["stage2_minus_stage1_wall_ms"] = second["wall_ms"] - first["wall_ms"]
    comparison["images_match"] = a["image_sha256"] == b["image_sha256"]
    if left and right and not differences and comparison["images_match"]:
        deltas = [{"module": name, "stage1_ms": left[name]["codegen_ms"],
                   "stage2_ms": right[name]["codegen_ms"],
                   "delta_ms": right[name]["codegen_ms"] - left[name]["codegen_ms"]}
                  for name in left]
        comparison["largest_codegen_deltas"] = sorted(
            deltas, key=lambda r: (-r["delta_ms"], r["module"])
        )[:top]
    return comparison


def analyze(stage1, stage2, target_seconds=500, top=5, stage2_compiler_dir=None,
            stage1_handoffs=None, replay_prior=False):
    require(math.isfinite(target_seconds) and target_seconds > 0 and top > 0,
            "target seconds and top must be positive")
    target_ms = round(target_seconds * 1000)
    require(target_ms > 0, "target below one millisecond")
    require(not replay_prior or (stage1_handoffs and stage2_compiler_dir),
            "host prior replay requires both artifact directories")
    first, left = load_stage(Path(stage1), 1, target_ms, top, handoffs=stage1_handoffs)
    second, right = load_stage(Path(stage2), 2, target_ms, top, stage2_compiler_dir)
    if stage2_compiler_dir is not None:
        worker = second["evidence_sha256"]["worker_compiler"]
        require(first["identity"].get("image_sha256", worker) == worker,
                "Stage1 binary and worker disagree")
    comparison = compare(first, second, left, right, top)
    if stage1_handoffs is not None and stage2_compiler_dir is not None:
        host = {row["module"]: row for row in first["host_handoffs"]["modules"]}
        require(host.keys() == right.keys(), "host and deferred module sets differ")
        comparison["matching_artifacts"] = {
            key: sum(host[name][key] == right[name][key] for name in host)
            for key in ("pidx_sha256", "pco_sha256")
        }
        pairs = []
        for name, before in host.items():
            after = right[name]
            if (before["pidx_sha256"], before["pco_sha256"]) != (after["pidx_sha256"], after["pco_sha256"]):
                continue
            pairs.append({
                "module": name, "stage1_backend_task_ms": before["backend_task_ms"],
                "stage2_backend_task_ms": after["backend_task_ms"],
                "delta_ms": after["backend_task_ms"] - before["backend_task_ms"],
            })
        comparison["matched_backend_tasks"] = {
            "count": len(pairs),
            "stage1_sum_ms": sum(p["stage1_backend_task_ms"] for p in pairs),
            "stage2_sum_ms": sum(p["stage2_backend_task_ms"] for p in pairs),
            "largest_deltas": sorted(pairs, key=lambda p: (-p["delta_ms"], p["module"]))[:top],
            "scope": "Matching PIDX and PCO. Task durations include waits under each stage's own load.",
        }
        if replay_prior:
            pid = second["worker_window"]["coordinator_pid"]
            first["prior_replay"] = replay_host_prior(
                first["host_handoffs"], right, Path(stage2_compiler_dir) / f"pcc2.pcc-pco.{pid}")
    return {
        "schema": "pcc.optimization_opportunities.v1", "target_ms": target_ms,
        "stages": [first, second], "comparison": comparison,
        "limits": [
            "Each ceiling assumes removing that entire window with all other time fixed. No measured speedup.",
            "Worker overlap and module sums do not establish CPU time or a causal critical path.",
            "The publish and execution checks stay mandatory. Unknown time is never assigned to linking.",
            "Digests bind the supplied files. Manifest identities are recorded claims, not a rebuild or a paired A/B.",
        ],
    }


def format_report(report):
    lines = [f"Target {report['target_ms'] / 1000:g} s per stage"]
    for stage in report["stages"]:
        identity = stage["identity"]
        lines.append(f"Stage{stage['stage']}  wall {stage['wall_ms']/1000:.3f} s  "
                     f"gap {stage['gap_ms']/1000:.3f} s  "
                     f"unranked compile {stage['unranked_compile_ms']/1000:.3f} s")
        lines.append(f"  source {identity.get('source', 'unknown')}  "
                     f"target {identity.get('target', 'unknown')}  "
                     f"IR passes {identity.get('python_ir_passes') or 'unknown'}  "
                     f"frontend jobs {identity.get('multi_frontend_jobs', 'unknown')}")
        if "guard_disables_bytecode_writes" in identity:
            lines.append(f"  Guard disables bytecode writes {identity['guard_disables_bytecode_writes']}"
                         f"  sets cache prefix {identity['guard_sets_pycache_prefix']}")
        for row in stage["ranked_windows"]:
            lines.append(f"  {row['window']:<20} ceiling {row['wall_ceiling_ms']/1000:9.3f} s  "
                         f"if halved {row['saving_if_window_halved_ms']/1000:9.3f} s")
        for row in stage["hot_modules"]:
            lines.append(f"  {row['codegen_ms']/1000:.3f} worker s  {row['module']}  {row['route']}")
        if "host_handoffs" in stage:
            host = stage["host_handoffs"]
            lines.append(f"  {len(host['modules'])} host pairs  {host['backoff_events']} admission backoffs")
            row = host["modules"][0]
            lines.append(f"  Largest backend reservation {row['reserved_at_start_bytes']} bytes"
                         f"  peak {row['peak_bytes']} bytes  {row['module']}")
        if "prior_replay" in stage:
            replay = stage["prior_replay"]
            lines.append(f"  Reservations below padded peak {replay['below_padded_peak']}")
            lines.append("  " + replay["scope"])
        if "chained_emission" in stage:
            chain = stage["chained_emission"]
            lines.append(f"  {len(chain['modules'])} matched frontend and backend tasks"
                         f"  tail {chain['worker_tail_after_frontend_ms']/1000:.3f} s")
            for row in chain["modules"][:len(stage["hot_modules"])]:
                lines.append(f"  {row['backend_task_ms']/1000:.3f} backend worker s  {row['module']}")
        emission = stage["sampled_emission"]
        if emission:
            lines.append(f"  Last frontend to last worker {emission['worker_tail_after_frontend_ms']/1000:.3f} s"
                         f"  sampled emission overlap {emission['tail_with_sampled_emit_task_ms']/1000:.3f} s")
            for row in emission["longest_sampled_tasks"]:
                lines.append(f"  {row['task_ms']/1000:.3f} sampled emit worker s  {row['module']}")
            for row in emission["longest_in_tail"]:
                lines.append(f"  {row['after_frontend_ms']/1000:.3f} tail worker s  {row['module']}")
            lines.append("  " + emission["scope"])
        lines.extend("  " + note for note in stage["missing_evidence"])
    lines.append("Comparison " + json.dumps(report["comparison"], sort_keys=True))
    return "\n".join(lines + report["limits"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for stage in (1, 2):
        parser.add_argument(f"--stage{stage}", type=Path, required=True,
                            help="stage directory containing profile/ or a bootstrap profile directory")
    parser.add_argument("--target-seconds", type=float, default=500)
    parser.add_argument("--stage2-compiler-dir", type=Path,
                        help="verify the retained chained worker results, PIDX and PCO files")
    parser.add_argument("--stage1-handoffs", type=Path,
                        help="directory of indexed-stages.tsv, requests, receipts and RSS reports")
    parser.add_argument("--replay-host-prior", action="store_true",
                        help="require exact v3 reservation reproduction before estimating v4")
    parser.add_argument("--top", type=int, default=5, help="number of module rows")
    parser.add_argument("--format", choices=("json", "text"), default="text")
    args = parser.parse_args(argv)
    try:
        report = analyze(args.stage1, args.stage2, args.target_seconds, args.top,
                         args.stage2_compiler_dir, args.stage1_handoffs, args.replay_host_prior)
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, sort_keys=True) if args.format == "json" else format_report(report))


if __name__ == "__main__":
    main()
