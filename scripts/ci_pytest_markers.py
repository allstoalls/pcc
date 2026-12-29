"""Run the complete tests tree with one explicit marker and an existing Stage1.

Both marker groups run on all four native CI platforms in the package workflow.
This is an execution entry, not evidence that the whole suite already passes.
The pressure partition builds its own runtime archive inside its guard. The
ordinary Stage1 bundle is never rebuilt or relabeled as pressure.
"""

from __future__ import annotations

import argparse
from contextlib import nullcontext
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ci_stage1_bundle import (
    PLATFORMS, host_platform, import_bundle, admit_in_place, workflow_lease, valid_digest,
)

from scripts.ci_bootstrap_partition import (
    BOOTSTRAP_NODES, INTEGRATION_SECONDS, ORDINARY_SHARD_SECONDS, OWNERS, PARTITIONS, PRESSURE_MODULE,
    marker_timeout, partition_inventory,
)
from scripts.ci_failed_tests import print_failed_tests
from scripts.ci_pytest_shards import (
    DEFAULT_WORKERS, ORDINARY_WORKERS, WORKERS, ShardCollection, parse_shard,
    torture_shard, torture_partition_inventory, validate_torture_inventory,
)
from scripts.ci_test_temp import fixture_directory

STAGE_GATE_SETTINGS = ("PCC_PYTHON_IR_PASSES", "PCC_PY_FRONTEND_IR_CACHE", "PCC_SELF_BACKEND_OBJECT_CACHE")
TIMEOUTS = {"not integration": ORDINARY_SHARD_SECONDS, "integration": INTEGRATION_SECONDS}
FROZEN_SOURCE = "pcc/ir/optimization/integer_fold_contract.py"
FROZEN_SHA256 = "8591c99dbd7eb97ae73b6151ecc1bab7def1d995a64c0b983e2200ba52df302a"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _stage1_source_matches(source, bound):
    """The bundle transports a strict projection of the full source receipt."""
    return (
        isinstance(source, dict) and isinstance(bound, dict)
        and source.get("clean_commit") is True and bound.get("clean_commit") is True
        and valid_digest(source.get("commit"), 40)
        and valid_digest(source.get("source_sha256"))
        and source["commit"] == bound.get("commit")
        and source["source_sha256"] == bound.get("source_sha256")
    )


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _save_inventory(path, value):
    """Stream the canonical worker inventory, publishing only complete bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        # Each worker owns its path. A unique same-directory temporary also
        # keeps a failed writer from replacing the previous complete receipt.
        with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent,
                prefix="." + path.name + ".", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def _numeric_progress_hash(directory, source, producer, manifest, marker, partition, shard, workers):
    """Bind only the controller's bounded optional checkpoint to this owner."""
    # This helper is called during the guard's finally. If the guard already
    # carries an explicit control exception, do no optional observation; leave
    # that original cancellation alone. A new control exception during an
    # ordinary observation must propagate, not be swallowed as a diagnostic fault.
    if isinstance(sys.exc_info()[1], (KeyboardInterrupt, SystemExit)):
        return None
    try:
        path = directory / "numeric-progress.json"
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_size > 32768:
            return None
        identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        with path.open("rb") as stream:
            if identity(os.fstat(stream.fileno())) != identity(before):
                return None
            raw = stream.read(32769)
            if identity(os.fstat(stream.fileno())) != identity(before):
                return None
        if len(raw) != before.st_size or identity(path.lstat()) != identity(before):
            return None
        row = json.loads(raw)
        keys = ("schema", "source_commit", "run_id", "run_attempt", "manifest_sha256",
                "marker", "partition", "shard", "workers", "qualification")
        exact = ("pcc.ci.marker-observed-progress.v1", source["commit"], producer["run_id"],
                 producer["run_attempt"], manifest, marker, partition, shard, workers, "NOT_EVALUATED")
        if tuple(row.get(key) for key in keys) == exact:
            return hashlib.sha256(raw).hexdigest()
    except Exception:
        pass
    return None


def worker_count(platform_id, partition="all", marker="not integration"):
    """Use the selected outer width without changing independent owners."""
    if partition in OWNERS:
        return DEFAULT_WORKERS
    if marker == "not integration" and partition == "all" and platform_id in ORDINARY_WORKERS:
        return ORDINARY_WORKERS[platform_id]
    return WORKERS.get(platform_id, DEFAULT_WORKERS)


def marker_command(directory, marker, partition="all", workers=DEFAULT_WORKERS):
    require(marker in TIMEOUTS, "unsupported marker expression")
    require(partition in PARTITIONS and (partition == "all" or marker == "integration"), "invalid marker partition")
    paths = {"bootstrap": list(BOOTSTRAP_NODES), "pressure": [PRESSURE_MODULE]}.get(partition, ["tests"])
    # A job with many tests reports every failure in one run.
    stop = ["-x"] if partition in OWNERS else []
    # The bootstrap owner's stage logs are uploaded from its report directory.
    fixtures = directory / "tmp" if partition == "bootstrap" else fixture_directory(directory)
    width = [] if workers == DEFAULT_WORKERS else ["-n", str(workers)]
    return [sys.executable, "-m", "pytest", *stop, "-vv", "--tb=short", *width,
            "-p", "scripts.pytest_live_report", "--pcc-live-report", str(directory / "live.jsonl"),
            "-p", "scripts.ci_pytest_markers", "--junitxml", str(directory / "junit.xml"),
            "--basetemp", str(fixtures), "-m", marker, *paths]


