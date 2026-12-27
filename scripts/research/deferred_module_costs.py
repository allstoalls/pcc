"""Join retained one-module chained worker receipts to native PIDX and PCO artifacts."""

import hashlib
from pathlib import Path
import re


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _object_sizes(data):
    """Read section spans only. This does not validate relocation semantics."""
    from pcc.backend import native_object as wire

    reader = wire._SpanReader(data)
    try:
        magic, sections, symbols = reader.unpack(wire._HEADER)
        _check(magic == wire.MAGIC, "bad PCO framing")
        for _ in range(symbols):
            reader.name("symbol")
            reader.skip(wire._SYMBOL.size)
        text = relocations = stackmaps = 0
        for _ in range(sections):
            key = reader.name("segment"), reader.name("section")
            _, _, _, size, rows, regions = reader.unpack(wire._SECTION)
            reader.skip(size + rows * wire._RELOCATION.size + regions * wire._DATA_IN_CODE.size)
            if key == ("__TEXT", "__text"):
                text += size
            if key == ("__DATA", "__pcc_stackmaps"):
                stackmaps += size
            relocations += rows
        _check(reader.at_end, "trailing PCO bytes")
    except wire.NativeObjectError as exc:
        raise ValueError(str(exc)) from exc
    return dict(text_bytes=text, stackmap_bytes=stackmaps, relocations=relocations)


def _file(root, name):
    path = root / name
    _check(path.resolve().is_relative_to(root) and path.is_file(), f"missing or external artifact {name}")
    return path


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _events(lines, admission, count):
    # run_frontend_pco_commands concatenates N frontends and their N
    # dependents in exactly the same order. Require its own trace too.
    pending = {}
    finished = {}
    cancelled = {}
    events = []
    for line in lines:
        match = admission.match(line)
        if not match or match[4] == "export" or match[5] != "0":
            continue
        action, task, pid, phase, _, stamp = match.groups()
        if phase not in ("codegen", "indexed-frontend", "indexed-backend", "unknown"):
            continue
        events.append((action, task, pid))
        task = int(task)
        _check(0 <= task < 2 * count, "chained task outside plan")
        if task < count:
            mapping = re.search(r" indices=\[(\d+)\] modules=\['([^']+)'\] module_count=1 ", line)
            _check(phase in ("codegen", "indexed-frontend") and mapping, "expected one frontend module")
        else:
            mapping = re.search(r" input_count=1 inputs=\[(\d+)\] ", line)
            _check(phase in ("indexed-backend", "unknown") and mapping, "missing backend input length")
        key = (pid, phase, mapping.groups())
        if action in ("start", "calibrate"):
            _check(task not in pending and task not in finished, "reused chained task")
            # A stopped worker may be requeued once at its original
            # forecast, then retried alone. Only a retirement owns output.
            if task in cancelled:
                previous = cancelled[task]
                _check(previous[-1][0][1:] == key[1:] and float(stamp) >= previous[-1][2]
                       and all(old[0][0] != pid for old in previous), "invalid chained retry")
            if task >= count:
                _check(task - count in finished and float(stamp) >= finished[task - count][2],
                       "backend started before frontend retirement")
            pending[task] = key, float(stamp)
        else:
            _check(action in ("retire", "cancel") and task in pending, "incomplete chained task")
            start_key, start = pending.pop(task)
            _check(key == start_key and float(stamp) >= start, "changed chained worker identity")
            if action == "cancel":
                attempts = cancelled.setdefault(task, [])
                _check(len(attempts) < 2, "too many chained retries")
                attempts.append((key, start, float(stamp)))
            else:
                finished[task] = (mapping.groups(), start, float(stamp))
    _check(not pending and finished.keys() == set(range(2 * count)), "incomplete chained inventory")
    return events, finished, cancelled


