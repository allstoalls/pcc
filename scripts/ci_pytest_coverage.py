"""Check that every test passed somewhere in one validation run.

One host cannot run every test: Linux has no Metal and Windows no Mach-O
linker. Each pytest job runs what its host can and records the rest. This
job reads the raw reports of all platforms, and of the source lanes that own
the reference compilers. It fails when a test passed nowhere, unless
NOT_RUN_IN_CI names it with a reason. A test that the source lanes leave to the
complete pytest of one platform must pass on that platform, without exception.
The Stage2/Stage3 and GC pressure tests have jobs of their own, which must pass
on every platform. It runs no test.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ci_bootstrap_partition import OWNERS
from scripts.ci_pytest_shards import (
    SHARD_COUNTS, file_plan, shard_names, test_files,
)
from scripts.ci_validation_owners import COMPLETE_PYTEST_PLATFORMS, read_manifest

PLATFORMS = ("macos-arm64", "linux-x86_64", "linux-aarch64", "windows-x86_64")
METAL = "needs a physical Metal GPU, which no hosted runner has"
STAGE2 = "needs a Stage2 compiler; the bootstrap owner of the integration group builds and checks it"
MESON = "needs a configured NumPy Meson build tree; neither NumPy frontier job builds or qualifies it"
SIMPLEJSON = "needs the pinned simplejson source archive (PCC_SIMPLEJSON_411_SDIST), which no CI job fetches"
UNFINISHED = "a whole project that its source frontend cannot compile yet; PCC_UNFINISHED_PROJECTS runs it"
SPEEDUP = "compares wall-clock times, so it needs a quiet multicore host"
WASM64 = "needs the runtime for wasm64, which the language-targets workflow builds; the pytest jobs have that of their host"
WASM64_PROGRAMS = ("main.c", "library.c", "main.cpp", "main.py", "files.py", "main.go", "slices.go", "main.rs",
                   "Main.java", "Main.scala", "main.ts", "main.scm", "main.ml", "main.pl", "Main.hs")
# Each key is the start of a node name, up to a complete test name.
NOT_RUN_IN_CI = {
    "tests/ds4/test_ds4_primitive_oracle.py::": METAL,
    "tests/gpu_hardware/test_metal_5gc_lifetime_real.py::": METAL,
    "tests/gpu_hardware/test_metal_dlpack_framework.py::": METAL,
    "tests/gpu_hardware/test_metal_dlpack_pcc1.py::": METAL,
    "tests/gpu_hardware/test_metal_tilelang_reduce_sum_runtime.py::": METAL,
    "tests/kernel/test_metal_tilelang_executable_loop_runtime.py::test_executable_scheduled_loop_real_metal_readback[": METAL,
    "tests/kernel/test_structured_fill.py::test_folded_integer_fill_device_readback": METAL,
    "tests/python/test_gpu_metal.py::test_compile_minimal_metal_kernel_when_toolchain_available": METAL,
    "tests/python/test_bootstrap_gate_baseline.py::test_bootstrap_libpython_state_matches_baseline[": STAGE2,
    "tests/python/test_bootstrap_gate_baseline.py::test_bootstrap_pcc2_pcc3_byte_identical[": STAGE2,
    **{f"tests/python/test_pcc1_gc_backend_matrix.py::test_bootstrap_stage_cli_starts_under_gc_backend[{gc}-pcc2-": STAGE2
       for gc in range(5)},
    **{f"tests/integration/test_language_targets.py::test_program_of_a_language_for_a_target[{name}-wasm64-unknown-unknown]": WASM64
       for name in WASM64_PROGRAMS},
    "tests/integration/test_language_targets.py::test_an_object_of_a_target_links_into_a_program[wasm64-unknown-unknown]": WASM64,
    "tests/python/test_boc_benchmarks.py::test_boc_ring_correctness_and_speedup": SPEEDUP,
    "tests/python/test_boc_threading_proof.py::test_pcc_threads_give_real_parallel_speedup": SPEEDUP,
    "tests/python/test_p0_threaded_gc_runtime.py::test_cpu_bound_threads_scale_on_four_cores": SPEEDUP,
    "tests/python/test_vthread_park_in_generators_and_event_fields.py::test_a_generator_whose_body_parks_yields_its_items":
        "an expected failure: a generator cannot park its virtual thread yet",
    "tests/security/test_c_stack_protection.py::test_stack_canary_emitted_for_buffer_function":
        "an expected failure: C functions with a buffer have no stack canary yet",
    "tests/go/test_go_enry_tokenizer_project.py::test_original_tokenizer_packages_compile_with_the_owned_go_frontend":
        UNFINISHED,
    "tests/go/test_math_bits_project.py::test_whole_math_bits_project_owned_and_original_tests": UNFINISHED,
    "tests/java/test_source_commons_numbers_project.py::test_original_primes_whole_project_owned_source_frontier":
        UNFINISHED,
    "tests/integration/test_pcc1_generic_package_abi_matrix.py::test_real_simplejson_source_extension_is_pcc_native":
        SIMPLEJSON,
    "tests/integration/test_pcc1_scientific_build_replacement.py::"
    "test_current_pcc1_replaces_cpython_for_frozen_scientific_build_corpus": SIMPLEJSON,
    "tests/integration/test_pcc1_generic_package_abi_matrix.py::test_numpy_uses_same_pcc_native_loader_and_gc_contract":
        "needs a site with a NumPy that pcc built (PCC_NUMPY_SITE); the NumPy jobs do not publish theirs yet",
    "tests/python/test_m1_simplejson_import_behavior.py::test_real_simplejson_":
        "needs a simplejson built by pcc, which no CI job makes yet",
    "tests/benchmarks/test_value_array_c_like.py::test_value_array_c_like_captured_reference_ir_matches_historical_receipt":
        "needs a captured IR file that was never archived",
    "tests/test_numpy_head_gate.py::test_current_numpy_plan_locks_historical_surface_and_real_link_closure": MESON,
    "tests/test_numpy_head_gate.py::test_owned_plan_preserves_core_inputs_without_delegating_to_host_tools": MESON,
    "tests/test_numpy_head_gate.py::test_package_executor_dry_plan_replays_only_multiarray_umath_closure": MESON,
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def explanation(node):
    return next((reason for start, reason in NOT_RUN_IN_CI.items() if node.startswith(start)), None)


def canonical_node(node):
    """Drop the xdist group suffix, but keep an ``@`` inside the parameters."""
    name, _, group = node.rpartition("@")
    return name if name and "]" not in group else node


def passed_nodes(paths):
    """Tests whose setup, call and teardown all passed, without an xfail."""
    phases = collections.defaultdict(set)
    for path in paths:
        with path.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue  # a killed run can leave a partial last line
                if row.get("event") == "report":
                    good = row["outcome"] == "passed" and "wasxfail" not in row
                    phases[canonical_node(row["nodeid"])].add((row["when"], good))
    complete = {("setup", True), ("call", True), ("teardown", True)}
    return {node for node, rows in phases.items() if rows == complete}


def read_receipt(directory, platform, marker, partition, commit):
    receipt = json.loads((directory / "receipt.json").read_text())
    require((receipt.get("platform"), receipt.get("marker"), receipt.get("partition"))
            == (platform, marker, partition), "pytest receipt belongs to another job")
    require(receipt.get("source", {}).get("commit") == commit, "pytest receipt has another commit")
    return receipt


def read_shards(directories, platform, marker, commit, files):
    """Return the tests of one platform, after checking that no job is missing."""
    expected, transferred, owned, unfinished = set(), [], [], []
    partition = "remainder" if marker == "integration" else "all"
    receipts = [(directory, read_receipt(directory, platform, marker, partition, commit))
                for directory in directories]
    names = [receipt.get("shard") for _, receipt in receipts]
    require(sorted(map(str, names)) == sorted(shard_names(marker, platform)),
            f"{platform}: pytest jobs are missing or repeated: {sorted(map(str, names))}")
    planned = file_plan(files, marker, platform)
    for directory, receipt in receipts:
        shard = receipt["shard"]
        if receipt.get("status") not in ("PASS", "PASS_WITH_GAPS"):
            unfinished.append(receipt.get("shard"))
        inventory = json.loads((directory / "pytest/inventory-gw0.json").read_text())
        require(inventory["shard"] == shard, "inventory belongs to another shard")
        require(inventory["files"] == planned[shard],
                f"{platform}: the jobs do not own every test file according to the source plan")
        owned.extend(inventory["files"])
        expected.update(canonical_node(node) for node in inventory["expected"])
        transferred.extend(canonical_node(node) for node in inventory.get("transferred", []))
    require(sorted(owned) == files, f"{platform}: the jobs do not own every test file exactly once")
    owners = sorted(node for nodes in OWNERS.values() for node in nodes) if marker == "integration" else []
    require(sorted(transferred) == owners, f"{platform}: the jobs left out a test that has no owner")
    return expected, sorted(unfinished)


def owned_tests(root):
    """Marker group -> test -> the platform whose complete pytest must run it."""
    owned = {marker: {} for marker in SHARD_COUNTS}
    for rule in read_manifest(root)[0]["overrides"]:
        platform = rule["platforms"][0]
        if platform in COMPLETE_PYTEST_PLATFORMS:
            owned["integration" if rule["lane"] == "integration" else "not integration"][rule["nodeid"]] = platform
    return owned


def coverage(artifacts, commit, files, marker, owned=None):
    directories = collections.defaultdict(list)
    for path in sorted(artifacts.glob(f"pytest-marker-*/{marker}/receipt.json")):
        receipt = json.loads(path.read_text())
        directories[receipt.get("platform"), receipt.get("partition")].append(path.parent)
    for path in sorted(artifacts.glob("bootstrap-owner-*/receipt.json")):
        directories[json.loads(path.read_text()).get("platform"), "bootstrap"].append(path.parent)
    expected, ran, failed, platforms = set(), set(), [], {}
    owned, owned_result = owned or {}, {}
    for platform in PLATFORMS:
        shards = directories[platform, "remainder" if marker == "integration" else "all"]
        nodes, unfinished = read_shards(shards, platform, marker, commit, files)
        passed = passed_nodes([directory / "pytest/live.jsonl" for directory in shards])
        for owner in OWNERS if marker == "integration" else ():
            rows = directories[platform, owner]
            require(len(rows) == 1, f"{platform}: the {owner} job is missing or repeated")
            if read_receipt(rows[0], platform, marker, owner, commit).get("status") != "PASS":
                unfinished.append(owner)
        platforms[platform] = {
            "tests": len(nodes), "passed": len(nodes & passed),
            "not_run_here": len(nodes - passed), "failed_jobs": unfinished}
        failed += [f"{platform} {name}" for name in unfinished]
        owned_result.update({node: {"platform": platform, "status": "PASS" if node in nodes & passed else "UNRESOLVED"}
                             for node, owner in owned.items() if owner == platform})
        expected |= nodes
        ran |= passed
    lanes = passed_nodes(sorted(artifacts.glob("coverage-*/**/live.jsonl")))
    missing = sorted(expected - ran - lanes)
    owned_failed = sorted(node for node, row in owned_result.items() if row["status"] != "PASS")
    unexplained = [node for node in missing if explanation(node) is None]
    return {"commit": commit, "platforms": platforms, "tests": len(expected),
            "passed_on_a_platform": len(expected & ran),
            "passed_only_in_source_lanes": len((expected & lanes) - ran),
            "not_run_in_ci": {node: explanation(node) for node in missing if explanation(node)},
            "owned_by_complete_pytest": owned_result, "not_passed_on_owner": owned_failed,
            "unexplained": unexplained, "failed_jobs": failed,
            "status": "FAIL" if unexplained or failed or owned_failed else "PASS"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--markers", type=json.loads, required=True, help="JSON list of the marker groups that ran")
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    require(args.markers and set(args.markers) <= set(SHARD_COUNTS), "unknown marker group")
    result = {"status": "FAIL", "markers": {}}
    try:
        owned = owned_tests(ROOT)
        # A run of one marker group cannot show these; it must not hide them.
        result["owned_by_unselected_group"] = {
            marker: tests for marker, tests in owned.items() if marker not in args.markers and tests}
        for marker in args.markers:
            result["markers"][marker] = {"status": "FAIL"}
            try:
                result["markers"][marker] = coverage(
                    args.artifacts, os.environ["GITHUB_SHA"], test_files(ROOT), marker, owned[marker])
            except (OSError, ValueError, KeyError) as error:
                result["markers"][marker]["error"] = type(error).__name__ + ": " + str(error)
        if all(row["status"] == "PASS" for row in result["markers"].values()):
            result["status"] = "PASS"
    finally:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        for marker, tests in result.get("owned_by_unselected_group", {}).items():
            print("not run here: tests owned by the complete pytest group", repr(marker), json.dumps(tests, indent=2))
        for marker, row in result["markers"].items():
            print(marker, json.dumps({key: value for key, value in row.items() if key != "not_run_in_ci"},
                                     indent=2)[:20000])
    require(result["status"] == "PASS", "a test failed, passed nowhere, or did not pass on the platform that owns it")


if __name__ == "__main__":
    main()