def execution_command(directory, marker, partition="all", platform_id=None):
    if partition == "pressure":
        require(marker == "integration", "the pressure owner requires integration")
        return [sys.executable, str(ROOT / "scripts/ci_pytest_markers.py"),
                "--pressure-owner", str(directory / "pressure")]
    return marker_command(directory, marker, partition, worker_count(platform_id, partition, marker))


def watchdog_command(directory, marker, platform_id=None, *, partition="all"):
    """Use partition time budgets; selected tests retain their own build locks."""
    require(marker in TIMEOUTS, "unsupported marker expression")
    platform_id = platform_id or host_platform()
    require(platform_id != "windows-x86_64", "Windows requires the Job Object guard")
    options = (["--auto-tree-rss-ceiling-bytes", "4294967296", "--min-tree-rss-bytes", "2147483648",
                "--darwin-preflight-reserve-bytes", "536870912"] if platform_id == "macos-arm64"
               else ["--max-tree-rss-bytes", "17179869184"])
    return [sys.executable, str(ROOT / "scripts/run_process_tree_sample.py"),
            "--result", str(directory / "result.json"), "--samples", str(directory / "samples.tsv"),
            "--stdout", str(directory / "target.stdout"), "--stderr", str(directory / "target.stderr"),
            "--cwd", str(ROOT), "--timeout", str(marker_timeout(marker, partition)), *options, "--no-performance-lock",
            "--", *execution_command(directory, marker, partition, platform_id)]


def run_guarded(directory, marker, env, platform_id, *, partition="all"):
    """Use the existing native Windows Job Object or POSIX tree watchdog."""
    timeout = marker_timeout(marker, partition)
    command = execution_command(directory, marker, partition, platform_id)
    if platform_id == "windows-x86_64":
        from scripts.platform_process_watchdog import run
        from scripts.ci_windows_test_temp import TEMP_ENV, owner
        require(TEMP_ENV not in env, "refuse inherited Windows fixture owner")
        fixture_owner = (nullcontext(command) if partition == "bootstrap" else
                         owner(directory, "pressure" if partition == "pressure" else "marker", command))
        record = {"guard": "platform_process_watchdog.run", "status": "RUNNING",
                  "requested_rss_limit": 17179869184, "requested_timeout": timeout,
                  "outer_performance_lock": False}
        save(directory / "result.json", record)
        started = time.monotonic()
        try:
            with fixture_owner as actual:
                if actual != command:
                    # Keep the original argv field for existing receipt readers;
                    # expose the exact Job command independently before admission.
                    save(directory / "command.json", {"argv": command, "original_argv": command,
                          "guarded_argv": actual, "timeout": timeout, "outer_performance_lock": False})
                result = run(actual, cwd=ROOT,
                             env=dict(env, PCC_WORKER_TREE_BUDGET_BYTES="17179869184"),
                             log_path=directory / "target.stdout", timeout=timeout,
                             rss_limit=17179869184)
                require(result["command"] == actual
                        and 0 <= result["peak_tree_rss"] <= 17179869184,
                        "Windows guard command or tree budget differs")
            record.update(result, status="COMPLETE", returncode=0,
                          return_contract="normal return after child exit 0 and Job cleanup/final wait")
        except BaseException as error:
            # A raising guard returns no result; include its cleanup/final wait.
            record.update(status="FAIL", error=type(error).__name__ + ": " + str(error),
                          seconds=time.monotonic() - started)
            raise
        finally:
            save(directory / "result.json", record)
    else:
        from scripts.ci_worker_size_prior_gate import verify_posix_guard
        subprocess.run(watchdog_command(directory, marker, platform_id, partition=partition),
                       cwd=ROOT, env=env, check=True)
        verify_posix_guard(json.loads((directory / "result.json").read_text()), timeout)


def prepare_shared_input(root, manifest):
    """Copy only the original receipt; no symlink privileges or new Stage1."""
    relative = manifest["paths"].get("shared_receipt")
    if relative is None:
        return  # Darwin's integration fixture consumes the admitted compiler directly.
    common = root / "build/platform-bootstrap/shared"
    require(not common.exists() and not common.is_symlink(), "refuse an existing bootstrap input")
    common.mkdir(parents=True)
    shutil.copyfile(root / relative, common / "receipt.json")
    require(digest(common / "receipt.json") == manifest["files"][relative]["sha256"],
            "shared receipt copy differs")