def join_chain(root, output, coordinator, lines, admission, modules, hashes):
    """Read only files beneath the explicitly supplied compiler output directory."""
    root = Path(root).resolve()
    _check(coordinator and modules and all("backend_route" in m for m in modules.values()),
           "expected anchored deferred backend timings")
    stem = Path(output).name
    state = f"{stem}.pcc-codegen-plan.state.{coordinator}"
    folder = f"{stem}.pcc-pco.{coordinator}"
    count = len(modules)
    plan = _file(root, f"{stem}.pcc-codegen-plan").read_bytes()
    hashes["codegen_plan"] = hashlib.sha256(plan).hexdigest()
    header = plan.decode().splitlines()
    _check(len(header) >= 8 and header[:3] == [
        "pcc.frontend-codegen-plan.v2", output.rpartition("/")[0] + "/pcc1", output,
    ] and header[5:8] == [
        output + ".pcc-codegen-plan.internal-inputs", f"{output}.pcc-pco.{coordinator}", str(count),
    ], "codegen plan and stage disagree")
    hashes["worker_compiler"] = _digest(_file(root, "pcc1"))
    hashes["compiled_image"] = _digest(_file(root, stem))
    events, tasks, cancelled = _events(lines, admission, count)
    manifest = _file(root, f"{stem}.pcc-codegen-plan.internal-inputs").read_bytes()
    hashes["link_input_manifest"] = hashlib.sha256(manifest).hexdigest()
    ordered = [f"PCO\t{output}.pcc-pco.{coordinator}/module_{i}.direct.pco" for i in range(count)]
    _check(manifest.decode().splitlines() == ["pcc.macho-internal-inputs.v1", str(count), *ordered],
           "link input order or object set mismatch")
    trace = _file(root, f"{state}/manifests/worker_0.manifest.chained-admission.tsv").read_bytes()
    hashes["chained_admission"] = hashlib.sha256(trace).hexdigest()
    # A budget backoff describes the pool. It has no corresponding child.
    recorded = [tuple(row.split("\t")[:3]) for row in trace.decode().splitlines()]
    _check([event for event in recorded if event != ("backoff", "-1", "0")] == events,
           "chained trace and stderr disagree")
    cutoff = max(tasks[i][2] for i in range(count))
    first = min(row[1] for row in tasks.values())
    for attempts in cancelled.values():
        first = min(first, attempts[0][1])
    seen = set()
    receipts = hashlib.sha256()
    for i in range(count):
        (index, name), start, end = tasks[i]
        (size,), be_start, be_end = tasks[i + count]
        _check(name in modules and name not in seen and str(modules[name]["index"]) == index
               and int(index) < count,
               "ambiguous chained module")
        seen.add(name)
        _check(be_start >= end, "emission started before frontend retired")
        raw = _file(root, f"{state}/results/worker_{i}.tsv").read_bytes()
        receipts.update(hashlib.sha256(raw).digest())
        fields = raw.decode().rstrip("\n").split("\t")
        item = f"module_{index}.direct"
        _check(len(fields) == 12 and fields[:3] == ["OK", index, name]
               and fields[10:] == ["PIDX", f"{output}.pcc-pco.{coordinator}/{item}.pidx"],
               "worker result mismatch")
        pidx = _file(root, f"{folder}/{item}.pidx")
        _check(pidx.stat().st_size == int(size) > 0, "PIDX length mismatch")
        digest = _digest(pidx)
        data = _file(root, f"{folder}/{item}.pco").read_bytes()
        row = modules[name]
        for task, side in ((i, "frontend"), (i + count, "backend")):
            attempts = cancelled.get(task, ())
            row[side + "_cancelled_ms"] = round(sum(end - begin for _, begin, end in attempts) * 1000)
            row[side + "_cancellations"] = len(attempts)
        row.update(frontend_task=i, backend_task=i + count,
                   frontend_task_ms=round((end - start) * 1000),
                   backend_task_ms=round((be_end - be_start) * 1000),
                   backend_start_ms=round((be_start - first) * 1000),
                   after_frontend_ms=round(max(0, be_end - max(be_start, cutoff)) * 1000),
                   pidx_sha256=digest, pidx_bytes=int(size), pco_bytes=len(data),
                   pco_sha256=hashlib.sha256(data).hexdigest(), **_object_sizes(data))
    hashes["worker_result_digests"] = receipts.hexdigest()
    return round((max(t[2] for t in tasks.values()) - cutoff) * 1000)


