"""Compare native frontend work up to the deferred codegen handoff on macOS.

The input is a sealed compiler source tree and a known-good Stage2 plan.
The plan supplies expected data only. No worker command in it is executed.
Run inside the external process-tree guard, with the trial driver owning
the performance lock for each rotating triple.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from scripts import pcc_indexed_capture as capture, pcc_optimization_trials as trials
from scripts import perf_host_load as host, run_pcc_compile_ab as ab, run_process_tree_sample as sampler
from scripts import run_pcc_deferred_link as deferred
from scripts.pcc_optimization_opportunities import require
from scripts.run_pcc_stage1_build import _require_immutable_source
from scripts.verify_nolibpython import check_native_linkage


def products(path, compiler, runtime, source, sources):
    """Bind every tree, the export table and each ordered singleton assignment."""
    root = path.parent
    capture._path(str(path), root=root)
    plan = deferred.read_codegen_plan(path)
    require(plan["worker"] == compiler and plan["runtime"] == runtime and plan["indexed_process_split"],
            "unexpected frontend plan inputs")
    artifacts = capture._path(str(plan["artifacts"]), root=root, directory=True)
    for field in ("output", "profile", "inputs"):
        require(plan[field].parent == root, "unexpected deferred output location")
    count = plan["module_count"]
    manifests = plan["manifests"]
    first = capture._worker(manifests[0], source=source, source_files=sources,
                            artifact_root=artifacts, output=root)
    require(len(first["modules"]) == count, "incomplete frontend module list")
    trees, exports = first["ast"], first["exports"]
    expected = first["rows"]
    indices = []
    shared = expected[2:-1]
    # Only the result path and assigned ordinal may vary. Check the full
    # module inventory once and compare the remaining copies as text.
    for manifest in manifests:
        rows = capture._path(str(manifest), root=root).read_text(encoding="utf-8").splitlines()
        require(len(rows) == len(expected) and rows[0] == expected[0] and rows[2:-1] == shared,
                "inconsistent frontend worker context")
        require(manifest.parent == trees.parent / "manifests"
                and Path(rows[1]).parent == trees.parent / "results"
                and Path(rows[1]).name == manifest.with_suffix(".tsv").name,
                "unexpected worker result path")
        indices.append(capture._integer(rows[-1]))
    require(sorted(indices) == list(range(count)), "missing or repeated frontend assignment")
    files = {f"module_{i}.json" for i in indices}
    marks = trees / "replaced_definitions.json"
    if marks.exists():
        files.add(marks.name)
    require({p.name for p in trees.iterdir()} == files, "frontend tree inventory differs")
    lifted = [trials.sha(capture._path(str(trees / f"module_{i}.json"), root=trees)) for i in range(count)]
    # The reader mapping is keyed by module. Preserve each module's name order.
    replaced = capture._json(capture._path(str(marks), root=trees)) if marks.exists() else {}
    return dict(modules=count, ast=trials.digest(lifted), exports=trials.sha(exports),
                replacements=trials.digest(replaced), jobs=trials.digest([
                    expected[6:-1], indices, plan["oversized_count"], plan["safe_jobs"],
                ]))


def _measure(compiler, source, runtime, directory, sources, rss_limit, timeout):
    directory.mkdir()
    image = directory / "pcc2"
    plan = directory / "pcc2.pcc-codegen-plan"
    profile = directory / "frontend.json"
    clock = directory / "time"
    # Retain the live tree budget and observation files from this sampler.
    # Compiler settings from an outer build cannot select the work measured.
    unset = [part for key in os.environ if key.startswith("PCC_") and not key.startswith("PCC_WORKER_TREE_")
             for part in ("-u", key)]
    env = dict(
        PATH="/nonexistent", HOME=directory, TMPDIR=directory, XDG_CACHE_HOME=directory / "cache",
        CC="/nonexistent", CXX="/nonexistent", AR="/nonexistent", LD="/nonexistent", PYTHONHASHSEED="0",
        PCC_REPO_ROOT=source, PCC_SOURCE_ROOT=source, PCC_RUNTIME_ARCHIVE=runtime,
        PCC_RUNTIME_CC="pcc", PCC_RUNTIME_HIGH="py", PCC_SELF_LINK="pcc", PCC_NO_AUTO_PCC1="1",
        PCC_HOST_PYTHON="/nonexistent", PCC_HOST_PCC="/nonexistent", PCC_PYTHON_IR_PASSES="off",
        PCC_PY_FRONTEND_IR_CACHE="0", PCC_SELF_BACKEND_OBJECT_CACHE="0", PCC_PY_FRONTEND_JOBS="auto",
        PCC_PY_FRONTEND_WORKER_TIMING="1", PCC_DIRECT_INDEXED_KERNEL_CAPTURE="1",
        PCC_DIRECT_INDEXED_KERNEL_EMIT="1", PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK="1",
        PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND="1", PCC_DEFER_FRONTEND_CODEGEN_PLAN=plan,
        PCC_DEFER_FRONTEND_OUTPUT=image, PCC_DEFER_SELF_LINK_PLAN=directory / "pcc2.pcc-link-plan",
    )
    args = sampler._parser().parse_args([
        "--no-performance-lock", "--cwd", str(source), "--timeout", str(timeout),
        "--max-tree-rss-bytes", str(rss_limit), "--darwin-preflight-reserve-bytes", str(4 << 30),
        "--result", str(directory / "tree.json"), "--samples", str(directory / "samples.tsv"),
        "--stdout", str(directory / "stdout"), "--stderr", str(directory / "stderr"),
        "--", "/usr/bin/env", "-u", "PYTHONPATH", *unset, *(f"{k}={v}" for k, v in env.items()),
        str(ab.TIME_BINARY), "-lp", "-o", str(clock), str(compiler), "--profile-json", str(profile),
        "--backend", "self", str(source / "pcc/__main__.py"), "-o", str(image),
    ])
    before = host.sample()
    tree = sampler.run(args)
    load = host.window(before, host.sample(), os.cpu_count())
    require(tree["status"] == "COMPLETE" and tree["returncode"] == 0 and not image.exists()
            and not tree.get("post_exit_cleanup_pids"), "frontend did not stop at its handoff")
    outputs = products(plan, compiler, runtime, source, sources)
    report = capture._json(profile)
    counters = report["counters"]
    require(counters["multi_frontend_codegen_deferred"] == 1
            and counters["multi_files"] == counters["multi_frontend_action_modules_compiled"] == outputs["modules"]
            and counters["multi_frontend_action_cache_hits"] == counters["multi_frontend_kept_object_hits"] == 0,
            "frontend did not prepare all modules")
    metrics = ab.parse_time_output(clock.read_text())
    return dict(**metrics, elapsed_s=metrics["wall_s"], tree_rss_bytes=tree["peak_tree_rss_bytes"],
                exports_ms=report["phase_totals_ms"]["multi_frontend_export_parallel"],
                objects=outputs), load


def compare(compilers, source, runtime, baseline_plan, out, *, factor, idea, pairs=5, timeout=600,
            rss_limit=16 << 30):
    """Measure isolated plan generation, excluding deferred workers and linking."""
    require(sys.platform == "darwin" and set(compilers) == set(trials.ARMS), "expected three Darwin arms")
    require(all(p.is_absolute() for p in (*compilers.values(), source, runtime, baseline_plan, out))
            and not out.resolve().is_relative_to(source) and not out.resolve().is_relative_to(baseline_plan.parent),
            "use absolute paths and separate outputs")
    require(timeout > 0 and rss_limit > 0, "positive timeout and memory budget required")
    sources = {p.relative_to(source).as_posix(): trials.sha(p) for p in ab.build_source_files(source)}

    def identity():
        _require_immutable_source(source, ab)
        require(len({(p.stat().st_dev, p.stat().st_ino) for p in compilers.values()}) == 3,
                "need independent compilers")
        for p in compilers.values():
            check_native_linkage(p)
        arms = {k: trials.sha(p) for k, p in compilers.items()}
        require(arms["base"] == arms["control"] != arms["trial"], "invalid compiler control")
        require({p.relative_to(source).as_posix(): trials.sha(p) for p in ab.build_source_files(source)} == sources,
                "frontend sources changed")
        return dict(arms=arms, runtime=trials.sha(runtime), inputs=trials.digest(sources), rss_limit=rss_limit,
                    observer=[trials.sha(p) for p in (__file__, capture.__file__, sampler.__file__, deferred.__file__)],
                    objects=products(baseline_plan, compilers["base"], runtime, source, sources))

    args = argparse.Namespace(case="frontend", workers="auto", factor=factor, idea=idea, rounds=1, pairs=pairs,
                              timeout=timeout * 3 * (pairs + 2), output=out, replay=None)
    return trials.run(args, identity, lambda arm, path: _measure(
        compilers[arm], source, runtime, path, sources, rss_limit, timeout,
    ))