def admitted_stage1(root, manifest_path, runtime_archive):
    """Recheck the explicit CI lease before a bootstrap fixture reuses Stage1.

    No receipt-only fixed-point claim: selected tests still execute Stage2/3.
    A missing/stale input is a hard failure, never permission to rebuild Stage1.
    """
    from scripts.bootstrap_platform import source_identity
    from tests.runtime_fixture_provenance import _verified_test_runtime_archive

    root = Path(root).resolve(strict=True)
    require(digest(manifest_path) == os.environ.get("PCC_CI_STAGE1_MANIFEST_SHA256"),
            "Stage1 admission manifest changed")
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    require(manifest["producer"] == workflow_lease(), "Stage1 workflow lease differs")
    require(manifest["platform"] == host_platform(), "Stage1 host platform differs")
    source = source_identity()
    require(_stage1_source_matches(source, manifest["source"]), "Stage1 source differs")
    compiler = root / manifest["paths"]["compiler"]
    runtime = root / manifest["paths"]["runtime"]
    require(compiler.resolve().is_relative_to(root) and runtime.resolve().is_relative_to(root),
            "Stage1 fixture paths escape checkout")
    require(Path(runtime_archive).resolve(strict=True) == runtime.resolve(strict=True),
            "Stage1 fixture runtime differs")
    for path in (compiler, runtime):
        relative = path.relative_to(root).as_posix()
        require(digest(path) == manifest["files"][relative]["sha256"], "Stage1 fixture bytes differ")
    _verified_test_runtime_archive(runtime, threads=True)
    return compiler


def _marker_go_reference_cache(directory, worker):
    """Declare a fresh worker-local path; the first Go build owns materialization."""
    directory = Path(directory)
    require(directory.is_absolute() and directory.is_dir(),
            "Go reference cache requires an absolute marker report directory")
    require(isinstance(worker, str) and re.fullmatch(r"gw[0-9]+", worker),
            "invalid marker worker ID for Go reference cache")
    base = directory / "go-reference-cache"
    require(not base.is_symlink() and (not base.exists() or base.is_dir()),
            "refuse invalid Go reference cache root")
    cache = base / worker
    if os.path.lexists(cache):
        raise FileExistsError("refuse stale Go reference cache: " + str(cache))
    # The existing reference_build_slot enters exclusive_file_lock exactly
    # when a Go oracle is invoked, creating its parent directories then.
    return cache


def pytest_configure(config):
    """A small plugin records full marker inventory before repository gates."""
    directory = os.environ.get("PCC_MARKER_REPORT_DIR")
    if not directory:
        return
    import pytest
    partition = os.environ.get("PCC_MARKER_PARTITION", "all")
    require(partition in PARTITIONS and (partition == "all" or config.getoption("markexpr") == "integration"),
            "invalid marker partition")
    shard = os.environ.get("PCC_MARKER_SHARD", "")
    files = None
    if shard:
        marker = config.getoption("markexpr")
        require(partition not in OWNERS, "an owner of single tests has no shards")
        owner = ShardCollection(config.rootpath, shard, marker)
        files = list(owner.files)
        config.pluginmanager.register(owner, "pcc-marker-shard")
    if hasattr(config, "workerinput"):
        os.environ.pop("PCC_MARKER_SHARD", None)  # not for a pytest that a test starts
        cache = _marker_go_reference_cache(directory, config.workerinput.get("workerid"))
        os.environ["PCC_GO_REFERENCE_CACHE"] = str(cache)
    else:
        save(Path(directory) / "configuration.json", {
            "marker": config.getoption("markexpr"), "workers": config.getoption("numprocesses"),
            "dist": config.getoption("dist"),
            **({"partition": partition} if partition != "all" else {}),
            **({"shard": shard} if shard else {}),
        })

    class Inventory:
        @pytest.hookimpl(wrapper=True, tryfirst=True)
        def pytest_collection_modifyitems(self, items):
            marker = config.getoption("markexpr")
            require(marker in TIMEOUTS, "unexpected effective marker")
            expected_items = [item for item in items
                              if (item.get_closest_marker("integration") is not None) == (marker == "integration")]
            result = yield
            # xdist's loadgroup hook adds @group to nodeids. Compare the final
            # ids of the same original items, not pre-hook strings.
            expected = [item.nodeid for item in expected_items]
            original_expected = list(expected)
            expected, selected, transferred = partition_inventory(
                expected, [item.nodeid for item in items], partition, files)
            torture_full_selected = None
            if torture_shard(shard, marker):
                require(partition == "remainder" and not transferred, "invalid torture partition")
                torture_full_selected = list(selected)
                expected, selected = torture_partition_inventory(expected, selected, shard)
            if partition == "remainder":
                selected_set = set(selected)
                moved = [item for item in items if item.nodeid not in selected_set]
                config.hook.pytest_deselected(items=moved)
                items[:] = [item for item in items if item.nodeid in selected_set]
            worker = getattr(config, "workerinput", {}).get("workerid", "controller")
            _save_inventory(Path(directory) / ("inventory-" + worker + ".json"), {
                "marker": marker, "expected": expected, "selected": selected,
                "gated_out": sorted(set(expected) - set(selected)),
                "unexpected": sorted(set(selected) - set(expected)),
                **({"partition": partition, "original_expected": original_expected, "transferred": transferred}
                   if partition != "all" else {}),
                **({"shard": shard, "files": files} if shard else {}),
                **({"torture_full_selected": torture_full_selected} if torture_full_selected is not None else {}),
            })
            return result

    config.pluginmanager.register(Inventory(), "pcc-complete-marker-inventory")