def trial_link_manifest(root, stage, *, archive, module, replay, candidate, candidate_sha256):
    """Return a single-module variant of an already checked Darwin Stage2 link.

    Recheck the original inputs and an independent replay of the selected
    worker before substituting one PCO. Call again after linking. The caller
    checks source isolation, the module interface and actual execution.
    """
    root = Path(root).resolve(strict=True)
    identity, evidence = stage["identity"], stage["evidence_sha256"]
    rows = stage["chained_emission"]["modules"]
    count = len(rows)
    _check(identity["target"] == "arm64-apple-darwin" and identity["backend"] == "self"
           and count == identity["multi_files"] > 0, "expected complete Darwin self build")
    _check(stage["worker_window"]["attempts"] == {"retire": 2 * count}
           and all(row["fallback_records"] == 0 and row["route"] == "indexed-sidecar"
                   and row["backend_route"] == "indexed-deferred-sidecar" for row in rows),
           "need one clean PIDX and PCO handoff per module")
    _check(_digest(_file(root, "pcc1")) == evidence["worker_compiler"] == identity["image_sha256"]
           == evidence["compiled_image"] == _digest(_file(root, "pcc2"))
           and _digest(Path(archive)) == identity["runtime_sha256"], "compiler or runtime drift")
    plan = _file(root, "pcc2.pcc-codegen-plan")
    manifest = _file(root, "pcc2.pcc-codegen-plan.internal-inputs")
    _check(_digest(plan) == evidence["codegen_plan"]
           and _digest(manifest) == evidence["link_input_manifest"], "changed plan or link inputs")
    header = plan.read_text().splitlines()
    _check(len(header) >= 8 and header[:4] == [
        "pcc.frontend-codegen-plan.v2", str(root / "pcc1"), str(root / "pcc2"), str(archive),
    ] and header[5] == str(manifest) and header[7] == str(count), "plan identity mismatch")
    folder = Path(header[6])
    _check(folder.parent == root and folder.resolve() == folder
           and re.fullmatch(r"pcc2\.pcc-pco\.[0-9]+", folder.name), "invalid object directory")
    slots = {row["index"]: row for row in rows}
    _check(set(slots) == set(range(count)) and all(type(i) is int for i in slots)
           and len({row["module"] for row in rows}) == count, "ambiguous module inventory")
    indices = [i for i, row in slots.items() if row["module"] == module]
    _check(len(indices) == 1, "missing selected module")
    selected = indices[0]
    lines = manifest.read_text().splitlines()
    paths = [folder / f"module_{i}.direct.pco" for i in range(count)]
    _check(lines == ["pcc.macho-internal-inputs.v1", str(count), *("PCO\t" + str(p) for p in paths)],
           "changed link order")
    for i, path in enumerate(paths):
        _check(not path.is_symlink() and _digest(path) == slots[i]["pco_sha256"],
               f"changed object at index {i}")
    original = paths[selected]
    row = slots[selected]
    _check(_digest(original.with_suffix(".pidx")) == row["pidx_sha256"]
           and _digest(replay.with_suffix(".pidx")) == row["pidx_sha256"]
           and _digest(replay) == row["pco_sha256"], "baseline worker did not reproduce the handoff")
    _check(candidate.is_absolute() and candidate.resolve() == candidate
           and not candidate.is_relative_to(root) and candidate.name == original.name
           and not any(c in str(candidate) for c in "\r\n\t")
           and candidate.stat().st_size > 0
           and _digest(candidate) == candidate_sha256 != row["pco_sha256"], "invalid trial object")
    lines[2 + selected] = "PCO\t" + str(candidate)
    return "\n".join(lines) + "\n"


def deferred_link(lines):
    """native_deferred._codegen links once after all chained workers retire."""
    link = []
    for line in lines:
        if line.startswith("pcc coarse phase scope=coordinator phase=artifact_link "):
            link.append(dict(re.findall(r"(\w+)=(\S+)", line)))
        elif link and line.startswith("pcc frontend admission "):
            raise ValueError("deferred link overlaps admission")
    if not link:
        return None
    _check([r["event"] for r in link] == ["begin", "complete"]
           and all(r["clock_ok"] == "1" and r["parent"] == "none" for r in link),
           "incomplete or mixed deferred link")
    end = link[1]
    _check(end["duration_ns"].isdecimal(), "invalid link duration")
    result = {"wall_ms": round(int(end["duration_ns"]) / 1e6), "allocations": None}
    if (end.get("gc_scope") == "process" and end.get("gc_available") == "1"
            and end.get("gc_wide_delta_ok") == end.get("gc_event_delta_ok") == "1"):
        _check(end["gc_allocations_delta"].isdecimal(), "invalid link allocation count")
        result["allocations"] = int(end["gc_allocations_delta"])
    return result


