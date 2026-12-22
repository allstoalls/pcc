"""Check that every ordinary test passed somewhere in one validation run.

One host cannot run every test: Linux has no Metal and Windows no Mach-O
linker. Each pytest job runs what its host can and records the rest. This
job reads the raw reports of all platforms, and of the source lanes that own
the reference compilers. It fails when a test passed nowhere, unless
NOT_RUN_IN_CI names it with a reason. It runs no test.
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

from scripts.ci_pytest_shards import SHARD_COUNT, test_files

PLATFORMS = ("macos-arm64", "linux-x86_64", "linux-aarch64", "windows-x86_64")
METAL = "needs a physical Metal GPU, which no hosted runner has"
STAGE2 = "needs a Stage2 compiler; the bootstrap owner of the integration group builds and checks it"
MESON = "needs NumPy's Meson build tree; the NumPy source frontier job owns it"
SPEEDUP = "compares wall-clock times, so it needs a quiet multicore host"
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
    "tests/python/test_boc_benchmarks.py::test_boc_ring_correctness_and_speedup": SPEEDUP,
    "tests/python/test_boc_threading_proof.py::test_pcc_threads_give_real_parallel_speedup": SPEEDUP,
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


def read_platform(directories, platform, commit, files):
    """Return the tests of one platform, after checking that no job is missing."""
    expected, owned, shards, unfinished = set(), [], [], []
    for directory in directories:
        receipt = json.loads((directory / "receipt.json").read_text())
        require(receipt.get("platform") == platform and receipt.get("marker") == "not integration",
                "pytest receipt belongs to another job")
        require(receipt.get("source", {}).get("commit") == commit, "pytest receipt has another commit")
        shards.append(receipt.get("shard"))
        if receipt.get("status") not in ("PASS", "PASS_WITH_GAPS"):
            unfinished.append(receipt.get("shard"))
        inventory = json.loads((directory / "pytest/inventory-gw0.json").read_text())
        require(inventory["shard"] == receipt["shard"], "inventory belongs to another shard")
        expected.update(canonical_node(node) for node in inventory["expected"])
        owned.extend(inventory["files"])
    require(sorted(shards) == [f"{index}/{SHARD_COUNT}" for index in range(1, SHARD_COUNT + 1)],
            f"{platform}: pytest jobs are missing or repeated: {sorted(map(str, shards))}")
    require(sorted(owned) == files, f"{platform}: the jobs do not own every test file exactly once")
    return expected, sorted(unfinished)


def coverage(artifacts, commit, files):
    markers = collections.defaultdict(list)
    for receipt in sorted(artifacts.glob("pytest-marker-*/not integration/receipt.json")):
        markers[json.loads(receipt.read_text()).get("platform")].append(receipt.parent)
    require(set(markers) == set(PLATFORMS), f"platforms with pytest reports: {sorted(map(str, markers))}")
    expected, ran, result = set(), set(), {"commit": commit, "platforms": {}}
    for platform in PLATFORMS:
        nodes, unfinished = read_platform(markers[platform], platform, commit, files)
        passed = passed_nodes([directory / "pytest/live.jsonl" for directory in markers[platform]])
        result["platforms"][platform] = {
            "tests": len(nodes), "passed": len(nodes & passed),
            "not_run_here": len(nodes - passed), "failed_jobs": unfinished}
        expected |= nodes
        ran |= passed
    lanes = passed_nodes(sorted(artifacts.glob("coverage-*/**/live.jsonl")))
    missing = sorted(expected - ran - lanes)
    unexplained = [node for node in missing if explanation(node) is None]
    failed = [f"{name} {shard}" for name, row in result["platforms"].items() for shard in row["failed_jobs"]]
    result.update(tests=len(expected), passed_on_a_platform=len(expected & ran),
                  passed_only_in_source_lanes=len((expected & lanes) - ran),
                  not_run_in_ci={node: explanation(node) for node in missing if explanation(node)},
                  unexplained=unexplained, failed_jobs=failed,
                  status="FAIL" if unexplained or failed else "PASS")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    result = {"status": "FAIL"}
    try:
        result = coverage(args.artifacts, os.environ["GITHUB_SHA"], test_files(ROOT))
    except BaseException as error:
        result["error"] = type(error).__name__ + ": " + str(error)
        raise
    finally:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({key: value for key, value in result.items() if key != "not_run_in_ci"}, indent=2)[:20000])
    require(result["status"] == "PASS", "ordinary tests failed or passed nowhere")


if __name__ == "__main__":
    main()
