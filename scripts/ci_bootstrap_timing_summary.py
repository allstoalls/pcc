"""Optional bounded host-only numeric evidence from an admitted Linux bootstrap.

This is an observer of the existing terminal owner guard, not a compiler
instrument, a qualification receipt, or proof of an unfinished phase's time.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import tempfile

_TARGETS = {
    "linux-x86_64": "x86_64-unknown-linux-gnu",
    "linux-aarch64": "aarch64-unknown-linux-gnu",
}
_STAGES = (2, 3)
_SCAN_BYTES = 128 * 1024 * 1024
_LINE_BYTES = 8192
_EVENT_LIMIT = 250000
_PROCESS_LIMIT = 4096
_MODULE_LIMIT = 8192
_GUARD_BYTES = 4 * 1024 * 1024
_OUTPUT_BYTES = 256 * 1024
_DAY_MS = 86_400_000
_DAY_NS = _DAY_MS * 1_000_000
_TEXT = re.compile(r"[A-Za-z0-9_.]{1,160}", re.ASCII)
_HEX = re.compile(r"[0-9a-f]+", re.ASCII)
_DECIMAL = re.compile(r"[0-9]{1,19}", re.ASCII)

# Intentionally explicit subset: unknown names are rejected, never exported.
_PIPELINE = frozenset((
    "compile_python_total", "compile_python_multi_total",
    "collect_relative_module_closure", "filter_ir_scaffold_closure",
    "expand_native_extension_module_object_ports", "expand_required_native_builtin_providers",
    "validate_package_site_abi", "order_module_inits", "frontend_imports",
    "build_closed_world_context", "expand_recursive_stdlib", "ensure_runtime",
    "export_worker_ast_write", "export_worker_reexport_scan", "export_worker_owned_metadata",
    "export_worker_dependencies", "export_worker_function_objects", "export_worker_native_wire",
    "export_worker_reexport_wire", "summary_worker_exports_read",
    "multi_frontend_codegen_parallel", "multi_frontend_codegen_manifests",
    "multi_frontend_codegen_safe_workers", "multi_frontend_codegen_guarded_workers",
    "multi_frontend_codegen_oversized_workers", "multi_frontend_codegen_result_read",
    "multi_frontend_export_parallel", "multi_frontend_ir_cache_lookup",
    "multi_frontend_ir_cache_wait", "multi_frontend_kept_objects_read",
    "multi_frontend_kept_objects_store", "link_self_backend_ir_texts",
    "link_self_emit_objects_native", "link_self_native_emit_safe_workers",
    "link_self_native_split_workers", "link_self_write_object_inputs",
    "link_self_prepare_object_emit", "link_self_object_emit_subprocess",
    "link_self_read_object_results", "link_self_direct_asm_write",
    "link_self_direct_asm_driver", "link_native",
    "multi_parse_and_lift", "multi_type_infer", "multi_codegen_layer1",
))
# Exact 16-slot report source order; child slots remain separate.
_TOP = ("frontend_generate_ns", "frontend_release_pre_ns", "backend_call_inclusive_ns",
        "frontend_release_post_ns", "object_assemble_ns", "object_encode_ns", "object_write_ns")
_PARENTS = {
    "prepare_verify_ns": "backend_call_inclusive_ns",
    "prepare_layout_ns": "backend_call_inclusive_ns",
    "stackmap_plan_ns": "backend_call_inclusive_ns",
    "function_emit_inclusive_ns": "backend_call_inclusive_ns",
    "backend_finalize_ns": "backend_call_inclusive_ns",
    "function_setup_ns": "function_emit_inclusive_ns",
    "assembly_parse_ns": "object_assemble_ns",
    "assembly_measure_ns": "object_assemble_ns",
    "assembly_emit_finalize_ns": "object_assemble_ns",
}
_BUCKETS = _TOP + tuple(_PARENTS)
_ROUTES = frozenset(("indexed-sidecar", "indexed-assembly", "indexed-native-sections",
                     "indexed-sidecar-backend", "indexed-deferred-sidecar"))
# Fixed scope/phase/parent tuples from the ordinary coarse emitters.
_COARSE = {
    ("coordinator", phase): parent for phase, parent in (
        ("result_read", "none"), ("runtime_verify", "none"), ("artifact_link", "none"),
        ("elf_stage_inputs", "artifact_link"), ("elf_link_image", "artifact_link"),
        ("elf_image_select_inputs", "elf_link_image"), ("elf_image_classify_layout", "elf_link_image"),
        ("elf_image_allocate_copy", "elf_link_image"), ("elf_image_resolve_relocate", "elf_link_image"),
        ("elf_image_finalize", "elf_link_image"), ("elf_verify_inputs", "artifact_link"),
        ("elf_write_image", "artifact_link"), ("macho_stage_inputs", "artifact_link"),
        ("macho_prepare_inputs", "artifact_link"), ("macho_prepare_validate", "macho_prepare_inputs"),
        ("macho_prepare_archives", "macho_prepare_inputs"), ("macho_prepare_merge", "macho_prepare_inputs"),
        ("macho_merge_inputs", "macho_prepare_merge"), ("macho_merge_stackmaps", "macho_prepare_merge"),
        ("macho_merge_final_view", "macho_prepare_merge"), ("macho_link_image", "artifact_link"),
        ("macho_sign", "macho_link_image"), ("macho_verify_signature", "artifact_link"),
        ("macho_write_image", "artifact_link"), ("executable_publish", "artifact_link"),
        ("artifact_cleanup", "none"),
        ("deferred_workers", "none"), ("deferred_result_validate", "none"),
        ("deferred_manifest_write", "none"), ("deferred_link_call", "none"),
    )
}
_COARSE.update({("backend_finalize", phase): "backend_finalize" for phase in
                ("prepare", "layout", "stackmaps", "unwind", "dwarf", "sections")})
_COARSE.update({("backend_finalize", phase): "prepare" for phase in (
    "typed_validate", "typed_peephole_validate", "typed_forward_adjacent_stack_store_load",
    "typed_forward_one_intervening_stack_store_load", "typed_fold_zero_store_source",
    "typed_fold_mov_store_source", "typed_fold_zero_compare_immediate",
    "typed_fold_mov_compare_source", "typed_fold_mov_zero_branch_source",
    "typed_fold_mov_arith_self_update", "typed_fold_scratch_def_into_move",
    "typed_fold_mov_mov_chain", "typed_fold_zero_test_branch", "typed_fold_forwarded_cset_branch",
    "typed_fold_cset_zero_branch", "typed_drop_dead_cset_branch_stores",
    "typed_fold_sign_extending_load", "typed_cfg_proofs", "typed_thread_trampoline_branches",
    "typed_fold_cond_branch_to_fallthrough", "typed_drop_fallthrough_uncond_branches",
    "typed_drop_unreferenced_empty_local_labels", "typed_elide_dead_tlv_resolver_saves",
    "typed_pair_adjacent_aarch64_64bit_memory_ops", "typed_drop_loop_separator_nops", "typed_publish",
)})
_COARSE.update({("assembly", phase): "object_assemble" for phase in
                ("assembly_parse", "assembly_measure", "assembly_emit_finalize")})
_COARSE.update({("x86_backend", phase): "backend_call" for phase in
                ("prepare_verify", "prepare_layout", "target_memory_passes", "module_setup",
                 "function_loop", "finalize")})
_COARSE.update({("aarch64_prepare", phase): "prepare" for phase in
                ("retire_emission", "metadata_labels", "typed_prepare")})
_PREFIXES = (b"pcc pipeline phase ", b"pcc indexed phase totals ", b"pcc coarse phase ")


class _BadRecord(ValueError):
    pass


def _fields(line, prefix):
    values = {}
    try:
        for token in line[len(prefix):].decode("ascii").split(" "):
            key, sep, value = token.partition("=")
            if not sep or not key or not value or key in values:
                raise _BadRecord
            values[key] = value
    except UnicodeError:
        raise _BadRecord from None
    return values


def _number(value, upper):
    if not _DECIMAL.fullmatch(value):
        raise _BadRecord
    n = int(value)
    if n > upper:
        raise _BadRecord
    return n


def _regular_signature(st):
    if not stat.S_ISREG(st.st_mode):
        raise OSError("not regular")
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _open_regular(path, *, dir_fd=None):
    # This observer is limited to Linux POSIX receipts. Never follow a leaf
    # symlink, FIFO or special file even if replaced between lstat and open.
    before = _regular_signature(os.stat(path, dir_fd=dir_fd, follow_symlinks=False))
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    try:
        if _regular_signature(os.fstat(fd)) != before:
            raise OSError("changed before open")
        return os.fdopen(fd, "rb"), before
    except BaseException:
        os.close(fd)
        raise


def _stable_after(stream, path, signature):
    return (_regular_signature(os.fstat(stream.fileno())) == signature
            and _regular_signature(path.lstat()) == signature)


def _canonical_stage(root, stage):
    # Fixed relative path only; disallow symlink/non-directory components.
    path = Path(root)
    for piece in ("build", "platform-bootstrap", "gc0"):
        path = path / piece
        try:
            if not stat.S_ISDIR(path.lstat().st_mode):
                raise OSError("not an owned directory")
        except FileNotFoundError:
            pass
    return path / ("stage%d.log" % stage)


def fresh_stages(root, platform):
    """Snapshot absence only, before the existing guarded child is launched.

    No source or artifact mutation. A preexisting or uninspectable file
    cannot be claimed as a fresh log even if its name matches.
    """
    if platform not in _TARGETS or not hasattr(os, "O_NOFOLLOW"):
        return {}
    result = {}
    for stage in _STAGES:
        try:
            path = _canonical_stage(root, stage)
            try:
                path.lstat()
            except FileNotFoundError:
                result[stage] = True
            else:
                result[stage] = False
        except OSError:
            result[stage] = False
    return result


def _union(intervals):
    intervals.sort()
    total = 0
    first = last = None
    for start, end in intervals:
        if first is None:
            first, last = start, end
        elif start > last:
            total += last - first
            first, last = start, end
        else:
            last = max(last, end)
    return total if first is None else total + last - first


class _Numeric:
    def __init__(self, target):
        self.target = target
        self.processes = set()
        self.intervals = defaultdict(list)
        self.modules = set()
        self.worker_count = defaultdict(int)
        self.worker_sums = {key: 0 for key in _BUCKETS}
        self.coarse = defaultdict(lambda: [0, 0, 0, 0])
        self.rejected = 0
        self.duplicate_modules = 0
        self.incomplete_workers = 0
        self.limit = False

    def add(self, prefix, line):
        try:
            fields = _fields(line, prefix)
            if prefix == _PREFIXES[0]:
                if set(fields) != {"pid", "name", "start_ms", "end_ms", "elapsed_ms"}:
                    raise _BadRecord
                name = fields["name"]
                if name not in _PIPELINE:
                    raise _BadRecord
                pid = _number(fields["pid"], (1 << 63) - 1)
                start = _number(fields["start_ms"], (1 << 63) - 1)
                end = _number(fields["end_ms"], (1 << 63) - 1)
                elapsed = _number(fields["elapsed_ms"], _DAY_MS)
                if not pid or end - start != elapsed:
                    raise _BadRecord
                if pid not in self.processes and len(self.processes) == _PROCESS_LIMIT:
                    self.limit = True
                    return
                self.processes.add(pid)
                self.intervals[(pid, name)].append((start, end))
            elif prefix == _PREFIXES[1]:
                if set(fields) != {"module", "target", "route", "codegen_complete", "clock_ok", *_BUCKETS}:
                    raise _BadRecord
                if (not _TEXT.fullmatch(fields["module"])
                        or fields["codegen_complete"] not in ("0", "1")
                        or fields["clock_ok"] not in ("0", "1")):
                    raise _BadRecord
                values = {key: _number(fields[key], _DAY_NS) for key in _BUCKETS}
                if fields["codegen_complete"] != "1" or fields["clock_ok"] != "1":
                    self.incomplete_workers += 1
                    return
                if fields["target"] != self.target or fields["route"] not in _ROUTES:
                    raise _BadRecord
                # Do not use a raw module label in a receipt. A duplicate
                # route+label may be genuine repeated work; mark ambiguity
                # and exclude the duplicate from the observed-first sums.
                key = hashlib.sha256((fields["route"] + "\0" + fields["module"]).encode("ascii")).digest()
                if key in self.modules:
                    self.duplicate_modules += 1
                    return
                if len(self.modules) == _MODULE_LIMIT:
                    self.limit = True
                    return
                self.modules.add(key)
                self.worker_count[fields["route"]] += 1
                for name, value in values.items():
                    self.worker_sums[name] += value
            else:
                scope, phase = fields.get("scope"), fields.get("phase")
                if (scope, phase) not in _COARSE or fields.get("parent") != _COARSE[(scope, phase)]:
                    raise _BadRecord
                event, ok = fields.get("event"), fields.get("clock_ok")
                if event not in ("begin", "complete") or ok not in ("0", "1"):
                    raise _BadRecord
                required = {"scope", "phase", "parent", "event", "clock_ok"}
                if scope != "coordinator":
                    required.add("module")
                    if not _TEXT.fullmatch(fields.get("module", "")):
                        raise _BadRecord
                # The ordinary coordinator emits a fixed unavailability flag.
                # No telemetry/detail keys or values are accepted or copied.
                elif "gc_available" in fields:
                    required.add("gc_available")
                    if fields["gc_available"] != "0":
                        raise _BadRecord
                duration = 0
                if event == "complete" and ok == "1":
                    required.add("duration_ns")
                    duration = _number(fields.get("duration_ns", ""), _DAY_NS)
                if set(fields) != required:
                    raise _BadRecord
                row = self.coarse[(scope, phase)]
                if event == "begin":
                    row[0] += 1
                elif ok == "1":
                    row[1] += 1
                    row[3] += duration
                if ok == "0":
                    row[2] += 1
        except _BadRecord:
            self.rejected += 1

    def summary(self):
        pipeline = {}
        for (_, name), intervals in self.intervals.items():
            row = pipeline.setdefault(name, {
                "completed_records": 0, "observed_processes": 0,
                "sum_process_interval_union_ms": 0, "max_single_process_interval_union_ms": 0,
            })
            union = _union(intervals)
            row["completed_records"] += len(intervals)
            row["observed_processes"] += 1
            row["sum_process_interval_union_ms"] += union
            row["max_single_process_interval_union_ms"] = max(row["max_single_process_interval_union_ms"], union)
        return {
            "pipeline_completed_interval_observations": pipeline,
            "pipeline_process_count": len(self.processes),
            "worker_first_observed_complete_by_route": dict(self.worker_count),
            "worker_first_observed_top_level_ns": {k: self.worker_sums[k] for k in _TOP},
            "worker_first_observed_inclusive_children_ns": {
                k: {"parent": parent, "ns": self.worker_sums[k]} for k, parent in _PARENTS.items()
            },
            "worker_incomplete_or_invalid_clock_reports": self.incomplete_workers,
            "worker_duplicate_identity_reports": self.duplicate_modules,
            "coarse_observed": {
                scope + "." + phase: {"parent": _COARSE[(scope, phase)],
                    "begin_records": row[0], "valid_completed_records": row[1],
                    "clock_invalid_records": row[2], "sum_completed_inclusive_ns": row[3]}
                for (scope, phase), row in self.coarse.items()
            },
            "rejected_known_prefix_records": self.rejected,
            "record_storage_limit_reached": self.limit,
        }


def _open_stage(root, stage):
    # Open the fixed directory chain relative to a known root descriptor.
    # No parent symlink may redirect a scan to an arbitrary other file.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open(root, flags)
    try:
        for piece in ("build", "platform-bootstrap", "gc0"):
            child = os.open(piece, flags, dir_fd=directory)
            os.close(directory)
            directory = child
        return _open_regular("stage%d.log" % stage, dir_fd=directory)
    finally:
        os.close(directory)


def _scan(root, stage, target):
    path = _canonical_stage(root, stage)
    stream, signature = _open_stage(root, stage)
    with stream:
        totals = _Numeric(target)
        read = events = oversize = 0
        dropping = truncated = False
        while read < _SCAN_BYTES and events < _EVENT_LIMIT and not totals.limit:
            chunk = stream.readline(min(_LINE_BYTES + 1, _SCAN_BYTES - read))
            if not chunk:
                break
            read += len(chunk)
            if dropping or len(chunk) > _LINE_BYTES:
                if not dropping:
                    oversize += 1
                dropping = not chunk.endswith(b"\n")
                continue
            if not chunk.endswith(b"\n"):
                truncated = True
                break
            line = chunk.rstrip(b"\r\n")
            for prefix in _PREFIXES:
                if line.startswith(prefix):
                    events += 1
                    totals.add(prefix, line)
                    break
        stable = _stable_after(stream, path, signature)
        if not stable:
            raise OSError("changed during read")
    scan_complete = (read == signature[2] and not truncated and not dropping)
    return {"status": "OBSERVED" if events else "NO_RECOGNIZED_RECORDS",
            "stage_completion": "NOT_ESTABLISHED", "scan_complete": scan_complete,
            "scan_bytes": read, "input_bytes": signature[2],
            "recognized_records": events, "oversize_lines": oversize,
            "trailing_partial_or_truncated": truncated or dropping or read < signature[2],
            "ambiguous_or_partial": (not scan_complete or bool(oversize or totals.rejected
                                     or totals.duplicate_modules or totals.incomplete_workers
                                     or totals.limit or any(row[0] != row[1] or row[2]
                                                            for row in totals.coarse.values()))),
            **totals.summary()}


def _hex(value, size):
    return type(value) is str and len(value) == size and _HEX.fullmatch(value) is not None


def _read_guard(path, expected_hash):
    stream, signature = _open_regular(path)
    with stream:
        raw = stream.read(_GUARD_BYTES + 1)
        if (len(raw) > _GUARD_BYTES or len(raw) != signature[2]
                or not _stable_after(stream, path, signature)
                or hashlib.sha256(raw).hexdigest() != expected_hash):
            raise OSError("guard receipt unavailable")
    return json.loads(raw)


def _atomic_write(path, data):
    raw = (json.dumps(data, sort_keys=True, indent=2) + "\n").encode("utf-8")
    if len(raw) > _OUTPUT_BYTES or path.exists() or path.is_symlink():
        return
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent,
                                         prefix=".stage-timing-summary.", delete=False) as file:
            temporary = Path(file.name)
            file.write(raw)
        # Publish complete bytes without replacing a prior receipt even if
        # an unexpected writer appears between the existence check and link.
        os.link(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def retain(root, out, source, producer, manifest_sha, guard_path, guard_sha,
           command, timeout, platform, fresh):
    """Best-effort sidecar; never alter a guard failure or qualify a stage."""
    try:
        if (platform not in _TARGETS or set(fresh) != set(_STAGES)
                or not _hex(source.get("commit"), 40) or not _hex(source.get("source_sha256"), 64)
                or source.get("clean_commit") is not True or producer.get("sha") != source["commit"]
                or type(producer.get("run_id")) is not int or producer["run_id"] <= 0
                or type(producer.get("run_attempt")) is not int or producer["run_attempt"] <= 0
                or producer.get("repository") != "allstoalls/pcc"
                or not _hex(manifest_sha, 64) or not _hex(guard_sha, 64)):
            return
        guard = _read_guard(Path(guard_path), guard_sha)
        status = guard.get("status")
        elapsed, peak = guard.get("elapsed_s"), guard.get("peak_tree_rss_bytes")
        if (guard.get("schema") != "pcc.process_tree_sample.v1"
                or guard.get("command") != command or guard.get("cwd") != str(root)
                or status not in ("COMPLETE", "TIMEOUT", "MEMORY_LIMIT")
                or type(guard.get("returncode")) is not int
                or guard.get("timeout_s") != timeout or guard.get("max_tree_rss_bytes") != 17179869184
                or type(elapsed) not in (float, int) or not math.isfinite(elapsed) or elapsed < 0
                or type(peak) is not int or peak < 0):
            return
        stages = {}
        for stage in _STAGES:
            report = {"status": "UNAVAILABLE", "stage_completion": "NOT_ESTABLISHED"}
            if fresh[stage] is True:
                try:
                    report = _scan(root, stage, _TARGETS[platform])
                except FileNotFoundError:
                    report["status"] = "MISSING"
                except Exception:
                    pass
            else:
                report["status"] = "PREEXISTING_OR_UNVERIFIED"
            stages[str(stage)] = report
        _atomic_write(Path(out) / "stage-timing-summary.json", {
            "schema": "pcc.ci.bootstrap-observed-timing.v1",
            "source_commit": source["commit"], "source_sha256": source["source_sha256"],
            "manifest_sha256": manifest_sha, "guard_result_sha256": guard_sha,
            "run_id": producer["run_id"], "run_attempt": producer["run_attempt"],
            "platform": platform, "target": _TARGETS[platform],
            "outer_guard": {"status": status, "returncode": guard["returncode"],
                            "timeout_s": timeout, "elapsed_s": elapsed, "peak_tree_rss_bytes": peak},
            "stages": stages, "qualification": "NOT_EVALUATED",
            "coverage": "OBSERVED_PREFIX_ONLY_NO_EXPECTED_WORKER_ROSTER",
            "accounting": "pipeline unions per process; workers summed wall work; coarse inclusive; never sum nested buckets",
        })
    except BaseException:
        # Optional diagnostic never substitutes for original guard outcome.
        pass