def host_handoffs(directory, output, count, worker_ms, hashes):
    """Read the split host pool's interleaved FE/BE tasks and terminal RSS receipts."""
    import json
    import math

    root = Path(directory).resolve()
    trace = _file(root, "worker_0.manifest.indexed-stages.tsv").read_bytes()
    hashes["indexed_admission"] = hashlib.sha256(trace).hexdigest()
    starts, completed, pids = {}, {}, {}
    occupancy = {}
    first = previous = None
    backoffs = 0
    for ordinal, line in enumerate(trace.decode().splitlines()):
        action, task, pid, reserved, _, peak, stamp = line.split("\t")
        stamp = float(stamp)
        if first is None:
            first = previous = stamp
        _check(math.isfinite(stamp) and stamp >= previous >= 0, "bad indexed clock")
        width = len(starts)
        occupancy[width] = occupancy.get(width, 0) + stamp - previous
        previous = stamp
        if (action, task, pid) == ("backoff", "-1", "0"):
            backoffs += 1
            continue
        task = int(task)
        _check(0 <= task < 2 * count and pid.isdecimal() and int(pid) > 0, "bad indexed task")
        if action in ("start", "calibrate"):
            _check(task not in starts and task not in completed and int(reserved) >= 0,
                   "duplicate indexed task")
            _check(task % 2 == 0 or task - 1 in completed, "backend before frontend")
            starts[task] = pid, stamp, int(reserved), ordinal
        else:
            _check(action == "retire" and task in starts, "expected completed indexed task")
            owner, start, demand, begin = starts.pop(task)
            _check(owner == pid and int(peak) > 0, "invalid task retirement")
            completed[task] = (round((stamp - start) * 1000), demand, int(peak), begin, ordinal)
            if task % 2:
                _check(pid not in pids, "ambiguous indexed backend PID")
                pids[pid] = task
    _check(not starts and first is not None and len(completed) == 2 * count
           and round((previous - first) * 1000) <= worker_ms + 1, "incomplete host task inventory")

    evidence = hashlib.sha256()
    rows = {}
    targets = set()
    folders = set()
    for index in range(count):
        stem = f"module_{index}.direct"
        raw = [_file(root, stem + suffix).read_bytes()
               for suffix in (".pidx.request.json", ".pco.receipt.json", ".pco.rss")]
        for data in raw:
            evidence.update(hashlib.sha256(data).digest())
        request, receipt = json.loads(raw[0]), json.loads(raw[1])
        profile = raw[2].decode().splitlines()
        _check(request["schema"] == "pcc.indexed-handoff.request.v1"
               and receipt["schema"] == "pcc.indexed-handoff.receipt.v1"
               and type(request["index"]) is int and request["index"] == index
               and request["module"] and request["module"] not in rows and request["target"]
               and all(re.fullmatch("[0-9a-f]{64}", receipt[key])
                       for key in ("pidx_sha256", "output_sha256", "backend_token"))
               and receipt["request_sha256"] == hashlib.sha256(raw[0]).hexdigest(),
               "invalid host handoff binding")
        path = request["output_path"]
        _check(re.fullmatch(re.escape(output) + r"\.pcc-pco\.\d+/" + re.escape(stem) + r"\.pco", path),
               "wrong host object path")
        folders.add(Path(path).parent)
        targets.add(request["target"])
        _check(len(profile) == 6 and profile[0] == "pcc.worker-resource.v2" and profile[2] == "complete"
               and profile[5] == receipt["backend_token"] and profile[1] in pids
               and 0 < int(profile[3]) <= int(profile[4]), "invalid host resource receipt")
        task = pids.pop(profile[1])
        elapsed, demand, peak, begin, end = completed[task]
        _check(peak >= int(profile[4]), "worker peak exceeds admission peak")
        rows[request["module"]] = {
            "module": request["module"], "index": index, "requested_passes": request["passes"],
            "frontend_task": task - 1, "backend_task": task,
            "admission_order": begin, "retirement_order": end,
            "frontend_task_ms": completed[task - 1][0], "backend_task_ms": elapsed,
            "reserved_at_start_bytes": demand, "peak_bytes": peak,
            "pidx_sha256": receipt["pidx_sha256"], "pco_sha256": receipt["output_sha256"],
        }
    _check(len(folders) == len(targets) == 1 and not pids, "mixed host artifacts")
    hashes["host_handoff_digests"] = evidence.hexdigest()
    return {
        "target": targets.pop(), "backoff_events": backoffs,
        "span_ms": round((previous - first) * 1000),
        "wall_ms_by_active_workers": {str(k): round(v * 1000) for k, v in occupancy.items()},
        "modules": sorted(rows.values(), key=lambda m: -m["reserved_at_start_bytes"]),
    }