def summarize(directory, marker, partition="all", shard="", workers=DEFAULT_WORKERS):
    inventories = [json.loads(path.read_text()) for path in sorted(directory.glob("inventory-gw*.json"))]
    require(len(inventories) == workers, "all worker inventories are required")
    first = inventories[0]
    require(all(row == first for row in inventories), "worker selection differs")
    if torture_shard(shard, marker):
        require(partition == "remainder", "invalid torture partition")
        validate_torture_inventory(first, shard)
    elif partition != "all":
        require(first.get("partition") == partition, "inventory partition differs")
        expected, selected, transferred = partition_inventory(
            first["original_expected"], first["selected"], partition, first.get("files"))
        require((expected, selected, transferred) == (first["expected"], first["selected"], first["transferred"]),
                "partition inventory changed")
    configuration = json.loads((directory / "configuration.json").read_text())
    require(configuration == {"marker": marker, "workers": workers, "dist": "loadgroup",
                              **({"partition": partition} if partition != "all" else {}),
                              **({"shard": shard} if shard else {})}
            and first.get("shard", "") == shard
            and first["marker"] == marker and not first["unexpected"], "marker/default scheduling changed")
    events = [json.loads(line) for line in (directory / "live.jsonl").read_text().splitlines()]
    start = next(row for row in events if row["event"] == "start")
    require(start["markexpr"] == marker and not any(start[key] for key in
            ("keyword", "ignore", "ignore_glob", "deselect", "collect_only", "override_ini", "noconftest", "confcutdir", "lf", "stepwise", "stepwise_skip")),
            "pytest selection was narrowed or collection substituted")
    require(events[-1]["event"] == "finish" and events[-1]["exitstatus"] == 0, "pytest did not complete successfully")
    if torture_shard(shard, marker):
        starts = [row for row in events if row["event"] == "start"]
        selections = [row for row in events if row["event"] == "collected"]
        finishes = [row for row in events if row["event"] == "finish"]
        require(len(starts) == len(selections) == len(finishes) == 1
                and start.get("workers") == workers and start.get("dist") == "loadgroup"
                and selections[0].get("nodeids") == first["selected"]
                and finishes[0].get("testscollected") == len(first["selected"])
                and finishes[0].get("testsfailed") == 0,
                "torture live collection or completion changed")
    reports = [row for row in events if row["event"] == "report"]
    selected = set(first["selected"])
    require(selected, "empty marker selection")
    require({row["nodeid"] for row in reports} == selected, "selected tests did not all execute")
    incomplete = []
    by_node = {}
    for row in reports:
        phases = by_node.setdefault(row["nodeid"], {})
        require(row["when"] not in phases, "duplicate phase report")
        phases[row["when"]] = row
    for node in sorted(selected):
        phases = by_node[node]
        if set(phases) != {"setup", "call", "teardown"} or any(
                row["outcome"] != "passed" or "wasxfail" in row for row in phases.values()):
            incomplete.append({"nodeid": node, "reports": list(phases.values())})
    return {"marker": marker, "status": "PASS_WITH_GAPS" if first["gated_out"] or incomplete else "PASS",
            "marker_count": len(first["expected"]), "selected_count": len(selected),
            "gated_out": first["gated_out"], "skipped_or_xfailed": incomplete,
            "claim": f"the exact {partition} owner only" if partition in OWNERS else
                     "one job of a marker group; ci_pytest_coverage.py checks the whole group"}


def pressure_build_environment(env):
    """Only the explicit owned build may provision; test routing stays native."""
    value = dict(env)
    for name in ("PCC_RUNTIME_ARCHIVE", "PCC_THREADED_RUNTIME_ARCHIVE",
                 "PCC_TEST_COMPILER", "PCC_PLATFORM_TEST_COMPILER", "PCC_CURRENT_PCC1",
                 "PCC_REQUIRE_CURRENT_PCC1", "PCC_TEST_COMPILER_ROUTED",
                 "PCC_TEST_COMPILER_LOG", "PCC_TEST_COMPILER_STRICT", "PCC_TEST_COMPILER_HASH_INPUTS"):
        value.pop(name, None)
    value.update(PCC_TEST_NO_NATIVE_PROVISIONING="0", PCC_NO_AUTO_PCC1="1",
                 PCC_RUNTIME_GC_STRESS_EVERY="3")
    # Worker widths, tree budget and deadline are inherited without alteration.
    return value


def pressure_test_environment(directory, env):
    """The pressure tests use the archive that their owner builds."""
    runtime = str(directory / "runtime/libpy_runtime_pcc_py.a")
    return dict(env, PCC_RUNTIME_ARCHIVE=runtime, PCC_THREADED_RUNTIME_ARCHIVE=runtime,
                PCC_RUNTIME_GC_STRESS_EVERY="3", PCC_GC_PRESSURE_NATIVE="1",
                PCC_TEST_COMPILER_HASH_INPUTS="1", PCC_MARKER_REPORT_DIR=str(directory),
                PCC_TEST_COMPILER_LOG=str(directory / "pcc1-routing.jsonl"))


def pressure_test_command(directory):
    from scripts.ci_windows_test_temp import pressure_command
    return pressure_command(marker_command(directory, "integration", "pressure"))


