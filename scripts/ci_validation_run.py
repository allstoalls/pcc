"""Run complete source/ABI lanes in bounded, module/group-preserving batches.

No source test is inferred PASS from collection or an absent prerequisite. Uses
the existing process-tree watchdog and durable pytest reporter; never provisions
pcc1, changes worker count, grants Rust certification, or relaxes resource caps.
"""
from __future__ import annotations

import argparse
import hashlib
from itertools import groupby
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tomllib

try:
    from . import ci_validation_owners as owners
    from .ci_failed_tests import print_failed_tests
    from .ci_test_temp import fixture_directory
except ImportError:
    import ci_validation_owners as owners
    from ci_failed_tests import print_failed_tests
    from ci_test_temp import fixture_directory

ROOT = Path(__file__).resolve().parents[1]
LANES = ("ordinary", "integration", "reference")
TIMEOUT = 90
RSS = 1073741824
DISK_FLOOR = 1073741824
COLLECTION_MODULES = 10
# The source producers and coverage reconciler omit only these upstream trees.
# Materialized inputs, including files under these prefixes, are still hashed.
SOURCE_SPARSE_PREFIXES = (
    "projects/nginx-1.28.3/",
    "projects/ChezScheme-10.4.1/",
    "projects/ocaml-5.5.2/",
    "projects/scryer-prolog-0.10.0/",
    "projects/ghc-9.14.2/",
)
REFERENCES = ROOT / "scripts/data/ci_validation_references.json"
CI_CONTRACT_MODULES = (
    "tests/python/test_compile_window_measurement.py",
    "tests/python/test_compile_window_wiring.py",
    "tests/python/test_pcc_compile_ab_tool.py",
    "tests/python/test_pcc_ci_ab_tool.py",
)


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def modules(domain, root=ROOT):
    if domain in {"cpp", "rust", "go"}:
        paths = set(root.glob(f"tests/{domain}/**/test_*.py"))
    elif domain == "java":
        paths = set(root.glob("tests/java/**/test_source*.py"))
    elif domain == "shared":
        data = json.loads((root / "scripts/data/ci_validation_shared.json").read_text())
        explicit = set(data["extra_modules"]).union(*map(set, data["groups"].values()))
        absent = sorted(path for path in explicit if not (root / path).is_file())
        if absent:
            raise ValueError("explicit shared scope disappeared: " + repr(absent))
        paths = {root / path for path in explicit}
        for pattern in data["refresh_globs"]:
            paths.update(root.glob(pattern))
    elif domain == "ci-contracts":
        # Receipt/measurement contracts have no workflow text or test_ci_ name.
        # Inventory whole modules, including platform-owned nodes, fail closed.
        absent = sorted(path for path in CI_CONTRACT_MODULES if not (root / path).is_file())
        if absent:
            raise ValueError("explicit CI contract scope disappeared: " + repr(absent))
        paths = set(root.glob("tests/test_ci_*.py"))
        paths.update(root / path for path in CI_CONTRACT_MODULES)
        paths.update(root.glob("tests/test_xdist*.py"))
        for path in root.glob("tests/**/test_*.py"):
            if ".github/workflows/" in path.read_text(encoding="utf-8"):
                paths.add(path)
    else:
        raise ValueError("unknown source validation domain")
    if not paths:
        raise ValueError("empty source validation domain")
    return sorted(path.relative_to(root).as_posix() for path in paths)


def collection_plan(files):
    """Bound collection by whole modules; never exclude an inventoried file."""
    if (not isinstance(files, list) or not files or
            any(not isinstance(path, str) or not path.endswith(".py") or
                Path(path).is_absolute() or ".." in Path(path).parts or "::" in path for path in files) or
            len(files) != len(set(files))):
        raise ValueError("invalid/duplicate collection module inventory")
    ordered = sorted(files)
    return [ordered[index:index + COLLECTION_MODULES] for index in range(0, len(ordered), COLLECTION_MODULES)]


def inventory_rows(rows, files):
    """Validate identities and retain all raw rows, including unmet gates."""
    if not isinstance(rows, list):
        raise ValueError("raw inventory rows must be a list")
    identities, nodeids = set(), set()
    for row in rows:
        if (not isinstance(row, dict) or
                not all(isinstance(row.get(key), str) and row[key]
                        for key in ("nodeid", "canonical_nodeid", "file", "function")) or
                row["file"] not in files or not row["canonical_nodeid"].startswith(row["file"] + "::") or
                row.get("lane") not in LANES or type(row.get("selected_by_repository")) is not bool or
                not isinstance(row.get("groups"), list) or
                not all(isinstance(group, str) for group in row["groups"]) or
                not isinstance(row.get("gates"), list) or
                not all(isinstance(gate, dict) for gate in row["gates"]) or
                "reference_activity" not in row):
            raise ValueError("malformed or out-of-shard raw inventory row")
        if row["canonical_nodeid"] in identities or row["nodeid"] in nodeids:
            raise ValueError("duplicate raw inventory identity")
        identities.add(row["canonical_nodeid"])
        nodeids.add(row["nodeid"])
    return rows


def summarize_collection(directory, files, code):
    """A complete collection witness is never test-execution PASS evidence."""
    paths = sorted((directory / "inventory").glob("*.json"))
    if [path.name for path in paths] != ["controller.json"]:
        raise ValueError("one controller-only collection inventory required")
    witness = json.loads(paths[0].read_text())
    if (not isinstance(witness, dict) or witness.get("collect_only") is not True or
            type(witness.get("workers")) is not int or witness["workers"] != 0 or
            witness.get("dist") != "no" or witness.get("local_schedule") != {"workers": 0, "dist": "no"} or
            witness.get("marker") != "" or witness.get("requested_modules") != files):
        raise ValueError("collection command, module manifest, or scheduling differs")
    reports = witness.get("module_reports")
    if (not isinstance(reports, list) or len(reports) != len(files) or
            any(not isinstance(row, dict) or row.get("outcome") != "passed" or
                row.get("nodeid") not in files for row in reports) or
            {row["nodeid"] for row in reports} != set(files) or witness.get("collection_anomalies") != []):
        raise ValueError("missing/duplicate/failed/skipped module or nested collection evidence")
    rows = inventory_rows(witness.get("rows"), files)
    if witness.get("raw_nodeids") != [row["canonical_nodeid"] for row in rows]:
        raise ValueError("raw collection identities and metadata rows disagree")
    if any(row["nodeid"] != row["canonical_nodeid"] for row in rows):
        raise ValueError("single-process collection changed canonical node identities")
    selected = witness.get("selected")
    if (not isinstance(selected, list) or not all(isinstance(node, str) for node in selected) or
            len(selected) != len(set(selected)) or
            set(selected) != {row["nodeid"] for row in rows if row["selected_by_repository"]}):
        raise ValueError("collection selected identities disagree with repository gate evidence")
    events = [json.loads(line) for line in (directory / "live.jsonl").read_text().splitlines()]
    if not events or any(not isinstance(event, dict) or not isinstance(event.get("event"), str) for event in events):
        raise ValueError("malformed or missing collection live evidence")
    starts = [event for event in events if event["event"] == "start"]
    finishes = [event for event in events if event["event"] == "finish"]
    collected = [event for event in events if event["event"] == "collected"]
    deselections = [event.get("nodeids") for event in events if event["event"] == "deselected"]
    if any(not isinstance(nodes, list) or not all(isinstance(node, str) for node in nodes) for nodes in deselections):
        raise ValueError("malformed collection deselection evidence")
    deselected = [node for nodes in deselections for node in nodes]
    if (len(deselected) != len(set(deselected)) or
            set(deselected) != {row["nodeid"] for row in rows if not row["selected_by_repository"]}):
        raise ValueError("collection deselection disagrees with prerequisite inventory")
    permitted = {"start", "finish", "collected", "deselected"}
    if (len(starts) != 1 or events[0] is not starts[0] or starts[0].get("collect_only") is not True or
            type(starts[0].get("maxfail")) is not int or starts[0]["maxfail"] != 0 or
            len(finishes) != 1 or events[-1] is not finishes[0] or
            len(collected) != 1 or collected[0].get("nodeids") != selected or
            any(event["event"] not in permitted for event in events)):
        raise ValueError("nonterminal, duplicate, interrupted, or executing collection evidence")
    finish = finishes[0]
    expected_code = 0 if selected else 5
    if (type(code) is not int or code != expected_code or
            type(finish.get("exitstatus")) is not int or finish["exitstatus"] != code or
            type(finish.get("testscollected")) is not int or finish["testscollected"] != len(selected) or
            type(finish.get("testsfailed")) is not int or finish["testsfailed"] != 0 or
            finish.get("shouldstop") or finish.get("shouldfail")):
        raise ValueError("collection terminal counts/exit disagree")
    return {"modules": files, "rows": rows, "selected_count": len(selected), "status": "COLLECTED_NOT_EXECUTED"}


def merge_collections(parts, files):
    plan = collection_plan(files)
    if (not isinstance(parts, list) or len(parts) != len(plan) or
            any(not isinstance(part, dict) or part.get("modules") != expected
                or part.get("status") != "COLLECTED_NOT_EXECUTED" for part, expected in zip(parts, plan))):
        raise ValueError("collection shards do not cover the exact disjoint module inventory")
    rows = [row for part in parts for row in inventory_rows(part.get("rows"), part["modules"])]
    inventory_rows(rows, files)
    if not rows:
        raise ValueError("empty raw inventory")
    return rows


def resource_exclusion_groups(config, domain):
    """Read explicit scheduling semantics, never infer them from a group name."""
    policy = config.get("tool", {}).get("pcc-ci", {}).get("group_policy", {})
    if (not isinstance(policy, dict) or
            any(scope not in {"cpp", "rust", "go", "java", "shared", "ci-contracts"}
                or not isinstance(groups, dict) or not groups
                or any(not isinstance(name, str) or not name.strip() or
                       mode != "resource-exclusion-only" for name, mode in groups.items())
                for scope, groups in policy.items())):
        raise ValueError("invalid CI xdist group policy")
    return tuple(sorted(policy.get(domain, {})))


DEFAULT_WORKERS = 6


def compile_worker_policy(config):
    """Modules whose tests start compiler workers, and their pytest workers.

    Read explicit scheduling semantics: the declared files run in their own
    batches with fewer pytest workers under the same tree guard. Six idle
    pytest workers fill most of the 1-GiB tree, so a compile worker beside
    them is refused admission (WorkerMemoryError). Other batches keep six.
    """
    policy = config.get("tool", {}).get("pcc-ci", {}).get("compile_worker_batches")
    if policy is None:
        return DEFAULT_WORKERS, ()
    files = policy.get("files") if isinstance(policy, dict) else None
    workers = policy.get("workers") if isinstance(policy, dict) else None
    if (set(policy) != {"workers", "files"} or type(workers) is not int
            or not 1 <= workers < DEFAULT_WORKERS or not isinstance(files, list) or not files
            or any(not isinstance(path, str) or not path.startswith("tests/") or not path.endswith(".py")
                   for path in files)
            or files != sorted(set(files))):
        raise ValueError("invalid CI compile-worker batch policy")
    return workers, tuple(files)