def _indexed_shape(path, expected, target):
    """Read only the v1 PIDX header and bind it to both stages' matching digest."""
    import json
    from pcc.backend.self_backend_indexed_codec import _ARENA_FIELDS

    with path.open("rb") as stream:
        _check(stream.readline(32) == b"PCCIDXMOD1\n", "invalid PIDX magic")
        size = int(stream.readline(32))
        _check(0 < size <= 512 * 1024 * 1024, "invalid PIDX header length")
        header = json.loads(stream.read(size))
        prefix = stream.tell()
        stream.seek(0)
        _check(hashlib.file_digest(stream, "sha256").hexdigest() == expected, "changed PIDX")
    _check(header["schema"] == "pcc.self-backend.indexed-module.v1"
           and header["scalar_width"] == 8 and header["triple"] == target, "unexpected PIDX format")
    names = [name for name, _, _ in _ARENA_FIELDS]
    shape = [size, len(header["functions"]), len(header["globals"])] + [0] * (2 * len(names))
    for function in header["functions"]:
        pairs = function["arenas"]
        _check([name for name, _ in pairs] == names, "PIDX arena order differs")
        for i, (_, count) in enumerate(pairs):
            _check(type(count) is int and count >= 0, "invalid PIDX arena size")
            shape[3 + 2*i] += count
            shape[4 + 2*i] = max(shape[4 + 2*i], count)
    _check(sum(shape[3::2]) == header["total_scalars"]
           and prefix + 8 * header["total_scalars"] == path.stat().st_size, "PIDX payload size differs")
    return shape


def replay_host_prior(host, backend, directory):
    """Check the v3 forecast exactly before screening v4 at the recorded task order."""
    from pcc.frontends.python import worker_resource_plan as policy

    root = Path(directory).resolve()
    _check(host["target"] == "arm64-apple-darwin", "host prior replay requires Darwin arm64")
    events = {}
    for row in host["modules"]:
        be = backend[row["module"]]
        _check(row["pidx_sha256"] == be["pidx_sha256"], "host and native PIDX differ")
        path = _file(root, f"module_{be['index']}.direct.pidx")
        shape = _indexed_shape(path, row["pidx_sha256"], host["target"])
        events[row["admission_order"]] = (True, row, shape, be["pidx_bytes"])
        events[row["retirement_order"]] = (False, row, shape, be["pidx_bytes"])
    history = {3: [], 4: []}
    result = {}
    for order in sorted(events):
        start, row, shape, size = events[order]
        name = row["module"]
        if start:
            result[name] = {"module": name, "padded_peak": policy.peak_reservation(row["peak_bytes"])}
        for version, observations in history.items():
            task = {"class": repr(row["requested_passes"]), "inputs": shape, "input_ready": True,
                    "prior_input_bytes": size, "estimate_bytes": 0,
                    "startup_prior_model": f"host-indexed-backend-v{version}"}
            if start:
                forecast = policy.estimated_task_bytes(task, observations)
                if version == 3:
                    _check(forecast == row["reserved_at_start_bytes"], f"v3 forecast differs for {name}")
                result[name][f"v{version}"] = forecast
            else:
                observations.append(policy.completed_task_observation(task, row["peak_bytes"]))
    return {
        "modules": sorted(result.values(), key=lambda row: -row["v3"]),
        "below_padded_peak": {v: sum(r[v] < r["padded_peak"] for r in result.values())
                              for v in ("v3", "v4")},
        "scope": "Recorded admission order and peaks. No change to scheduling or measured wall time.",
    }