def pressure_fixture_root(directory, command):
    # Use the actual owner's command, not any path reported by the compiler.
    require(command == pressure_test_command(directory) and command.count("--basetemp") == 1,
            "pressure fixture command differs from its active owner")
    root = Path(command[command.index("--basetemp") + 1])
    require(root.is_absolute(), "pressure fixture root must be absolute")
    return root


def verify_pressure_routing(path, compiler, runtime, *, fixture_root=None):
    """Require the fixture's one real native compile, not merely an attempt."""
    from tests.python.test_gc_pressure_native import PROGRAM

    rows = [json.loads(line) for line in path.read_text().splitlines()]
    require(len(rows) == 2, "pressure compiler routing must contain one attempt and completion")
    attempt, complete = rows
    require(attempt.get("event") == "attempt" and complete.get("event") == "complete"
            and attempt.get("invocation") and attempt["invocation"] == complete.get("invocation")
            and complete.get("outcome") == "passed" and complete.get("returncode") == 0,
            "pressure native compile did not complete successfully")
    require(all(row.get("route") == "native" and row.get("kind") == "compile_python"
                and row.get("compiler") == str(compiler)
                and row.get("runtime_archive") == str(runtime)
                and row.get("test", "").startswith(PRESSURE_MODULE + "::") for row in rows),
            "pressure compiler/runtime/execution owner differs")
    inputs = attempt["inputs"]
    require(inputs == complete["inputs"] == complete["inputs_after"],
            "pressure compile inputs changed")
    require(inputs["compiler"] == {"path": str(compiler.resolve(strict=True)), "sha256": digest(compiler)}
            and inputs["runtime"] == {"path": str(runtime.resolve(strict=True)), "sha256": digest(runtime)},
            "pressure compiler or archive bytes differ")
    root = (fixture_directory(path.parent) if fixture_root is None else fixture_root).resolve(strict=True)
    output = complete["output"]
    require(attempt["output_path"] == complete["output_path"] == output["path"],
            "pressure output identity differs")
    require(len(inputs["objects"]) == 1, "pressure guard object is missing or duplicated")
    records = [inputs["source"], inputs["objects"][0], output]
    paths = [Path(row["path"]).resolve(strict=True) for row in records]
    require(all(item.is_relative_to(root) for item in paths)
            and paths[0].parent == paths[1].parent == paths[2].parent
            and [item.name for item in paths] == ["pressure.py", "guards.o", "pressure"],
            "pressure source/object/output escapes its fixture directory")
    require(all(row["sha256"] == digest(item) for row, item in zip(records, paths)),
            "pressure source/object/output bytes changed")
    require(paths[0].read_text() == PROGRAM, "pressure program differs from the original fixture")
    return {"status": "PASS", "log_sha256": digest(path), "native_compiles": 1}