def campaign_compile_worker_policy(config, domain, lane):
    """Extend the existing narrow worker policy only for C++ integration."""
    workers, files = compile_worker_policy(config)
    extra = config.get("tool", {}).get("pcc-ci", {}).get("cpp_integration_worker_batches")
    if extra is None:
        return workers, files
    paths = extra.get("files") if isinstance(extra, dict) else None
    if (not isinstance(extra, dict) or set(extra) != {"files"} or
            not 1 <= workers < DEFAULT_WORKERS or not isinstance(paths, list) or not paths or
            any(not isinstance(path, str) or not path.startswith("tests/cpp/") or
                not path.endswith(".py") for path in paths) or
            paths != sorted(set(paths)) or set(paths) & set(files)):
        raise ValueError("invalid C++ integration compile-worker batch policy")
    if domain == "cpp" and lane == "integration":
        return workers, tuple(sorted((*files, *paths)))
    return workers, files


def batch_workers(batch, compile_files, compile_workers):
    """The pytest worker count of one planned batch."""
    files = {row["file"] for row in batch}
    if files & set(compile_files):
        return compile_workers
    return DEFAULT_WORKERS


def batches(rows, lane, *, resource_groups=(), compile_files=(), ordinary_target=250):
    """Keep modules and default groups atomic; split opted-in resources serially.

    A module/group component containing a declared compile-worker file is
    planned in batches of its own, after the ordinary ones.

    The caller must complete each guarded batch before admitting the next one.
    Resource-only groups promise no cross-module session/fixture dependency.
    Their original xdist marker remains the sole exclusion key in each batch.
    """
    if (not isinstance(resource_groups, (tuple, list)) or
            any(not isinstance(group, str) or not group.strip() for group in resource_groups) or
            len(resource_groups) != len(set(resource_groups))):
        raise ValueError("invalid resource-exclusion group declarations")
    resources = set(resource_groups)
    if resources - {group for row in rows for group in row["groups"]}:
        raise ValueError("declared resource-exclusion group absent from raw domain inventory")
    # Check even other lanes and unmet prerequisites in the frozen inventory.
    # xdist combines multiple names into a different key, breaking exclusion.
    for row in rows:
        if resources.intersection(row["groups"]) and len(row["groups"]) != 1:
            raise ValueError("resource-exclusion group must be the sole xdist group")
    selected = [row for row in rows if row["lane"] == lane and row["selected_by_repository"]]
    files = sorted({row["file"] for row in selected})
    parent = {path: path for path in files}

    def find(path):
        while parent[path] != path:
            path = parent[path]
        return path

    owner = {}
    for row in selected:
        for group in row["groups"]:
            if group in resources:
                continue
            if group in owner:
                parent[find(row["file"])] = find(owner[group])
            owner[group] = row["file"]
    components = {}
    for row in selected:
        components.setdefault(find(row["file"]), []).append(row)
    groups = sorted(components.values(), key=lambda values: min(row["file"] for row in values))
    compile_set = set(compile_files)
    target = ordinary_target if lane == "ordinary" else 10
    result = []
    for kind in (False, True):
        current = []
        for group in groups:
            if bool(compile_set & {row["file"] for row in group}) != kind:
                continue
            if current and (len(current) + len(group) > target or
                            len({row["file"] for row in current + group}) > 10):
                result.append(current)
                current = []
            current.extend(group)
        if current:
            result.append(current)
    identities = [row["canonical_nodeid"] for batch in result for row in batch]
    if len(identities) != len(set(identities)) or set(identities) != {row["canonical_nodeid"] for row in selected}:
        raise ValueError("batch union is not exact and disjoint")
    return result


# These six native-owner witnesses each compile into their own tmp_path and
# retain distinct receipts.  The xdist marker is resource exclusion, not a
# shared fixture dependency.  #678 ran the six serially in one 90s guard:
# host weakset compile 24.41s + native 59.23s exhausted the batch with the
# second node's body still unreported.  Keep the original scheduler outside
# this exact integration campaign, and fail closed if its owner set changes.
CI_CONTRACT_INTEGRATION_RESOURCE_GROUP = "worker_resource_fixtures"
CI_CONTRACT_INTEGRATION_SINGLETON_NODES = (
    "tests/python/test_ci_weakset_owners.py::test_ci_weakset_explicit_owners[weakset_order-pcc0]",
    "tests/python/test_ci_weakset_owners.py::test_ci_weakset_explicit_owners[weakset_order-pcc1]",
    "tests/python/test_ci_weakset_owners.py::test_ci_weakset_explicit_owners[dynamic_set-pcc0]",
    "tests/python/test_ci_weakset_owners.py::test_ci_weakset_explicit_owners[dynamic_set-pcc1]",
    "tests/python/test_worker_resource_plan.py::test_resource_acceptance_driver_native_five_collectors[pcc0]",
    "tests/python/test_worker_resource_plan.py::test_resource_acceptance_driver_native_five_collectors[pcc1]",
)


# #679 shared: one native C parse driver timed out beside unrelated tests;
# four simultaneous native compiler processes in the six-worker integration
# batch exceeded the unchanged 1-GiB process tree cap. These independent,
# ungrouped witnesses compile into their own tmp_path and require no shared
# fixture state; preserve all other module/group components.
# #48 (51636084066): ordinary batch-018 peaked at 1,175,818,240
# bytes while two compile subtrees lived beside six pytest workers; shared
# integration batch-014 peaked at 1,216,823,296 bytes beside two native
# compilers. The errno pcc1 singleton and JSON reference pcc1 also reported
# real compiler admission failures, before their semantic checks. Each of
# these exact ungrouped owners has independent temporary outputs. Do not
# widen any inner compiler here.
SHARED_PRESSURE_SINGLETON_NODES = {
    "ordinary": (
        "tests/python/test_elf_x86_packed_classification_lowering.py::test_exact_packed_generator_and_consumer_lower_with_owned_struct[default-inline]",
        "tests/python/test_elf_x86_packed_classification_lowering.py::test_exact_packed_generator_and_consumer_lower_with_owned_struct[legacy-frame]",
        "tests/python/test_freestanding_stdio_abi.py::test_a_long_argument_has_the_width_of_the_platform[False]",
        "tests/python/test_freestanding_stdio_abi.py::test_a_long_argument_has_the_width_of_the_platform[True]",
    ),
    "integration": (
        "tests/python/test_macho_native_symbol_rows.py::test_native_rows_match_the_generic_reader[pcc0]",
        "tests/python/test_macho_native_symbol_rows.py::test_native_rows_match_the_generic_reader[pcc1]",
        "tests/python/test_native_os_errno_errors.py::test_native_os_errors_match_cpython[pcc1]",
        "tests/python/test_owned_link_proven_relocations.py::test_native_macho_row_kernels_match_cpython[pcc0]",
        "tests/python/test_owned_link_proven_relocations.py::test_native_macho_row_kernels_match_cpython[pcc1]",
        "tests/python/test_owned_link_proven_relocations.py::test_native_text_patches_match_the_host_pass[pcc0]",
        "tests/python/test_owned_link_proven_relocations.py::test_native_text_patches_match_the_host_pass[pcc1]",
    ),
    "reference": (
        "tests/python/test_pcc_json_whole_string_paths.py::test_native_json_whole_string_paths_match_cpython[pcc0]",
        "tests/python/test_pcc_json_whole_string_paths.py::test_native_json_whole_string_paths_match_cpython[pcc1]",
    ),
}


# The remaining stdio tests are cheap, but still part of the exact file
# inventory. Keep them on the original ordered residual route.
SHARED_PRESSURE_RESIDUAL_NODES = (
    "tests/python/test_freestanding_stdio_abi.py::test_stdio_abi_outputs_are_generated_from_one_spec",
    "tests/python/test_freestanding_stdio_abi.py::test_freestanding_stdio_consumes_generated_abi_constants",
)


SHARED_SINGLETON_NODES = {
    "ordinary": (
        "tests/python/test_native_c_parse_driver.py::test_compiled_driver_builds_and_calls_native_action_table",
        *SHARED_PRESSURE_SINGLETON_NODES["ordinary"],
    ),
    "integration": (
        # Run 50495016057 batch 003 exhausted its 90s guard with the
        # generator protocol and split compiler still running. These
        # ungrouped native builds own separate temporary outputs.
        "tests/python/test_generator_inline_frame.py::test_inline_factory_preserves_python_lifetimes",
        "tests/python/test_generator_inline_frame.py::test_inline_storage_ownership_slots_across_collection",
        "tests/python/test_generator_inline_frame.py::test_inline_generator_protocol_and_cycle_collection",
        "tests/python/test_indexed_process_split_real.py::test_real_split_and_unsplit_match_complete_objects",
        "tests/python/test_native_object_fastpath.py::test_large_string_table_executes_natively[pcc1]",
        "tests/python/test_native_object_fastpath.py::test_private_link_plan_retires_graph_before_image_allocation_natively[pcc1]",
        "tests/python/test_native_object_fastpath.py::test_fixed_relocation_reads_execute_natively_under_all_collectors[pcc1]",
        "tests/python/test_native_object_fastpath.py::test_packed_relocation_native_link_executes_under_all_collectors[pcc0]",
        "tests/python/test_native_object_fastpath.py::test_packed_relocation_native_link_executes_under_all_collectors[pcc1]",
        "tests/python/test_native_object_fastpath.py::test_final_link_row_kernels_execute_natively[pcc1]",
        "tests/python/test_native_object_fastpath.py::test_native_relocation_packing_matches_the_codec",
        "tests/python/test_native_open_errno.py::test_open_errno_native_five_gc[pcc0]",
        "tests/python/test_native_open_errno.py::test_open_errno_native_five_gc[pcc1]",
        *SHARED_PRESSURE_SINGLETON_NODES["integration"],
        # Both start the admitted native compiler. Run 51303888732 already had
        # a ten-test batch of this lane at 970 of its 1024 MiB.
        "tests/python/test_native_text_buffer_compiled.py::test_receipt_pcc1_executes_current_native_text_buffer",
        "tests/python/test_pcc1_value_argument_field_abi.py::test_pcc1_value_arguments_and_nested_fields_execute",
    ),
    "reference": SHARED_PRESSURE_SINGLETON_NODES["reference"],
}


# Run 51754916067: these three already ungrouped, one-node Linux shared
# integration guards lost about 49.5MB to an otherwise idle xdist controller.
# Admission of their native compiler worker was short by 38.4MB, 176KB and
# 2.33MB respectively. Admit only these exact singleton owners through real
# controller-only pytest execution, preserving the source and guard policy.
SHARED_SERIAL_INTEGRATION_NODES = (
    "tests/python/test_native_open_errno.py::test_open_errno_native_five_gc[pcc1]",
    "tests/python/test_native_os_errno_errors.py::test_native_os_errors_match_cpython[pcc1]",
    "tests/python/test_pcc1_python_smoke.py::test_pcc1_pytest_marker_selection_matches_repo_gates",
)


# These tests select their compiler by receipt: beside it they read the two
# records scripts/run_pcc_stage1_build.py writes with the compiler it builds.
RECEIPT_COMPILER_NODES = {
    "PCC_INDEXED_EMIT_TEST_COMPILER": SHARED_SINGLETON_NODES["integration"][-2],
    "PCC_ABI_TEST_COMPILER": SHARED_SINGLETON_NODES["integration"][-1],
}