def execute_pressure_owner(directory):
    """Called only as a child of the integration process-tree guard."""
    from scripts.bootstrap_platform import source_identity
    from scripts.file_lock import exclusive_file_lock, performance_lock_path
    from tests.runtime_fixture_provenance import _verified_test_runtime_archive

    manifest_path = Path(os.environ["PCC_CI_STAGE1_MANIFEST"])
    manifest = json.loads(manifest_path.read_text())
    source = source_identity()
    runtime = directory / "runtime/libpy_runtime_pcc_py.a"
    compiler = ROOT / manifest["paths"]["compiler"]
    receipt = {"status": "RUNNING", "source": source, "producer": manifest["producer"],
               "platform": manifest["platform"], "manifest_sha256": digest(manifest_path),
               "runtime_build_owner": "host CPython pcc0, owned frontend/emitter/archive builder",
               "guard_helper_owner": "host CPython pcc0 C frontend and owned object emitter",
               "program_compile_owner": "admitted native pcc1, strict route",
               "program_execution_owner": "emitted native program, six original collector cases",
               "claim": "pressure runtime execution only; not Stage2/3 or fixed-point acceptance",
               "interval": 3, "build": "UNRUN", "tests": "UNRUN"}
    save(directory / "receipt.json", receipt)
    try:
        require(_stage1_source_matches(source, manifest["source"])
                and manifest["producer"] == workflow_lease()
                and manifest["platform"] == host_platform(), "pressure lease/source/platform differs")
        require(receipt["manifest_sha256"] == os.environ["PCC_CI_STAGE1_MANIFEST_SHA256"],
                "pressure admission manifest changed")
        require(os.environ["PCC_TEST_COMPILER"] == str(compiler)
                and os.environ["PCC_RUNTIME_ARCHIVE"] == str(runtime)
                and os.environ["PCC_THREADED_RUNTIME_ARCHIVE"] == str(runtime)
                and os.environ["PCC_RUNTIME_GC_STRESS_EVERY"] == "3"
                and os.environ["PCC_GC_PRESSURE_NATIVE"] == "1"
                and os.environ["PCC_TEST_NO_NATIVE_PROVISIONING"] == "1",
                "pressure test environment differs")
        require(not runtime.parent.exists(), "refuse an existing pressure archive directory")
        # The pressure fixture has no performance lock of its own; the builder
        # retains its runtime lock. Lock admission, build, pytest and cleanup
        # share the one outer deadline.
        with exclusive_file_lock(performance_lock_path(ROOT), blocking=False):
            command = [sys.executable, "-m", "pcc.frontends.python.owned_runtime_build",
                       "--runtime-dir", str(ROOT / "pcc/runtime"), "--target", manifest["target"],
                       "--output", str(runtime)]
            from scripts.ci_windows_test_temp import TEMP_ENV
            tests = pressure_test_command(directory)
            fixture_root = pressure_fixture_root(directory, tests)
            tests_env = dict(os.environ)
            tests_env.pop(TEMP_ENV, None)
            save(directory / "command.json", {"build": command,
                 "tests": tests,
                 "budget": "inside the original integration guard; no fresh allowance"})
            receipt["build"] = "RUNNING"
            save(directory / "receipt.json", receipt)
            subprocess.run(command, cwd=ROOT, env=pressure_build_environment(os.environ), check=True)
            archive, provenance = _verified_test_runtime_archive(runtime, threads=True)
            require(archive == runtime.resolve(), "pressure archive path differs")
            files = {str(path): digest(path) for path in (
                runtime, Path(str(runtime) + ".provenance.json"), Path(str(runtime) + ".capi_syms"))}
            receipt.update(build="PASS", archive_files=files, provenance=provenance, tests="RUNNING")
            save(directory / "receipt.json", receipt)
            subprocess.run(tests, cwd=ROOT, env=tests_env, check=True)
            summary = summarize(directory, "integration", "pressure")
            require(summary["status"] == "PASS" and summary["selected_count"] == 6,
                    "pressure cases missing, gated, skipped or xfailed")
            routing = verify_pressure_routing(directory / "pcc1-routing.jsonl", compiler, runtime,
                                              fixture_root=fixture_root)
            _verified_test_runtime_archive(runtime, threads=True)
            require(all(digest(path) == value for path, value in files.items()),
                    "pressure archive bytes changed during tests")
            require(source_identity() == source and digest(manifest_path) == receipt["manifest_sha256"]
                    and all(digest(ROOT / name) == row["sha256"] for name, row in manifest["files"].items()),
                    "source or admitted ordinary Stage1 artifacts changed during pressure tests")
            receipt.update(status="PASS", tests="PASS", summary=summary, routing=routing)
    except BaseException as error:
        for phase in ("build", "tests"):
            if receipt[phase] == "RUNNING":
                receipt[phase] = "FAIL"
        receipt.update(status="FAIL", error=type(error).__name__ + ": " + str(error))
        raise
    finally:
        save(directory / "receipt.json", receipt)


SHARED_MANAGED_TEST = "tests/runtime_shared/test_managed_owned.py"


def shared_managed_owner(root, platform, marker, partition, shard):
    if platform != "linux-x86_64" or marker != "integration" or partition != "remainder":
        return False
    from scripts.ci_pytest_shards import shard_files

    require((Path(root) / SHARED_MANAGED_TEST).is_file(), "missing shared managed test owner")
    return SHARED_MANAGED_TEST in shard_files(root, shard, marker)


def admit_shared_managed(directory, source, lease, bundle_path, runtime):
    """Reuse the producer's bound companion without provisioning in a shard."""
    from scripts import ci_validation_java_managed as managed

    native = {"owner": "same_workflow_stage1_producer", "source": source,
              "lease": lease, "manifest_sha256": digest(bundle_path / "manifest.json"),
              "runtime": str(runtime)}
    updates = {}
    try:
        if directory is None:
            raise ValueError("missing explicit shared managed input")
        state = managed.admit(ROOT, directory, native)
        updates["PCC_SHARED_MANAGED_OBJECT"] = str(Path(state["directory"]) / managed.OBJECT)
        return state, native, updates
    except Exception as error:
        # Keep the actual owning nodes selected. Their fixture fails with the
        # concrete admission error instead of rebuilding or silently skipping.
        updates["PCC_CI_SHARED_MANAGED_INPUT_ERROR"] = type(error).__name__ + ": " + str(error)
        return None, native, updates


def admit_library(directory, target, compiler):
    """Use the library that this platform's wheel job compiled.

    A run whose wheel job did not get that far still tests. Its programs then
    compile the library themselves, which the receipt says.
    """
    from scripts.ci_library_objects import install

    if directory is None or not directory.is_dir():
        return {"status": "ABSENT"}
    return {"status": "INSTALLED", **install(directory, ROOT, target, compiler)}


def object_cache_settings(home):
    """Keep compiled modules for the whole job, although a guard watches it.

    Without a named directory a guarded compile keeps nothing, and each test
    program compiles every library module that it imports.
    """
    from pcc.frontends.python import module_object_cache

    # The directory that a test without these settings uses too. One job
    # compiles more than the ordinary limit, and the runner is discarded.
    return {module_object_cache.DIRECTORY_ENV: str(Path(home) / ".cache" / "pcc" / "module-objects"),
            module_object_cache.BYTES_ENV: str(4 * 1024 ** 3)}