SHARED_MACOS_PACKED_LINK_NODES = (
    "tests/python/test_native_object_fastpath.py::test_packed_relocation_native_link_executes_under_all_collectors[pcc0]",
    "tests/python/test_native_object_fastpath.py::test_packed_relocation_native_link_executes_under_all_collectors[pcc1]",
)

# Everything macOS owns in this lane compiles a whole native program, so each
# test runs in a batch of its own.
SHARED_MACOS_INTEGRATION_NODES = (
    *SHARED_MACOS_PACKED_LINK_NODES,
    "tests/python/test_owned_link_driver.py::test_owned_link_driver_large_relocations_execute_natively[pcc0]",
    "tests/python/test_owned_link_driver.py::test_owned_link_driver_large_relocations_execute_natively[pcc1]",
    # These read or link the pcc runtime archive, which only this lane admits.
    "tests/python/test_macho_archive.py::test_parses_the_real_runtime_archive",
    "tests/python/test_macho_link_bodies_match_ld.py::test_every_function_body_matches_ld_r",
    "tests/python/test_macho_link_lossless.py::test_merging_runtime_members_loses_no_relocation",
    "tests/python/test_owned_dwarf_exec.py::test_real_python_source_runs_on_five_collectors_and_hits_native_breakpoint",
)


# The exact already-isolated pcc0 test is the first #692 failing timeout.
# No new node, timeout, worker count, compile option or default is introduced.
PACKED_LINK_TRACE_REQUEST = "PCC_CI_PACKED_LINK_ADMISSION_REQUESTED"
PACKED_LINK_TRACE_ENV = "PCC_CI_PACKED_LINK_ADMISSION_TRACE"
PACKED_LINK_TRACE_NAME = "packed-link-admission.jsonl"
PACKED_LINK_TRACE_CAP = 8 * 1024 * 1024
PACKED_LINK_TRACE_NODE = SHARED_MACOS_PACKED_LINK_NODES[0]


def packed_link_trace_requested(environment, domain, lane, platform):
    request = environment.pop(PACKED_LINK_TRACE_REQUEST, None)
    if PACKED_LINK_TRACE_ENV in environment:
        raise ValueError("ambient packed-link admission trace is not an explicit request")
    if request in (None, "0"):
        return False
    if (request != "1" or domain != "shared" or lane != "integration"
            or platform not in ("linux-x86_64", "macos-arm64")):
        raise ValueError("packed-link admission trace requires exact shared integration platform")
    return True


def packed_link_trace_environment(environment, directory, expected, requested):
    if not requested or expected != [PACKED_LINK_TRACE_NODE]:
        return environment
    path = (directory / PACKED_LINK_TRACE_NAME).absolute()
    if path.exists() or path.is_symlink():
        raise ValueError("packed-link admission trace requires fresh output")
    return dict(environment, **{PACKED_LINK_TRACE_ENV: str(path)})


def packed_link_trace_receipt(directory):
    # A killed test leaves a useful complete prefix. It remains telemetry;
    # neither a valid prefix nor a completed observation grants test PASS.
    path = directory / PACKED_LINK_TRACE_NAME
    receipt = {"scope": "bounded actual scheduler observer; timing perturbed; no PASS inference",
               "status": "NOT_RECORDED", "path": PACKED_LINK_TRACE_NAME}
    if not path.is_file() or path.is_symlink():
        return receipt
    size = path.stat().st_size
    if not 0 < size <= PACKED_LINK_TRACE_CAP + 4096:
        return dict(receipt, status="INVALID_SIZE", size_bytes=size)
    raw = path.read_bytes()
    if len(raw) != size:
        return dict(receipt, status="INVALID_SIZE", size_bytes=size)
    receipt.update(size_bytes=size, sha256=hashlib.sha256(raw).hexdigest())
    source_sha = hashlib.sha256((ROOT / "pcc/frontends/python/worker_process_pool.py").read_bytes()).hexdigest()
    owner, stamp = None, -1
    pools, events = set(), {}
    event_names = frozenset(("pool_begin", "task", "task_prior", "poll_exit",
                             "seal_begin", "seal_end", "retire_end", "snapshot",
                             "cancel_begin", "cancel_end", "prepare_begin", "prepare_end",
                             "decision_begin", "decision", "launch_begin", "launch_end",
                             "cleanup_begin", "pool_return", "trace_truncated", "observer_status"))
    observer_status = "no_terminal_observer_status"
    rows = raw.splitlines()
    tail_complete = raw.endswith(b"\n")
    if not tail_complete:
        rows = rows[:-1]
    try:
        for index, line in enumerate(rows):
            row = json.loads(line)
            if (set(row) != {"schema", "source_sha256", "owner_pid", "pool", "seq",
                            "monotonic_ns", "event", "data"}
                    or row["schema"] != "pcc.stage1.admission_observation.v1"
                    or row["source_sha256"] != source_sha or type(row["seq"]) is not int or row["seq"] != index
                    or type(row["owner_pid"]) is not int or row["owner_pid"] <= 0
                    or type(row["pool"]) is not int or row["pool"] <= 0
                    or type(row["monotonic_ns"]) is not int or row["monotonic_ns"] < stamp
                    or type(row["event"]) is not str or type(row["data"]) is not list):
                raise ValueError("invalid scheduler trace row")
            if owner is None:
                owner = row["owner_pid"]
            if row["owner_pid"] != owner:
                raise ValueError("mixed scheduler owners")
            stamp = row["monotonic_ns"]
            event = row["event"]
            if event not in event_names:
                raise ValueError("unknown scheduler trace event")
            if event == "pool_begin":
                if (row["pool"] in pools or len(row["data"]) != 3
                        or any(type(value) is not int or value <= 0 for value in row["data"])
                        or row["data"][2] > RSS):
                    raise ValueError("invalid scheduler pool identity/cap")
                pools.add(row["pool"])
            elif row["pool"] not in pools:
                raise ValueError("scheduler event before pool begin")
            if event == "observer_status":
                if (index != len(rows) - 1 or len(row["data"]) != 1
                        or row["data"][0] not in ("complete", "incomplete", "aborted")):
                    raise ValueError("invalid terminal observer status")
                observer_status = row["data"][0]
            events[event] = events.get(event, 0) + 1
    except (ValueError, TypeError, KeyError):
        return dict(receipt, status="INVALID_ROWS")
    if not rows or not events.get("pool_begin"):
        return dict(receipt, status="INVALID_ROWS")
    return dict(receipt, status="RECORDED_PREFIX", source_sha256=source_sha,
                owner_pid=owner, complete_rows=len(rows), last_line_complete=tail_complete,
                pools=len(pools), events=events, observer_status=observer_status,
                truncated=bool(events.get("trace_truncated")))


# #687 Linux C++ reference batch000: six simultaneous owned+clang pairs from
# this exact newly admitted function reached 1,119,174,656 bytes under the
# unchanged 1-GiB guard before any call completed. The ordinary nodes in the
# same module do not start the external oracle. Retain the entire exact
# reference function inventory in one two-worker guarded batch; no general
# reference worker-width change and no Mac ownership change.
CPP_REFERENCE_PARTIAL_OWNER_FILE = "tests/cpp/test_cpp_compile_time_class_partials.py"
CPP_REFERENCE_PARTIAL_OWNER_FUNCTION = "test_compile_time_class_partial_same_original_execution"
CPP_REFERENCE_PARTIAL_OWNER_NODES = tuple(
    CPP_REFERENCE_PARTIAL_OWNER_FILE + "::" + CPP_REFERENCE_PARTIAL_OWNER_FUNCTION + "[" + name + "]"
    for name in ("reference-kind", "remove-reference",
                 "pointer-pattern", "nested-const-pointer", "const-removal", "repeated-nested-parameter",
                 "repeated-type-identity", "pointer-typedef-identity", "bool-partial-type-alias",
                 "disjoint-fixed-nttp-partials", "qualified-value-as-nttp", "member-alias-primary",
                 "aliased-rvalue-lifetime")
)


# These original-source nodes run the same owned+external subprocess
# protocol as the observed #687 partial owner. Admit them separately under
# the existing compile-worker width, without modifying ordinary/Mac policy.
CPP_REFERENCE_BASE_OWNER_FILE = "tests/cpp/test_cpp_concrete_template_id_bases.py"
CPP_REFERENCE_BASE_OWNER_FUNCTION = "test_concrete_template_id_base_same_original_execution"
CPP_REFERENCE_BASE_OWNER_NODES = tuple(
    CPP_REFERENCE_BASE_OWNER_FILE + "::" + CPP_REFERENCE_BASE_OWNER_FUNCTION + "[" + name + "]"
    for name in ("partial-nonempty-base", "nondependent-base-enumerator", "concrete-base-type-alias",
                 "partial-selects-concrete-base", "partial-inherited-type",
                 "derived-hides-member", "empty-base-address-conversion")
)
CPP_REFERENCE_EXACT_OWNERS = (
    ("partial", CPP_REFERENCE_PARTIAL_OWNER_FILE, CPP_REFERENCE_PARTIAL_OWNER_FUNCTION, CPP_REFERENCE_PARTIAL_OWNER_NODES),
    ("concrete base", CPP_REFERENCE_BASE_OWNER_FILE, CPP_REFERENCE_BASE_OWNER_FUNCTION, CPP_REFERENCE_BASE_OWNER_NODES),
)


def _cpp_reference_owner_batches(plan, rows, label, file, function, nodes):
    ids = set(nodes)
    witnesses = [row for row in rows if row["lane"] == "reference" and row["file"] == file]
    if (len(witnesses) != len(ids) or {row["canonical_nodeid"] for row in witnesses} != ids
            or any(row["function"] != function or row["groups"]
                   or not row["selected_by_repository"] for row in witnesses)):
        raise ValueError("C++ reference " + label + " owner inventory changed")
    # The ordinary planner keeps an ungrouped module atomic. Separate only
    # this observed compiler owner from adjacent reference modules, keeping
    # the complete ordered row union and all other worker policies intact.
    result = []
    owner_batches = 0
    for batch in plan:
        owned = [row for row in batch if row["canonical_nodeid"] in ids]
        if not owned:
            result.append(batch)
            continue
        if {row["canonical_nodeid"] for row in owned} != ids:
            raise ValueError("C++ reference " + label + " owner was split before admission")
        owner_batches += 1
        residual = []
        inserted = False
        for row in batch:
            if row["canonical_nodeid"] in ids:
                if not inserted:
                    if residual:
                        result.append(residual)
                        residual = []
                    result.append(owned)
                    inserted = True
            else:
                residual.append(row)
        if residual:
            result.append(residual)
    if owner_batches != 1 or [row for batch in result for row in batch] != [row for batch in plan for row in batch]:
        raise ValueError("C++ reference " + label + " owner batch union changed")
    return result


# Runs 51754916067 and 51797347027 failed the same Linux shared ordinary
# batch. In #54 all 230 nodes reported, but the four-worker tree reached
# 920,682,496 bytes and the 90s guard expired before pytest's terminal
# receipt. Preserve whole modules. Isolate the leading complete component
# from the other seven, with the same worker headroom for both sessions.
# This is an incident-specific partition, not a per-node timing estimate.
SHARED_LINUX_ORDINARY_PRESSURE_COMPONENTS = (
    ("tests/python/test_compact_stackmap_processing_budget.py", 136),
    ("tests/python/test_cross_module_inherited_field_abi.py", 6),
    ("tests/python/test_cross_module_valueclass_abi.py", 5),
    ("tests/python/test_cross_module_valueclass_free_function_abi.py", 4),
    ("tests/python/test_darwin_tls_leaf_protection.py", 35),
    ("tests/python/test_direct_indexed_atomic_memory.py", 33),
    ("tests/python/test_direct_indexed_cmpxchg.py", 9),
    ("tests/python/test_direct_indexed_owned_passes.py", 2),
)


def _matches_shared_ordinary_pressure_components(batch, components):
    """Recognize only the observed, ordered, ungrouped module components."""
    if len(batch) != sum(count for _, count in components):
        return False
    offset = 0
    for path, count in components:
        stop = offset + count
        if any(row["file"] != path or row["lane"] != "ordinary"
               or row["selected_by_repository"] is not True or row["groups"]
               for row in batch[offset:stop]):
            return False
        offset = stop
    return len({row["canonical_nodeid"] for row in batch}) == len(batch)


def _split_shared_ordinary_pressure_batch(plan, rows):
    """Keep the original guarded plan if the incident's structure has drifted."""
    components = SHARED_LINUX_ORDINARY_PRESSURE_COMPONENTS
    for index, batch in enumerate(plan):
        if not _matches_shared_ordinary_pressure_components(batch, components):
            continue
        files = {path for path, _ in components}
        selected = [row for row in rows if row["file"] in files
                    and row["lane"] == "ordinary" and row["selected_by_repository"]]
        # Do not split a partial module or a component linked through a group.
        # Compare actual full rows, not reconstructed nodes or gate decisions.
        if (len(selected) != len(batch)
                or {row["canonical_nodeid"]: row for row in selected}
                != {row["canonical_nodeid"]: row for row in batch}):
            return plan
        cut = components[0][1]
        return plan[:index] + [batch[:cut], batch[cut:]] + plan[index + 1:]
    return plan


# #55, macOS C++ ordinary batch 020: 74 nodes shared one loadgroup.  The first
# 73 completed calls on that key consumed 85.68s of the 90s session; the last
# node's setup was recorded at 88.18s. No terminal call or session exit was
# observed. This does not attribute the timeout to that node. Only this exact
# module packing needs two sequential guards. Keep every whole module and
# the resource-only marker; unrelated session-affinity groups cannot be cut.
_CPP_DARWIN_OWNED = ("cpp-darwin-owned",)
_CPP_DARWIN_SERIAL_PACK = (
    ("tests/cpp/test_cpp_thread_objects.py", _CPP_DARWIN_OWNED, 12),
    ("tests/cpp/test_cpp_three_way_comparison.py", _CPP_DARWIN_OWNED, 6),
    ("tests/cpp/test_cpp_trivial_destructors.py", _CPP_DARWIN_OWNED, 7),
    ("tests/cpp/test_cpp_tuple_header.py", _CPP_DARWIN_OWNED, 3),
    ("tests/cpp/test_cpp_tuple_language_forms.py", _CPP_DARWIN_OWNED, 4),
    ("tests/cpp/test_cpp_type_traits.py", _CPP_DARWIN_OWNED, 7),
    ("tests/cpp/test_cpp_union_functions.py", _CPP_DARWIN_OWNED, 15),
    ("tests/cpp/test_cpp_unique_ptr.py", (), 3),
    ("tests/cpp/test_cpp_unit_local_classes.py", _CPP_DARWIN_OWNED, 9),
    ("tests/cpp/test_cpp_unordered_containers.py", _CPP_DARWIN_OWNED, 11),
)


def _split_cpp_darwin_serial_pack(plan, resource_groups):
    # batches() has already kept modules and all non-resource groups atomic.
    # Decline changed markers, module boundaries or sizes. Slice the existing
    # rows (including gates/metadata), not a regenerated node selection.
    if _CPP_DARWIN_OWNED[0] not in resource_groups:
        return plan
    for i, batch in enumerate(plan):
        if len(batch) != sum(n for _, _, n in _CPP_DARWIN_SERIAL_PACK):
            continue
        spans = tuple((file, groups, sum(1 for _ in rows))
                      for (file, groups), rows in groupby(
                          batch, lambda row: (row["file"], tuple(row["groups"]))))
        if spans == _CPP_DARWIN_SERIAL_PACK:
            # First four modules contributed 45.71s of the serial call work.
            cut = sum(n for _, _, n in spans[:4])
            return plan[:i] + [batch[:cut], batch[cut:]] + plan[i + 1:]
    return plan


def campaign_batches(rows, domain, lane, *, resource_groups=(), compile_files=(), platform=None):
    """Schedule only explicitly independent native compiler witnesses separately."""
    # Linux C++ spent most of its job starting fresh workers across 48
    # batches. Pack more small cases within the same ten-module ceiling.
    ordinary_target = 450 if domain == "cpp" and platform == "linux-x86_64" else 250
    plan = batches(rows, lane, resource_groups=resource_groups, compile_files=compile_files,
                   ordinary_target=ordinary_target)
    if domain == "cpp" and lane == "ordinary" and platform == "macos-arm64":
        return _split_cpp_darwin_serial_pack(plan, resource_groups)
    if domain == "cpp" and lane == "reference" and platform == "linux-x86_64":
        for label, file, function, nodes in CPP_REFERENCE_EXACT_OWNERS:
            plan = _cpp_reference_owner_batches(plan, rows, label, file, function, nodes)
        return plan
    if domain == "shared" and platform == "linux-x86_64" and lane in SHARED_SINGLETON_NODES:
        singleton_ids = set(SHARED_SINGLETON_NODES[lane])
        singleton_files = {node.split("::", 1)[0] for node in singleton_ids}
        witnesses = [row for row in rows if row["lane"] == lane and row["file"] in singleton_files]
        residual = set(SHARED_PRESSURE_RESIDUAL_NODES) if lane == "ordinary" else set()
        expected = singleton_ids | residual
        if (len(witnesses) != len(expected) or
                {row["canonical_nodeid"] for row in witnesses} != expected or
                any(row["groups"] for row in witnesses)):
            raise ValueError("shared singleton owner inventory changed")
    elif domain == "shared" and platform == "macos-arm64" and lane == "integration":
        singleton_ids = set(SHARED_MACOS_INTEGRATION_NODES)
        witnesses = [row for row in rows if row["lane"] == lane
                     and row["canonical_nodeid"] in singleton_ids]
        if (len(witnesses) != len(singleton_ids) or
                {row["canonical_nodeid"] for row in witnesses} != singleton_ids or
                any(row["groups"] for row in witnesses) or
                any(row["lane"] == lane and row["selected_by_repository"]
                    and row["canonical_nodeid"] not in singleton_ids for row in rows)):
            raise ValueError("Darwin shared integration owner inventory changed")
    elif domain == "ci-contracts" and lane == "integration":
        singleton_ids = set(CI_CONTRACT_INTEGRATION_SINGLETON_NODES)
        singleton_files = {node.split("::", 1)[0] for node in singleton_ids}
        witnesses = [
            row for row in rows if row["lane"] == lane and
            (row["file"] in singleton_files or CI_CONTRACT_INTEGRATION_RESOURCE_GROUP in row["groups"])
        ]
        if (len(witnesses) != len(singleton_ids) or
                {row["canonical_nodeid"] for row in witnesses} != singleton_ids or
                any(row["groups"] != [CI_CONTRACT_INTEGRATION_RESOURCE_GROUP] for row in witnesses)):
            raise ValueError("CI integration singleton owner inventory changed")
    else:
        return plan
    result = []
    for batch in plan:
        residual = []
        for row in batch:
            if row["canonical_nodeid"] in singleton_ids:
                if residual:
                    result.append(residual)
                    residual = []
                result.append([row])
            else:
                residual.append(row)
        if residual:
            result.append(residual)
    # The original planner already proves selected identities.  Keep the
    # exact ordered union and do not change any row or prerequisite.
    if [row for batch in result for row in batch] != [row for batch in plan for row in batch]:
        raise ValueError("CI integration singleton batch union changed")
    if domain == "shared" and lane == "ordinary" and platform == "linux-x86_64":
        result = _split_shared_ordinary_pressure_batch(result, rows)
    return result


def _useful_loadgroup_workers(batch, limit):
    """Do not start idle pytest processes for fewer independent loadgroup keys.

    Stock xdist appends the sorted, distinct group names to the nodeid. It
    schedules the suffix after the last @ (outside a parameter's brackets)
    or the ungrouped full nodeid. An empty raw marker name conservatively
    shares the default group. No marker, node or order is changed.
    """
    scopes = set()
    for row in batch:
        nodeid = row["canonical_nodeid"]
        groups = row["groups"]
        if groups:
            nodeid += "@" + "_".join(sorted({name or "default" for name in groups}))
        scopes.add(nodeid.rsplit("@", 1)[-1] if nodeid.rfind("@") > nodeid.rfind("]") else nodeid)
    if not scopes:
        raise ValueError("cannot schedule an empty batch")
    return min(limit, len(scopes))


def campaign_batch_workers(batch, domain, lane, compile_files, compile_workers, *, platform=None):
    declared = _configured_campaign_batch_workers(batch, domain, lane, compile_files,
                                                  compile_workers, platform=platform)
    if domain == "cpp" and lane == "ordinary" and platform in ("linux-x86_64", "macos-arm64"):
        # Run 51680553789: Linux batch-000's six workers accounted for
        # 833,556,480 bytes; clang/cc1 and the controller lifted its sample
        # to 1,092,190,208 bytes. Darwin batch-015's six workers plus the
        # controller alone reached 1,075,871,744 bytes. Both tripped the
        # unchanged 1-GiB guard. Reserve headroom without splitting
        # modules/groups or widening existing compile-worker limits.
        # The aggregate replays exactly the same platform policy.
        return min(declared, 4)
    if domain == "shared" and platform == "linux-x86_64":
        if lane == "integration" and any(
            row["canonical_nodeid"] in SHARED_SERIAL_INTEGRATION_NODES for row in batch
        ):
            if (len(batch) != 1 or batch[0]["groups"] or
                    batch[0]["lane"] != "integration" or batch[0]["selected_by_repository"] is not True):
                raise ValueError("shared controller-only owner requires the exact ungrouped singleton")
            return 0
        # Run 51754916067: ordinary batch-015 completed 228/230 calls
        # before the controller and six pytest processes alone crossed 1GiB.
        # Preserve the existing worker headroom, including the residual
        # complete components isolated by the explicit #54 partition.
        if lane == "ordinary" and (
            any(row["file"] == SHARED_LINUX_ORDINARY_PRESSURE_COMPONENTS[0][0] for row in batch)
            or _matches_shared_ordinary_pressure_components(
                batch, SHARED_LINUX_ORDINARY_PRESSURE_COMPONENTS[1:])
        ):
            declared = min(declared, 4)
        # The same run's integration batch-022 started real native compiler
        # work alongside six independent pytest workers; the exact relocation
        # pcc1 owner was refused and the outer 1GiB guard stopped the remaining
        # obligations. Apply the already-declared compiler-worker width only
        # to a batch containing that one owner. Never alter its inner compiler,
        # group/selection, 90s deadline, memory floor or ceiling.
        if lane == "integration" and any(
            row["canonical_nodeid"] ==
            "tests/python/test_relocation_offset_validation.py::test_dense_and_sparse_offset_tracking_execute_natively[pcc1]"
            for row in batch
        ):
            if not 1 <= compile_workers < DEFAULT_WORKERS:
                raise ValueError("shared relocation owner requires compile-worker policy")
            declared = min(declared, compile_workers)
        return _useful_loadgroup_workers(batch, declared)
    return declared