def run(args):
    from scripts.ci_worker_size_prior_gate import environment
    from scripts.bootstrap_platform import source_identity, build_configuration
    from tests.runtime_fixture_provenance import _verified_test_runtime_archive

    partition = getattr(args, "partition", "all")
    require(partition in PARTITIONS and (partition == "all" or args.marker == "integration"), "invalid marker partition")
    require(bool(getattr(args, "in_place", False)) == (partition == "bootstrap"), "only bootstrap owner admits in place")
    shard = getattr(args, "shard", None) or ""
    require(bool(shard) == (partition not in OWNERS), "every job except an owner runs one shard")
    require(args.marker != "integration" or partition != "all", "an integration job needs its partition")
    if shard:
        parse_shard(shard, args.marker)
    out = args.out.resolve()
    require(not out.exists(), "refuse stale marker receipts")
    out.mkdir(parents=True)
    receipt = {"status": "RUNNING", "marker": args.marker, "platform": args.platform,
               "partition": partition, **({"shard": shard} if shard else {}),
               "timeout_s": marker_timeout(args.marker, partition), "outer_performance_lock": False,
               "memory_policy": "Darwin: auto 2-4 GiB, 512 MiB reserve; Linux/Windows: 16 GiB",
               "lock_owner": "selected tests retain their existing bootstrap/build locks"}
    try:
        require(not os.environ.get("PCC_PLATFORM_TEST_COMPILER"),
                "refuse inherited platform compiler override")
        require(not os.environ.get("PCC_GC_PRESSURE_NATIVE")
                and os.environ.get("PCC_RUNTIME_GC_STRESS_EVERY", "0") in ("", "0")
                and not os.environ.get("PCC_MARKER_SHARD")
                and not os.environ.get("PCC_TEST_COMPILER_HASH_INPUTS"),
                "refuse inherited pressure configuration for the ordinary Stage1 runtime")
        require(args.platform == host_platform(), "runner platform differs from matrix")
        require(not any(name in os.environ for name in (
            "PCC_SHARED_MANAGED_OBJECT", "PCC_CI_SHARED_MANAGED_INPUT_ERROR")),
            "refuse inherited shared managed input overrides")
        needs_managed = shared_managed_owner(ROOT, args.platform, args.marker, partition, shard)
        managed_directory = getattr(args, "shared_managed_input", None)
        require(needs_managed or managed_directory is None, "unexpected shared managed input for marker lane")
        source = source_identity()
        lease = workflow_lease()
        admit = admit_in_place if partition == "bootstrap" else import_bundle
        manifest = admit(ROOT, args.bundle, source["commit"], args.platform, lease)
        require(source["source_sha256"] == manifest["source"]["source_sha256"], "checkout source digest differs")
        if partition != "bootstrap":
            require(args.research_source is not None and digest(args.research_source / FROZEN_SOURCE) == FROZEN_SHA256,
                    "required frozen 85b0 research source is missing or differs")
        runtime = ROOT / manifest["paths"]["runtime"]
        compiler = ROOT / manifest["paths"]["compiler"]
        env = environment()
        # environment() first rejects an inherited compiler override. Only the
        # already admitted same-run/source executable may then own API/CLI
        # compilation. Pure internal unit calls are still host-unit evidence;
        # direct C APIs need their own native artifact boundary.
        env.update(PCC_RUNTIME_ARCHIVE=str(runtime), PCC_THREADED_RUNTIME_ARCHIVE=str(runtime),
                   PCC_CURRENT_PCC1=str(compiler), PCC_REQUIRE_CURRENT_PCC1="1", PCC_NO_AUTO_PCC1="1",
                   PCC_TEST_COMPILER=str(compiler), PCC_TEST_COMPILER_STRICT="1",
                   PCC_PLATFORM_TEST_COMPILER=str(compiler),
                   PCC_TEST_COMPILER_LOG=str(out / "pytest" / "pcc1-routing.jsonl"),
                   PCC_TEST_NO_NATIVE_PROVISIONING="1", UV_PYTHON_DOWNLOADS="never",
                   # The job synced its environment. Parallel `uv run pcc` calls
                   # must not reinstall it under each other.
                   UV_NO_SYNC="1",
                   PCC_RUN_CPYTHON_REFERENCE="1",
                   PCC_CI_STAGE1_MANIFEST=str((args.bundle / "manifest.json").resolve()),
                   PCC_CI_STAGE1_MANIFEST_SHA256=digest(args.bundle / "manifest.json"),
                   PCC_MARKER_REPORT_DIR=str(out / "pytest"), PCC_MARKER_PARTITION=partition)
        if shard:
            # The Stage gates compile with the IR passes and caches turned off.
            # The tests check the defaults that every other user of pcc gets.
            for name in STAGE_GATE_SETTINGS:
                env.pop(name, None)
                os.environ.pop(name, None)
            # Turn on the tests that wait for an explicit pcc1 or stress run.
            env.update(PCC_MARKER_SHARD=shard, PCC1=str(compiler), PCC1_BINARY=str(compiler),
                       PCC_ACQUIRE_TEST_PCC1=str(compiler),
                       PCC_PCC1_THREADED_GC_STRESS_RUNS="3", PCC_JAVA_REFERENCE="1",
                       **object_cache_settings(Path.home()))
            receipt["library_objects"] = admit_library(
                getattr(args, "library_objects", None), manifest["target"], compiler)
        if args.research_source is not None:
            env.update(PCC_RESEARCH_SOURCE=str(args.research_source.resolve()), PCC_RESEARCH_BASELINE_SOURCE=str(ROOT))
        os.environ.update(env)
        _verified_test_runtime_archive(runtime, threads=True)
        managed_state = None
        if needs_managed:
            managed_state, managed_native, updates = admit_shared_managed(
                managed_directory, source, lease, args.bundle, runtime)
            env.update(updates)
            os.environ.update(updates)
            receipt["shared_managed_input"] = managed_state if managed_state is not None else {
                "status": "FAILED", "error": updates["PCC_CI_SHARED_MANAGED_INPUT_ERROR"]}
        shared_path = manifest["paths"].get("shared_receipt")
        if shared_path is not None:
            shared = json.loads((ROOT / shared_path).read_text())
            require(shared["source"] == source and shared["configuration"] == build_configuration(manifest["target"]),
                    "shared bootstrap inputs differ")
        prepare_shared_input(ROOT, manifest)
        receipt.update(source=source, producer=manifest["producer"], bundle=manifest,
                       manifest_sha256=digest(args.bundle / "manifest.json"))
        save(out / "receipt.json", receipt)
        directory = out / "pytest"
        directory.mkdir()
        reports = directory
        if partition == "pressure":
            reports = directory / "pressure"
            reports.mkdir()
            env = pressure_test_environment(reports, env)
        command = execution_command(directory, args.marker, partition, args.platform)
        save(directory / "command.json", {"argv": command,
                                          "timeout": marker_timeout(args.marker, partition), "outer_performance_lock": False})
        timing_fresh = {}
        if partition == "bootstrap" and args.platform in ("linux-x86_64", "linux-aarch64"):
            try:
                from scripts.ci_bootstrap_timing_summary import fresh_stages
                timing_fresh = fresh_stages(ROOT, args.platform)
            except BaseException:
                pass
        started = time.monotonic()
        guard_failed = False
        try:
            run_guarded(directory, args.marker, env, args.platform, partition=partition)
        except Exception:
            guard_failed = True
            raise
        finally:
            receipt["guard_elapsed_s"] = time.monotonic() - started
            if (directory / "result.json").is_file():
                receipt["guard_result_sha256"] = digest(directory / "result.json")
            if shard and receipt.get("guard_result_sha256"):
                try:
                    progress = _numeric_progress_hash(directory, source, manifest["producer"], receipt["manifest_sha256"],
                                                      args.marker, partition, shard, worker_count(args.platform, partition, args.marker))
                    if progress is not None:
                        receipt["numeric_progress_sha256"] = progress
                except Exception:
                    pass
            if timing_fresh:
                try:
                    from scripts.ci_bootstrap_timing_summary import retain
                    retain(ROOT, out, source, manifest["producer"], receipt["manifest_sha256"],
                           directory / "result.json", receipt.get("guard_result_sha256"),
                           command, marker_timeout(args.marker, partition), args.platform, timing_fresh)
                except BaseException:
                    pass
            if guard_failed:
                print_failed_tests(reports / "live.jsonl")
        if partition == "pressure":
            require(json.loads((reports / "receipt.json").read_text())["status"] == "PASS",
                    "the pressure owner did not finish its own checks")
        receipt.update(summarize(reports, args.marker, partition, shard,
                                 worker_count(args.platform, partition, args.marker)))
        # A shard may record tests that this host cannot run. The coverage job
        # (ci_pytest_coverage.py) then requires each of them to pass elsewhere.
        require(receipt["status"] == "PASS" or shard and receipt["status"] == "PASS_WITH_GAPS",
                "strict selection has missing, gated, skipped or xfailed cases")
        if managed_state is not None:
            from scripts import ci_validation_java_managed as managed
            require(managed.admit(ROOT, managed_state["directory"], managed_native) == managed_state,
                    "admitted shared managed input changed during tests")
        require(source_identity() == source, "source changed during tests")
        require(digest(args.bundle / "manifest.json") == env["PCC_CI_STAGE1_MANIFEST_SHA256"],
                "admission manifest changed during tests")
        require(all(digest(ROOT / name) == row["sha256"] for name, row in manifest["files"].items()),
                "admitted artifacts changed during tests")
    except BaseException as error:
        receipt.update(status="FAIL", error=type(error).__name__ + ": " + str(error))
        raise
    finally:
        save(out / "receipt.json", receipt)
    return receipt


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "--pressure-owner":
        require(len(argv) == 2, "the pressure owner requires exactly one report directory")
        execute_pressure_owner(Path(argv[1]).resolve(strict=True))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--marker", choices=tuple(TIMEOUTS), required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--platform", choices=tuple(PLATFORMS), required=True)
    parser.add_argument("--research-source", type=Path)
    parser.add_argument("--shared-managed-input", type=Path)
    parser.add_argument("--library-objects", type=Path,
                        help="the directory of the library that this run's wheel job compiled")
    parser.add_argument("--partition", choices=PARTITIONS, default="all")
    parser.add_argument("--shard", help="run job I of N of a marker group, as I/N")
    parser.add_argument("--in-place", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args(argv))


if __name__ == "__main__":
    main()