def _configured_campaign_batch_workers(batch, domain, lane, compile_files, compile_workers, *, platform=None):
    if domain == "cpp" and lane == "reference" and platform == "linux-x86_64":
        actual = {row["canonical_nodeid"] for row in batch}
        for label, _file, _function, nodes in CPP_REFERENCE_EXACT_OWNERS:
            ids = set(nodes)
            if ids & actual:
                if actual != ids or len(batch) != len(ids) or not 1 <= compile_workers < DEFAULT_WORKERS:
                    raise ValueError("C++ reference " + label + " owner requires its exact compile-worker batch")
                return compile_workers
    if (domain == "shared" and platform == "linux-x86_64" and len(batch) == 1 and
            batch[0]["canonical_nodeid"] in SHARED_SINGLETON_NODES.get(lane, ())):
        if not 1 <= compile_workers < DEFAULT_WORKERS:
            raise ValueError("shared singleton requires compile-worker policy")
        return compile_workers
    if (domain == "shared" and platform == "macos-arm64" and lane == "integration"
            and len(batch) == 1 and batch[0]["canonical_nodeid"] in SHARED_MACOS_INTEGRATION_NODES):
        if not 1 <= compile_workers < DEFAULT_WORKERS:
            raise ValueError("Darwin shared integration singleton requires compile-worker policy")
        return compile_workers
    if domain == "shared" and platform == "macos-arm64" and lane == "ordinary":
        # The macOS part of this lane compiles, links and runs programs. Six
        # workers with the C++ frontend loaded reached 957 of the 1024 MiB
        # allowed, and the runner has three cores.
        return compile_workers
    if (domain == "ci-contracts" and lane == "integration" and len(batch) == 1 and
            batch[0]["canonical_nodeid"] in CI_CONTRACT_INTEGRATION_SINGLETON_NODES):
        # The former shared group had the declared compile-worker width,
        # including its resource-driver members; retain it after splitting.
        if not 1 <= compile_workers < DEFAULT_WORKERS:
            raise ValueError("CI integration singleton requires compile-worker policy")
        return compile_workers
    return batch_workers(batch, compile_files, compile_workers)


def singleton_compile_environment(environment, batch, domain, lane):
    """Let the host compiler of a one-test batch use the tree it has alone.

    Automatic admission reserves 2 GiB for each host compile worker, so inside
    the 1-GiB tree one worker compiled every module in turn: run 51259441841
    stopped a 52-module driver and the native C parser at 90 seconds with peaks
    of 417 and 437 MiB. A host worker of these programs stays near 200 MiB, so
    three fit beside pytest. Native pcc1 workers are larger and keep the
    automatic width.
    """
    if len(batch) != 1 or "PCC_PY_FRONTEND_JOBS" in environment:
        return environment
    node = batch[0]["canonical_nodeid"]
    if domain == "shared":
        owners = SHARED_SINGLETON_NODES.get(lane, ())
        if lane == "integration":
            owners += SHARED_MACOS_INTEGRATION_NODES
    elif domain == "ci-contracts" and lane == "integration":
        owners = CI_CONTRACT_INTEGRATION_SINGLETON_NODES
    else:
        owners = ()
    if (node not in owners or node in RECEIPT_COMPILER_NODES.values()
            or (domain == "shared" and node in SHARED_PRESSURE_SINGLETON_NODES.get(lane, ()))):
        return environment
    # Parameterized owners put the compiler last: [pcc0] or [program-pcc0].
    # Widen only an explicit host owner, not the native compiler.
    _, bracket, params = node.rpartition("[")
    if bracket and params.rsplit("-", 1)[-1] != "pcc0]":
        return environment
    return dict(environment, PCC_PY_FRONTEND_JOBS="3")


def _file_sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def receipt_compiler_inputs(directory, native_inputs, source, environment):
    """Give the receipt-selected tests this run's admitted Stage1 compiler.

    The same-run bundle carries the compiler with a PASS Stage1 receipt, not
    the records of a separate scripts/run_pcc_stage1_build.py build. Admission
    has already proved that the bundle was built from this clean commit, so the
    two records written here only restate it: the files of the commit and the
    hash of the compiler. They have schemas of their own and name the bundle
    they come from. Nothing here is evidence of another build.
    """
    inherited = sorted(name for name in RECEIPT_COMPILER_NODES if environment.get(name))
    if inherited:
        raise ValueError("refuse inherited receipt-selected compiler: " + ", ".join(inherited))
    if native_inputs["source"]["commit"] != source["sha"]:
        raise ValueError("receipt-selected compiler source differs from the admitted commit")
    manifest_path = Path(native_inputs["bundle"]) / "manifest.json"
    if _file_sha256(manifest_path) != native_inputs["manifest_sha256"]:
        raise ValueError("Stage1 manifest changed after admission")
    manifest = json.loads(manifest_path.read_text())
    admitted = manifest["files"][manifest["paths"]["compiler"]]["sha256"]
    directory.mkdir()
    compiler = directory / Path(native_inputs["compiler"]).name
    shutil.copy2(native_inputs["compiler"], compiler)
    if _file_sha256(compiler) != admitted:
        raise ValueError("receipt-selected compiler differs from the admitted Stage1 compiler")
    origin = {key: native_inputs[key] for key in ("owner", "lease", "manifest_sha256", "source")}
    save(directory / "source-manifest.json",
         {"schema": "pcc.ci-admitted-stage1-source.v1", "restated_from": origin, "files": source["files"]})
    receipt = {"schema": "pcc.ci-admitted-stage1.v1", "restated_from": origin,
               "status": "SUCCEEDED", "compiler_sha256": admitted,
               "environment": {"PCC_RUNTIME_ARCHIVE": native_inputs["runtime"]}}
    save(directory / "build-receipt.json", receipt)
    return dict(receipt, compiler=str(compiler)), dict.fromkeys(RECEIPT_COMPILER_NODES, str(compiler))


# Run 51911397748 exhausted the default 90-second guard on these exact
# singleton host compilations (peaks below 463 MB). The weakset compiler's
# unchanged inner limit alone is 400 seconds. Allow the compiler to finish
# or report its own failure while preserving the same 1-GiB resource cap.
LINUX_EXTENDED_SINGLETON_TIMEOUTS = {
    ("shared", "ordinary",
     "tests/python/test_native_c_parse_driver.py::test_compiled_driver_builds_and_calls_native_action_table"): 600,
    ("shared", "integration",
     "tests/python/test_native_open_errno.py::test_open_errno_native_five_gc[pcc0]"): 600,
    ("ci-contracts", "integration",
     "tests/python/test_ci_weakset_owners.py::test_ci_weakset_explicit_owners[weakset_order-pcc0]"): 600,
    # Run 51983942895 batch-004 hit 90s during the actual pcc0 driver
    # (471531520-byte tree peak). It compiles once before six independently
    # bounded 20s executions. Keep the 1-GiB cap, inner case deadlines and
    # exact receipt inventory; admit enough outer time for those contracts.
    ("ci-contracts", "integration",
     "tests/python/test_worker_resource_plan.py::test_resource_acceptance_driver_native_five_collectors[pcc0]"): 600,
}


def campaign_batch_timeout(batch, domain, lane, *, platform=None):
    if platform == "linux-x86_64" and len(batch) == 1:
        return LINUX_EXTENDED_SINGLETON_TIMEOUTS.get(
            (domain, lane, batch[0]["canonical_nodeid"]), TIMEOUT)
    return TIMEOUT


def guarded_command(directory, command, *, timeout_s=TIMEOUT):
    # Equal admission floor/ceiling keeps the original exact cap. The shared
    # selector observes Linux MemAvailable/cgroup headroom or Darwin's existing
    # reclaimable/swap/disk policy; an explicit cap plus Darwin-only preflight
    # would reject every Linux invocation before pytest can start.
    return [sys.executable, str(ROOT / "scripts/run_process_tree_sample.py"),
            "--timeout", str(timeout_s), "--auto-tree-rss-ceiling-bytes", str(RSS),
            "--min-tree-rss-bytes", str(RSS),
            "--performance-lock", "--process-rss-history", "--darwin-preflight-reserve-bytes", "536870912",
            "--cwd", str(ROOT), "--result", str(directory / "result.json"),
            "--samples", str(directory / "samples.tsv"), "--stdout", str(directory / "target.stdout"),
            "--stderr", str(directory / "target.stderr"), "--", *command]


def pytest_command(directory, files, *, collect=False, workers=DEFAULT_WORKERS):
    command = [sys.executable, "-m", "pytest", "-x", "--maxfail=0", "-vv", "--tb=short", "-m", "",
               "-p", "scripts.ci_validation_inventory", "-p", "scripts.pytest_live_report",
               "--pcc-live-report", str(directory / "live.jsonl"), "--pcc-live-subtests",
               "--basetemp", str(fixture_directory(directory)), "--junitxml", str(directory / "junit.xml")]
    if collect:
        # Single-process collection only. Test bodies run with six workers,
        # or the declared compile-worker count in their own batches.
        command += ["--collect-only", "-n0"]
    elif workers == 0:
        # A qualified serial singleton runs its body in the controller itself;
        # this is explicitly different from the controller-only collection mode.
        command += ["-n0", "--dist=no"]
    elif workers != DEFAULT_WORKERS:
        command += ["-n", str(workers)]
    return command + files


# File digests of the checks around this process's guards, by path.
_CONTENT_DIGESTS = {}


def _content_sha256(path):
    """The digest of a file, kept while the state of its inode is the same.

    Every write to a file updates its change time, which no program can set,
    so an equal state has equal content. Hashing 37,000 files around each of
    65 guards took three minutes of the C++ job.
    """
    status = path.stat()
    state = (status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns, status.st_ctime_ns)
    known = _CONTENT_DIGESTS.get(path)
    if known is None or known[0] != state:
        known = _CONTENT_DIGESTS[path] = (state, hashlib.sha256(path.read_bytes()).hexdigest())
    return known[1]


def identity():
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True,
                         text=True, timeout=10).stdout.strip()
    raw = subprocess.run(["git", "ls-files", "-t", "-z"], cwd=ROOT, check=True, capture_output=True,
                         timeout=10).stdout
    hashes, omitted = {}, []
    for entry in raw.decode().split("\0"):
        if entry:
            status, name = entry.split(" ", 1)
            path = ROOT / name
            if status == "S" and name.startswith(SOURCE_SPARSE_PREFIXES) and not path.exists():
                omitted.append(name)
            else:
                hashes[name] = _content_sha256(path)
    result = {"sha": sha, "files": hashes, "sparse_omissions": omitted}
    if (ROOT / owners.MANIFEST).exists():
        manifest, digest = owners.read_manifest(ROOT)
        result.update(ownership_manifest=manifest, ownership_manifest_sha256=digest)
    return result


def run_guard(directory, command, environment, original, *, timeout_s=TIMEOUT):
    if identity() != original:
        raise ValueError("source identity changed before batch")
    if shutil.disk_usage(directory).free < DISK_FLOOR:
        raise ValueError("original 1-GiB free-disk floor not met")
    # Each guarded batch is one scheduling domain. Bind the compiler pool
    # lease to this exact guard's state path, not the repo or all pytest runs.
    # A nested/synthetic measurement with a different state cannot inherit it.
    environment = dict(environment, PCC_WORKER_POOL_ADMISSION_STATE=str(
        (directory / "result.json.worker-rss.tsv").absolute()))
    wrapper = subprocess.run(guarded_command(directory, command, timeout_s=timeout_s), cwd=ROOT, env=environment, check=False)
    result = json.loads((directory / "result.json").read_text())
    if (result["status"] != "COMPLETE" or result["timeout_s"] != timeout_s or
            result["max_tree_rss_bytes"] != RSS or result["peak_tree_rss_bytes"] > RSS or
            result.get("post_exit_cleanup_pids")):
        raise ValueError("resource/guard anomaly; no later batch admitted")
    if wrapper.returncode != result["returncode"]:
        raise ValueError("guard exit differs from its terminal target receipt")
    if identity() != original or shutil.disk_usage(directory).free < DISK_FLOOR:
        raise ValueError("source/disk postcondition differs; no later batch admitted")
    return result["returncode"]


def execution_inventory_names(workers):
    """Exact inventoried processes for the aggregate and execution summary."""
    if workers == 0:
        return ["controller.json"]
    return [f"gw{worker}.json" for worker in range(workers)]


def summarize_batch(directory, expected, frozen_rows=None, workers=DEFAULT_WORKERS):
    """Keep valid partial evidence; admission errors never erase earlier reports."""
    errors, events, mapping = [], [], {}
    try:
        if workers == 0:
            paths = sorted((directory / "inventory").glob("*.json"))
            if [path.name for path in paths] != execution_inventory_names(workers):
                raise ValueError("exact controller execution inventory required")
            if (frozen_rows is None or len(expected) != 1 or
                    expected[0] not in SHARED_SERIAL_INTEGRATION_NODES):
                raise ValueError("controller execution requires a frozen exact singleton")
            witness = json.loads(paths[0].read_text())
            if (not isinstance(witness, dict) or witness.get("collect_only") is not False or
                    type(witness.get("workers")) is not int or witness["workers"] != 0 or
                    witness.get("dist") != "no" or
                    witness.get("local_schedule") != {"workers": 0, "dist": "no"} or
                    witness.get("marker") != "" or witness.get("requested_modules") != [] or
                    witness.get("collection_anomalies") != [] or witness.get("module_reports") != []):
                raise ValueError("controller execution scheduling differs")
            selected_rows = [row for row in witness["rows"] if row["canonical_nodeid"] == expected[0]]
            if (len(selected_rows) != 1 or selected_rows[0]["groups"] or
                    selected_rows[0]["lane"] != "integration" or
                    selected_rows[0]["selected_by_repository"] is not True or
                    witness.get("selected") != expected or
                    any(row["nodeid"] != row["canonical_nodeid"] for row in witness["rows"])):
                raise ValueError("controller execution requires the exact ungrouped singleton")
        else:
            witnesses = [json.loads(path.read_text()) for path in sorted((directory / "inventory").glob("gw*.json"))]
            if len(witnesses) != workers or any(row != witnesses[0] for row in witnesses):
                raise ValueError("identical worker inventories required, one per planned worker")
            witness = witnesses[0]
            if witness["collect_only"] or witness["workers"] != workers or witness["dist"] != "loadgroup":
                raise ValueError("original execution scheduling differs")
        if frozen_rows is not None:
            files = sorted({row["file"] for row in frozen_rows})
            actual = inventory_rows(witness["rows"], files)
            if witness.get("raw_nodeids") != [row["canonical_nodeid"] for row in actual]:
                raise ValueError("raw execution identities and metadata rows disagree")
            frozen = inventory_rows(frozen_rows, files)
            def metadata(values):
                return {row["canonical_nodeid"]: {key: value for key, value in row.items() if key != "nodeid"}
                        for row in values}
            if metadata(actual) != metadata(frozen):
                raise ValueError("execution raw inventory differs from frozen collection metadata")
        selected = witness["selected"]
        candidate = {row["nodeid"]: row["canonical_nodeid"] for row in witness["rows"]}
        if (len(selected) != len(set(selected)) or len(selected) != len(expected) or
                {candidate[node] for node in selected} != set(expected)):
            raise ValueError("executed selection differs from frozen batch")
        mapping = {node: candidate[node] for node in selected}
    except (OSError, ValueError, KeyError, TypeError) as error:
        errors.append("inventory: " + str(error))
    try:
        lines = (directory / "live.jsonl").read_text().splitlines()
    except (OSError, UnicodeError) as error:
        errors.append("live report: " + str(error))
        lines = []
    for index, line in enumerate(lines):
        try:
            event = json.loads(line)
            if not isinstance(event, dict) or not isinstance(event.get("event"), str):
                raise ValueError("invalid event shape")
            events.append(event)
        except ValueError as error:
            errors.append(f"live report line {index + 1}: {error}")
    starts = [event for event in events if event["event"] == "start"]
    if len(starts) != 1 or starts[0].get("maxfail") != 0:
        errors.append("one start event with maxfail=0 required")
    if workers == 0:
        if (len(starts) != 1 or starts[0].get("collect_only") is not False or
                type(starts[0].get("workers")) is not int or starts[0]["workers"] != 0 or
                starts[0].get("dist") != "no" or starts[0].get("markexpr") != "" or
                starts[0].get("keyword") != "" or
                not isinstance(starts[0].get("argv"), list) or
                starts[0]["argv"].count("-n0") != 1 or starts[0]["argv"].count("--dist=no") != 1):
            errors.append("exact controller execution start required")
        collections = [event for event in events if event["event"] == "collected"]
        if len(collections) != 1 or collections[0].get("nodeids") != expected:
            errors.append("exact controller execution collection required")
    finishes = [event for event in events if event["event"] == "finish"]
    finish = finishes[0] if len(finishes) == 1 and events[-1] is finishes[0] else {}
    if not finish:
        errors.append("pytest did not produce one terminal finish report")
    if workers == 0 and (type(finish.get("testscollected")) is not int or finish["testscollected"] != 1):
        errors.append("exact controller terminal collection required")
    for field in ("exitstatus", "testsfailed"):
        if type(finish.get(field)) is not int or finish[field] < 0:
            errors.append("invalid/missing pytest " + field)
    session_events = [event for event in events if event["event"] in {
        "internalerror", "interrupt", "worker_crash", "collection"}]
    if finish.get("shouldstop") or finish.get("shouldfail"):
        session_events.append({"event": "session_stop", "shouldstop": finish.get("shouldstop"),
                               "shouldfail": finish.get("shouldfail")})
    outcomes, subtests, unattributed, invalid_nodes = {}, {}, [], set()
    for event in events:
        if event["event"] in {"report", "subtest"}:
            if (not all(isinstance(event.get(key), str) for key in ("nodeid", "when", "outcome"))
                    or event["nodeid"] not in mapping or event["when"] not in {"setup", "call", "teardown"}
                    or event["outcome"] not in {"passed", "failed", "skipped"}):
                unattributed.append(event)
                errors.append("unmapped or malformed test report")
                if isinstance(event.get("nodeid"), str) and event["nodeid"] in mapping:
                    invalid_nodes.add(mapping[event["nodeid"]])
                continue
            node = mapping[event["nodeid"]]
            if event["event"] == "subtest":
                context = event.get("subtest_context")
                valid = (event["when"] == "call" and type(event.get("subtest_index")) is int
                         and event["subtest_index"] > 0 and event.get("report_type") == "_pytest.subtests.SubtestReport"
                         and isinstance(context, dict) and isinstance(context.get("kwargs"), dict)
                         and (context.get("msg") is None or isinstance(context["msg"], str)))
                if not valid:
                    errors.append("malformed subtest identity: " + node)
                    invalid_nodes.add(node)
                subtests.setdefault(node, []).append(event)
            else:
                outcomes.setdefault(node, []).append(event)
    rows = []
    for node in sorted(expected):
        reports = outcomes.get(node, [])
        phases = {event["when"]: event for event in reports}
        unique = len(phases) == len(reports)
        if not unique:
            errors.append("duplicate pytest phase: " + node)
        children = subtests.get(node, [])
        if [event.get("subtest_index") for event in children] != list(range(1, len(children) + 1)):
            errors.append("duplicate/nonsequential subtest identity: " + node)
            invalid_nodes.add(node)
        complete = unique and set(phases) == {"setup", "call", "teardown"}
        passed = (complete and node not in invalid_nodes
                  and all(event["outcome"] == "passed" and "wasxfail" not in event for event in reports + children))
        failed = any(event["outcome"] == "failed" for event in reports + children)
        terminal = unique and (complete or (set(phases) == {"setup", "teardown"}
                                            and phases["setup"]["outcome"] in {"failed", "skipped"}))
        calls = [event for event in reports if event["when"] == "call"]
        rows.append({"nodeid": node, "status": "PASS" if passed else "FAIL" if failed else "UNRUN_OR_SKIPPED",
                     "full_phase": complete, "terminal_node": terminal,
                     "call_outcome": calls[0]["outcome"] if len(calls) == 1 else "NOT_RECORDED_OR_AMBIGUOUS",
                     "observed_phases": sorted(phases), "reports": reports, "subtests": children})
    return {"outcomes": rows, "pytest_exitstatus": finish.get("exitstatus"),
            "pytest_testsfailed": finish.get("testsfailed"), "session_events": session_events,
            "evidence_errors": errors, "unattributed_reports": unattributed}


def batch_continuation(batch):
    """Only an ordinary completed pytest session may admit independent work."""
    if batch.get("guard_error"):
        return False, "resource/guard/source/disk anomaly"
    if batch["evidence_errors"] or batch["session_events"]:
        return False, "incomplete/invalid evidence or interrupted/internal-error session"
    code = batch["returncode"]
    if code not in (0, 1) or code != batch["pytest_exitstatus"]:
        return False, "nonordinary or inconsistent pytest exit"
    if not all(row["terminal_node"] for row in batch["outcomes"]):
        return False, "selected nodes lack terminal phase evidence"
    failed = any(row["status"] == "FAIL" for row in batch["outcomes"])
    if (code == 0 and (failed or batch["pytest_testsfailed"] != 0) or
            code == 1 and (not failed or batch["pytest_testsfailed"] <= 0)):
        return False, "pytest exit and reported failures disagree"
    return True, "completed test-failure session" if code else "completed pytest session"


def campaign_status(receipt):
    statuses = [row["status"] for batch in receipt["batches"] for row in batch["outcomes"]]
    session_failed = any(batch["returncode"] != 0 or batch["pytest_exitstatus"] != 0 or
                         batch["pytest_testsfailed"] != 0 or batch.get("guard_error") or
                         batch.get("evidence_errors") or batch.get("session_events")
                         for batch in receipt["batches"])
    if session_failed or "FAIL" in statuses:
        return "FAIL"
    if (receipt["unrun"] or receipt.get("unattempted") or receipt.get("collection_pending_modules") or
            any(status != "PASS" for status in statuses)):
        return "INCOMPLETE_UNRUN"
    if receipt.get("coverage", {}).get("transfers"):
        return "PLATFORM_COVERAGE_PENDING"
    return "NOT_APPLICABLE" if not receipt["lane_count"] else "PASS"



def macos_stage1_unrun_receipt(domain, lane, platform, context, host, manifest, manifest_digest,
                              artifact, download_outcome):
    """The dedicated Mac owner's planned, not collected, obligations after download failure.

    An unsuccessful download is evidence that input admission did not occur,
    not evidence that the producer never uploaded an artifact. Keep the raw
    collection and native execution claims empty, with the exact tracked
    nondefault owner nodes as planned-only UNRUN.
    """
    if (domain, lane, platform) != ("shared", "integration", "macos-arm64"):
        raise ValueError("failed Stage1 download receipt requires the dedicated Mac source owner")
    expected = f"stage1-native-{platform}-{context['sha']}-{context['run_attempt']}"
    if artifact != expected or download_outcome != "failure":
        raise ValueError("expected exact same-attempt failed Stage1 download")
    if host != {"platform": platform, "system": "Darwin", "machine": "arm64"}:
        raise ValueError("failed Stage1 download receipt requires the actual Mac owner host")
    files = owners.owner_modules(manifest, domain, lane, platform)
    unrun = [
        dict(domain=domain, lane=lane, platform=platform, nodeid=rule["nodeid"],
             tools=sorted(rule["tools"][platform]), status="UNRUN_PREREQUISITE",
             scope="manifest-planned-not-collected")
        for rule in manifest["overrides"]
        if rule["domain"] == domain and rule["lane"] == lane and platform in rule["platforms"]
    ]
    unrun.sort(key=lambda row: row["nodeid"])
    if not files or not unrun:
        raise ValueError("dedicated Mac source owner has no planned obligations")
    return {
        "status": "UNRUN_PREREQUISITE", "domain": domain, "lane": lane,
        "claim": "manifest-planned source obligations; no collection or execution claim",
        "workers": 6, "dist": "loadgroup", "timeout_s": TIMEOUT, "rss_bytes": RSS,
        "batches": [], "collections": [], "unattempted": [], "unrun": unrun,
        "collection_pending_modules": files,
        "coverage": {"schema": 1, "context": context, "host": host,
                     "manifest_sha256": manifest_digest, "scope": "owned-modules"},
        "prerequisite": {"kind": "same-workflow-stage1-download", "artifact": expected,
                         "download_outcome": "failure", "availability": "UNKNOWN"},
    }


def record_failed_macos_stage1_download(args):
    if (getattr(args, "stage1_bundle", None) is not None or
            getattr(args, "java_managed_input", None) is not None):
        raise ValueError("a failed Stage1 download cannot admit any native inputs")
    if args.out.exists():
        raise ValueError("refuse stale output directory")
    context, host = owners.host_context(args.platform)
    manifest, manifest_digest = owners.read_manifest(ROOT)
    before = identity()
    if (before.get("sha") != context["sha"] or before.get("ownership_manifest") != manifest or
            before.get("ownership_manifest_sha256") != manifest_digest):
        raise ValueError("failed Stage1 download receipt source identity differs")
    receipt = macos_stage1_unrun_receipt(
        args.domain, args.lane, args.platform, context, host, manifest, manifest_digest,
        args.failed_stage1_download, os.environ.get("PCC_CI_STAGE1_DOWNLOAD_OUTCOME"))
    after = identity()
    if after != before or owners.read_manifest(ROOT) != (manifest, manifest_digest):
        raise ValueError("source drift during failed Stage1 download receipt")
    args.out.mkdir(parents=True)
    save(args.out / "source-before.json", before)
    save(args.out / "source-after.json", after)
    save(args.out / "ownership-manifest.json", manifest)
    save(args.out / "receipt.json", receipt)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as stream:
            stream.write(f"## {args.domain} / {args.lane}: UNRUN_PREREQUISITE\n\n"
                         f"Failed same-attempt Stage1 download (availability unknown); "
                         f"{len(receipt['unrun'])} manifest-planned obligations, no collection or execution.\n")
    return 1


def run(args):
    if getattr(args, "failed_stage1_download", None) is not None:
        return record_failed_macos_stage1_download(args)
    if args.out.exists():
        raise ValueError("refuse stale output directory")
    args.out.mkdir(parents=True)
    tool_receipt = None
    tool_receipt_path = None
    tool_receipt_sha = None
    consumed_rust_receipt = None
    annotation_inputs = None
    native_inputs = managed_input = managed_error = receipt_compiler = None
    manifest = manifest_digest = required_tools = None
    platform = getattr(args, "platform", None)
    receipt = {"status": "RUNNING", "domain": args.domain, "lane": args.lane,
               "claim": "host-PCC bounded source tests; not native pcc1 or whole-project qualification",
               "workers": 6, "dist": "loadgroup", "timeout_s": TIMEOUT, "rss_bytes": RSS,
               "batches": [], "unrun": [], "unattempted": [],
               "collections": [], "collection_pending_modules": []}
    try:
        if platform is not None:
            context, host = owners.host_context(platform)
            manifest, manifest_digest = owners.read_manifest(ROOT)
            receipt["coverage"] = {"schema": 1, "context": context, "host": host,
                                   "manifest_sha256": manifest_digest,
                                   "scope": "domain" if platform == manifest["default_platform"] else "owned-modules"}
            save(args.out / "ownership-manifest.json", manifest)
        config = tomllib.loads((ROOT / "pyproject.toml").read_text())
        resources = resource_exclusion_groups(config, args.domain)
        receipt["group_policy"] = {name: "resource-exclusion-only" for name in resources}
        compile_workers, compile_files = campaign_compile_worker_policy(config, args.domain, args.lane)
        receipt["compile_worker_batches"] = {"workers": compile_workers, "files": list(compile_files)}
        options = shlex.split(config["tool"]["pytest"]["ini_options"]["addopts"])
        if options != ["-n", "6", "--dist=loadgroup", "-m", "not integration"]:
            raise ValueError("default pytest policy changed")
        original = identity()
        if original["sha"] != os.environ.get("GITHUB_SHA"):
            raise ValueError("source SHA differs from workflow revision")
        if manifest is not None and (original.get("ownership_manifest") != manifest or
                original.get("ownership_manifest_sha256") != manifest_digest):
            raise ValueError("source identity does not bind frozen ownership manifest")
        save(args.out / "source-before.json", original)
        native_updates = {}
        native_bundle = getattr(args, "stage1_bundle", None)
        try:
            from . import ci_validation_native_inputs
        except ImportError:
            import ci_validation_native_inputs
        if (ci_validation_native_inputs.requires_native_inputs(args.domain, args.lane, platform=platform)
                or native_bundle is not None):
            native_inputs, native_updates = ci_validation_native_inputs.admit(
                ROOT, native_bundle, domain=args.domain, lane=args.lane, platform=platform)
            receipt["native_inputs"] = native_inputs
            receipt["claim"] = ("bounded source tests retain explicit host-PCC/native-pcc1 ownership; "
                                "admitted Stage1 inputs are not fixed-point or whole-project qualification")
            save(args.out / "native-inputs-before.json", native_inputs)
        try:
            from . import ci_validation_java_managed as java_managed
        except ImportError:
            import ci_validation_java_managed as java_managed
        managed_dir = getattr(args, "java_managed_input", None)
        needs_managed = platform == "linux-x86_64" and java_managed.needed(args.domain, args.lane)
        if not needs_managed and managed_dir is not None:
            raise ValueError("unexpected Java managed artifact for this source partition")
        if needs_managed:
            # Missing companion must fail its own mandatory node, not prevent
            # the original shared/integration modules from collecting/running.
            managed_input, managed_updates, managed_error = java_managed.consumer_inputs(
                ROOT, managed_dir, native_inputs, os.environ.get("PCC_JAVA_MANAGED_OBJECT"))
            native_updates.update(managed_updates)
            save(args.out / "java-managed-before.json", managed_input if managed_error is None else
                 {"status": "FAILED", "error": managed_error})
        tool_receipt_path = Path(os.environ["PCC_CI_TOOL_RECEIPT"])
        tool_receipt_bytes = tool_receipt_path.read_bytes()
        tool_receipt_sha = hashlib.sha256(tool_receipt_bytes).hexdigest()
        tool_receipt = json.loads(tool_receipt_bytes)
        # The Rust test helper extracts only rustc's pin. CI separately verifies
        # all declared tool files, including the installed_files library closure.
        try:
            from .ci_validation_tools import (
                bind_java_darwin_clang,
                consumed_rust_receipt_identity,
                verify_tool_receipt,
            )
        except ImportError:
            from ci_validation_tools import (
                bind_java_darwin_clang,
                consumed_rust_receipt_identity,
                verify_tool_receipt,
            )
        if os.environ.get("PCC_RUSTC_INSTALL_RECEIPT"):
            consumed_rust_receipt = consumed_rust_receipt_identity(
                tool_receipt, os.environ["PCC_RUSTC_INSTALL_RECEIPT"])
            save(args.out / "consumed-rust-receipt-before.json", consumed_rust_receipt)
        save(args.out / "tools-setup-receipt.json", tool_receipt)
        save(args.out / "tools-before.json", verify_tool_receipt(tool_receipt))
        files = (owners.owner_modules(manifest, args.domain, args.lane, platform)
                 if manifest is not None and platform != manifest["default_platform"] else modules(args.domain))
        save(args.out / "modules.json", files)
        env = dict(os.environ, PCC_NO_AUTO_PCC1="1", PCC_TEST_NO_NATIVE_PROVISIONING="1",
                   PYTEST_ADDOPTS="", PCC_PYTEST_AUTO_CLEAN="0",
                   # Outside the checkout and the uploaded evidence. Without it,
                   # every worker of every batch compiles pcc from source again.
                   PYTHONPYCACHEPREFIX=str(args.out.with_name(args.out.name + "-bytecode").absolute()),
                   PCC_VALIDATION_REFERENCES=str(REFERENCES),
                   PCC_VALIDATION_SOURCE_MANIFEST=str(args.out / "source-before.json"))
        env.pop("PCC_VALIDATION_SELECTION", None)
        env.pop("PYTHONDONTWRITEBYTECODE", None)
        packed_link_trace = packed_link_trace_requested(env, args.domain, args.lane, platform)
        if packed_link_trace:
            receipt["packed_link_trace_requested"] = True
        if args.domain == "java":
            bind_java_darwin_clang(env, tool_receipt)
            try:
                from .ci_java_annotation_inputs import bind_java_annotation_inputs
            except ImportError:
                from ci_java_annotation_inputs import bind_java_annotation_inputs
            annotation_inputs = bind_java_annotation_inputs(ROOT, env)
            save(args.out / "java-annotation-inputs-before.json", annotation_inputs)
        env.update(native_updates)
        if args.domain == "shared" and args.lane == "integration" and platform == "linux-x86_64":
            # Outside the evidence directory, which is uploaded with every file in it.
            receipt_compiler, compiler_updates = receipt_compiler_inputs(
                args.out.with_name(args.out.name + "-stage1-compiler"), native_inputs, original, env)
            env.update(compiler_updates)
            save(args.out / "receipt-compiler.json", receipt_compiler)
        shards = collection_plan(files)
        save(args.out / "collection-plan.json", shards)
        receipt["collection_pending_modules"] = [path for shard in shards for path in shard]
        parts = []
        for index, shard in enumerate(shards):
            collect = args.out / f"collection-{index:03}"
            collect.mkdir()
            save(collect / "modules.json", shard)
            env.update(PCC_VALIDATION_INVENTORY=str(collect / "inventory"),
                       PCC_VALIDATION_COLLECTION=str(collect / "modules.json"))
            part = {"directory": collect.name, "modules": shard, "status": "COLLECTION_INCOMPLETE"}
            receipt["collections"].append(part)
            save(args.out / "receipt.json", receipt)
            try:
                code = run_guard(collect, pytest_command(collect, shard, collect=True), env, original)
                collected = summarize_collection(collect, shard, code)
            except Exception as error:
                part["error"] = type(error).__name__ + ": " + str(error)
                raise
            parts.append(collected)
            part.update(status=collected["status"], returncode=code, raw_count=len(collected["rows"]),
                        selected_count=collected["selected_count"])
            receipt["collection_pending_modules"] = [path for pending in shards[index + 1:] for path in pending]
            save(args.out / "receipt.json", receipt)
        rows = merge_collections(parts, files)
        save(args.out / "raw-inventory.json", {"modules": files, "rows": rows})
        env.pop("PCC_VALIDATION_COLLECTION", None)
        receipt["raw_union_count"] = len(rows)
        receipt["lane_count"] = sum(row["lane"] == args.lane for row in rows)
        planner_rows = rows
        local_ids = {row["canonical_nodeid"] for row in rows if row["lane"] == args.lane}
        if manifest is not None:
            partition = owners.partition(rows, manifest, args.domain, args.lane, platform,
                                         complete=platform == manifest["default_platform"])
            receipt["coverage"].update(partition)
            receipt["transfers"] = owners.transfer_records(partition["transfers"])
            local_ids = set(partition["local_nodeids"])
            receipt["lane_count"] = len(local_ids)
            # Only the planner copy changes selection. Raw collection and worker
            # witnesses retain the repository's actual gate decisions unchanged.
            planner_rows = [dict(row, selected_by_repository=(row["selected_by_repository"] and
                            row["canonical_nodeid"] in local_ids)) for row in rows]
            required_tools = owners.required_tool_bindings(partition["obligations"], platform, tool_receipt)
            save(args.out / "required-tools-before.json", required_tools)
            if platform != manifest["default_platform"]:
                resources = tuple(group for group in resources if any(group in row["groups"] for row in rows))
        receipt["unrun"] = [dict(row, status="UNRUN_PREREQUISITE") for row in rows
                            if row["canonical_nodeid"] in local_ids and not row["selected_by_repository"]]
        plan = campaign_batches(planner_rows, args.domain, args.lane,
                                resource_groups=resources, compile_files=compile_files, platform=platform)
        if packed_link_trace and sum(
                [row["canonical_nodeid"] for row in batch] == [PACKED_LINK_TRACE_NODE]
                for batch in plan) != 1:
            raise ValueError("packed-link trace requires one exact pcc0 singleton")
        receipt["unattempted"] = [row["canonical_nodeid"] for batch in plan for row in batch]
        save(args.out / "batch-plan.json", [[row["canonical_nodeid"] for row in batch] for batch in plan])
        for index, batch in enumerate(plan):
            directory = args.out / f"batch-{index:03}"
            directory.mkdir()
            expected = [row["canonical_nodeid"] for row in batch]
            save(directory / "selection.json", expected)
            workers = campaign_batch_workers(batch, args.domain, args.lane, compile_files, compile_workers, platform=platform)
            env.update(PCC_VALIDATION_SELECTION=str(directory / "selection.json"),
                       PCC_VALIDATION_INVENTORY=str(directory / "inventory"),
                       PCC_VALIDATION_WORKERS=str(workers),
                       PCC_MARKER_REPORT_DIR=str(directory / "marker-reports"))
            batch_environment = packed_link_trace_environment(env, directory, expected, packed_link_trace)
            batch_environment = singleton_compile_environment(batch_environment, batch, args.domain, args.lane)
            code, guard_error = None, None
            timeout_s = campaign_batch_timeout(batch, args.domain, args.lane, platform=platform)
            try:
                code = run_guard(directory, pytest_command(directory, sorted({row["file"] for row in batch}),
                                                           workers=workers), batch_environment, original,
                                 timeout_s=timeout_s)
            except Exception as error:
                guard_error = type(error).__name__ + ": " + str(error)
            batch_files = {row["file"] for row in batch}
            summary = summarize_batch(directory, expected, [row for row in rows if row["file"] in batch_files],
                                      workers=workers)
            save(directory / "outcomes.json", summary)
            if code != 0:
                print_failed_tests(directory / "live.jsonl")
            result = {"directory": directory.name, "returncode": code, "guard_error": guard_error,
                      "workers": workers, **summary}
            if packed_link_trace and expected == [PACKED_LINK_TRACE_NODE]:
                result["packed_link_admission"] = packed_link_trace_receipt(directory)
            proceed, reason = batch_continuation(result)
            result.update(continue_independent_batches=proceed, continuation_reason=reason)
            receipt["batches"].append(result)
            receipt["unattempted"] = [row["canonical_nodeid"] for pending in plan[index + 1:] for row in pending]
            save(args.out / "receipt.json", receipt)
            if not proceed:
                raise ValueError(reason + "; no later batch admitted")
            # Ordinary assertion/fixture failures stay FAIL, but do not suppress
            # independent frozen batches. Resource/session anomalies stop here.
        _CONTENT_DIGESTS.clear()  # The last check reads every file again.
        final_source = identity()
        save(args.out / "source-after.json", final_source)
        if final_source != original:
            raise ValueError("source identity changed after campaign")
        if receipt_compiler is not None and (
                _file_sha256(receipt_compiler["compiler"]) != receipt_compiler["compiler_sha256"]):
            raise ValueError("receipt-selected compiler changed during campaign")
        receipt["status"] = campaign_status(receipt)
    except KeyboardInterrupt as error:
        # Preserve interruption semantics while the existing finally persists
        # a non-running receipt and checks any admitted input/tool closure.
        receipt.update(status="INTERRUPTED", error=type(error).__name__ + ": " + str(error))
        raise
    except Exception as error:
        receipt.update(status="INFRASTRUCTURE_OR_RESOURCE_FAILURE", error=type(error).__name__ + ": " + str(error))
    finally:
        if manifest is not None:
            try:
                if owners.read_manifest(ROOT) != (manifest, manifest_digest):
                    raise ValueError("ownership manifest changed during campaign")
                if required_tools is not None:
                    actual = owners.required_tool_bindings(receipt["coverage"]["obligations"], platform, tool_receipt)
                    save(args.out / "required-tools-after.json", actual)
                    if actual != required_tools:
                        raise ValueError("required PATH tool bindings changed during campaign")
            except Exception as error:
                receipt.update(status="INFRASTRUCTURE_OR_RESOURCE_FAILURE",
                               ownership_closure_error=type(error).__name__ + ": " + str(error))
        if native_inputs is not None:
            try:
                save(args.out / "native-inputs-after.json",
                     ci_validation_native_inputs.verify_after(ROOT, native_inputs))
            except Exception as error:
                receipt.update(status="INFRASTRUCTURE_OR_RESOURCE_FAILURE",
                               native_inputs_error=type(error).__name__ + ": " + str(error))
        if managed_error is not None:
            receipt.update(status="INFRASTRUCTURE_OR_RESOURCE_FAILURE", java_managed_input_error=managed_error)
        if managed_input is not None:
            try:
                checked = java_managed.admit(ROOT, managed_input["directory"], native_inputs)
                if checked != managed_input:
                    raise ValueError("Java managed input changed during the source campaign")
                save(args.out / "java-managed-after.json", checked)
            except Exception as error:
                receipt.update(status="INFRASTRUCTURE_OR_RESOURCE_FAILURE",
                               java_managed_input_error=type(error).__name__ + ": " + str(error))
        if annotation_inputs is not None:
            try:
                checked = bind_java_annotation_inputs(ROOT, env)
                save(args.out / "java-annotation-inputs-after.json", checked)
                if checked != annotation_inputs:
                    raise ValueError("Java annotation prerequisite changed during source campaign")
            except Exception as error:
                receipt.update(status="INFRASTRUCTURE_OR_RESOURCE_FAILURE",
                               java_annotation_inputs_error=type(error).__name__ + ": " + str(error))
        if tool_receipt is not None:
            try:
                if hashlib.sha256(tool_receipt_path.read_bytes()).hexdigest() != tool_receipt_sha:
                    raise ValueError("setup tool receipt changed during source campaign")
                if consumed_rust_receipt is not None:
                    actual = consumed_rust_receipt_identity(tool_receipt, os.environ["PCC_RUSTC_INSTALL_RECEIPT"])
                    if actual != consumed_rust_receipt:
                        raise ValueError("consumed Rust receipt path or bytes changed during source campaign")
                    save(args.out / "consumed-rust-receipt-after.json", actual)
                save(args.out / "tools-after.json", verify_tool_receipt(tool_receipt))
            except Exception as error:
                receipt.update(status="INFRASTRUCTURE_OR_RESOURCE_FAILURE",
                               tool_closure_error=type(error).__name__ + ": " + str(error))
        save(args.out / "receipt.json", receipt)
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as stream:
                stream.write(f"## {args.domain} / {args.lane}: {receipt['status']}\n\n"
                             f"Raw union: {receipt.get('raw_union_count', 'UNRUN')}; lane: {receipt.get('lane_count', 'UNRUN')}; "
                             f"prerequisite UNRUN: {len(receipt['unrun'])}.\n")
    return 0 if receipt["status"] in {"PASS", "NOT_APPLICABLE", "PLATFORM_COVERAGE_PENDING"} else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain", required=True, choices=("cpp", "rust", "java", "go", "shared", "ci-contracts"))
    parser.add_argument("--lane", required=True, choices=LANES)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--platform", choices=tuple(owners.PLATFORMS),
                        help="Explicit source coverage producer; final reconciliation is required")
    parser.add_argument("--java-managed-input", type=Path,
                        help="Separately bound Linux GC0 product for shared/integration only")
    parser.add_argument("--stage1-bundle", type=Path,
                        help="Same-run Linux x86-64 Stage1 bundle required by native-dependent source lanes")
    parser.add_argument("--failed-stage1-download",
                        help="Record the dedicated Mac owner UNRUN after its exact failed Stage1 download")
    return run(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
