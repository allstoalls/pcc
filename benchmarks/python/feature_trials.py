"""Paired Python feature trials.

Run under the process-tree guard with --no-performance-lock. The builds, the
warmup and each pair take the shared lock on their own. The wait for a quiet
host holds nothing, so other sessions can build meanwhile.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
from pathlib import Path
import sys

from benchmarks import bench_pcc_user as user
from benchmarks.python import feature_costs as costs, feature_resume
from scripts import paired_verdict, pcc_candidates, pcc_optimization_trials as trials, perf_host_load as host
from scripts import worthwhile
from scripts.file_lock import performance_lock_path, try_exclusive_file_lock

ARMS = trials.ARMS


def check_controls(paths):
    """Require separate builds and a byte-identical repetition of the base."""
    if len({(p.stat().st_dev, p.stat().st_ino) for p in paths.values()}) != len(ARMS):
        raise ValueError("need independently built files for all three arms")
    digests = {arm: trials.sha(paths[arm]) for arm in ARMS}
    if digests["base"] != digests["control"]:
        raise ValueError("control differs from base: " + str(paths["control"]))
    return digests


def check_independent_steps(roots):
    def origin(arm):
        path = roots[arm] / "step-origin"
        return path.read_text().strip() if path.exists() else str(roots[arm].resolve())

    if origin("base") == origin("control"):
        raise ValueError("base and control share a runtime step origin")


def score(samples, batches, policy=paired_verdict.POLICY):
    """Check all answers, including warmups, before calculating any gain."""
    if len(samples) < 6 or any(set(row) != {"cpython", *ARMS} for row in samples):
        raise ValueError("need a warmup and five complete pairs with CPython")
    results = costs.summarize(samples, batches)
    for result in results:
        key = result["feature"], result["count"]
        rows = [{arm: {"elapsed_ns": row[arm][key][1]} for arm in ARMS} for row in samples[1:]]
        result["comparison"] = trials._score(rows, "elapsed_ns", policy)
    return results


def losses(results):
    """Every operation and size that one trial calls slower."""
    return [(row["feature"], row["count"]) for row in results if row["comparison"]["verdict"] == "loss"]


def recheck_options(report, group, pairs):
    """Measure only the suspected losses of a completed trial, on twice its pairs."""
    suspected = {feature for feature, _ in losses(report["results"])}
    if report["group"] != group or not suspected:
        raise ValueError("a recheck needs the group of a completed trial with a suspected loss")
    return dict(features=[name for name in costs.groups()[group] if name in suspected],
                pairs=max(pairs, 2 * report["pairs"]), size=report["size"], batches=report["batches"],
                rechecks=trials.digest(report))


def selected_names(group, features):
    """Keep the same program and registry order for a focused measurement."""
    names = costs.groups()[group]
    if not features:
        return names
    if len(set(features)) != len(features) or not set(features).issubset(names):
        raise ValueError(f"expected distinct features of {group}: {features}")
    return [name for name in names if name in features]


def timed_builds(out, pairs, compile_one, expected):
    """Measure fresh compiler processes after building the three reference images."""
    if pairs < 5:
        raise ValueError("need at least five compile pairs")
    samples = []
    orders = []
    for index in range(pairs):
        directory = out / f"compile-{index + 1:02}"
        directory.mkdir()
        images, row = {}, {}
        order = trials.order("application", index)
        for arm in order:
            images[arm], row[arm] = compile_one(arm, directory / arm)
            if any(row[arm][key] <= 0 for key in ("cpu_s", "elapsed_ns")):
                raise ValueError("need positive compile time")
        digests = check_controls(images)
        if digests != expected:
            raise ValueError("timed builds must reproduce the images checked against CPython")
        for arm in order:
            row[arm]["image_sha256"] = digests[arm]
        orders.append(order)
        samples.append(row)
    return dict(orders=orders, samples=samples, cpu_s=trials._score(samples, "cpu_s"),
                elapsed_ns=trials._score(samples, "elapsed_ns"))


def _execution_pairs(plan, out, names, timeout, wait_limit, saved=None):
    """Check answers immediately. Only clean pairs can spend a win opportunity."""
    env = user._program_environment(out)
    size, pairs = plan["size"], plan["pairs"]
    targets = [plan["target"]] if plan["target"] else names
    samples, launches = [], []
    attempts = list(saved["attempts"]) if saved else []
    admission = trials.Admission(wait_limit)

    def stop(reason, **details):
        return trials.stopped(out, plan, attempts, reason, completed=max(0, len(samples) - 1), **details)

    while len(samples) <= pairs:
        warmup = not samples
        order = plan["orders"][len(samples)]
        row, launch = {}, {}
        with contextlib.ExitStack() as held:
            try:
                preflight = held.enter_context(admission.turn(quiet=not warmup))
            except TimeoutError as exc:
                return stop("wait_limit", limit_seconds=min(wait_limit, trials.MAX_WAIT_SECONDS),
                            waited_seconds=round(trials.MAX_WAIT_SECONDS - admission.remaining),
                            background_percent=getattr(exc, "observations", None))
            before = host.sample()
            for label in order:
                arm = "cpython" if label == "reference" else label
                command = [*plan["commands"][arm], str(size), str(plan["batches"]), *plan["features"]]
                stdout, launch[arm] = costs.invoke(command, env, out, timeout)
                row[arm] = costs.parse_output(stdout, names, size)
            load = host.window(before, host.sample(), os.cpu_count())
        reference = (samples[0] if samples else row)["cpython"]
        values = []
        for key, (answer, _) in reference.items():
            if any(arm[key][0] != answer for arm in row.values()):
                raise ValueError(f"{key} differs from the CPython warmup")
            values.append(dict(feature=key[0], count=key[1], answer=answer,
                               ns={k: v[key][1] for k, v in row.items()}))
        item = dict(pair=len(samples) - 1, order=order, preflight=preflight, load=load, values=values,
                    launch_ns=launch)
        attempts.append(item)
        trials._save(out / f"attempt-{len(attempts):04d}.json", item)
        if not warmup and not admission.record(out, item["pair"], load["background_percent"]):
            if admission.consecutive >= 3:
                return stop("repeated_exclusion", cause=admission.previous)
            continue
        samples.append(row)
        launches.append(launch)
        if warmup:
            if saved:
                prior, times = feature_resume.restore(saved, plan, names, reference)
                samples.extend(prior)
                launches.extend(times)
            continue
        if plan.get("rechecks"):
            continue  # a suspected loss has no win to wait for, every pair counts
        # A neighbouring control need not improve. With no named primary
        # stop only if no selected feature can still win at the largest size.
        states = {}
        for name in targets:
            for scale in costs.SCALES:
                key = name, scale * size
                rows = [{k: {"elapsed_ns": sample[k][key][1]} for k in ARMS} for sample in samples[1:]]
                state = trials.progress(rows, "elapsed_ns", pairs)
                states[name] = dict(state, count=key[1])
                if state["reason"] == "adverse_trend":
                    break
        trials._save(out / "progress.json", states)
        if all(s["reason"] for s in states.values()):
            reason = ("adverse_trend" if any(s["reason"] == "adverse_trend" for s in states.values())
                      else "insufficient_possible_wins")
            return stop(reason, progress=states)
    return dict(plan, attempts=attempts, launches_ns=launches, results=score(samples, plan["batches"]))


def compare(roots, out, group, *, native=False, pairs=5, size=64, batches=128, timeout=420, features=(),
            time_builds=False, target=None, wait_limit=1800, resume=None, queue=None, rechecks=None,
            idea=None):
    expected = feature_resume.check_queue(queue, resume)
    if resume and time_builds:
        raise ValueError("build measurements require new compiles")
    saved = feature_resume.load(resume, expected) if resume else None
    if pairs < 5 or min(size, batches, timeout) < 1 or size % 16:
        raise ValueError("use five or more pairs, positive limits and a multiple of 16 for size")
    if time_builds and sys.platform != "darwin":
        raise ValueError("paired build measurements require Darwin /usr/bin/time")
    trials.check_outer_lock()
    names = selected_names(group, features)
    if (target is not None and target not in names) or wait_limit <= 0:
        raise ValueError("need a selected target and a positive admission limit")
    # Only a trial with a target can accept a change. Before the builds and the
    # wait for a quiet host, its record has to show that enough can be saved.
    ceiling = pcc_candidates.admit(idea, worthwhile.OPERATION_PCT) if target else None
    out.mkdir()
    program = costs.prepare(group, out / "src")
    archives = {arm: root / "runtime/libpy_runtime_pcc_py.a" for arm, root in roots.items()}
    revisions = {arm: (root / "revision").read_text().strip() for arm, root in roots.items()}
    if revisions["base"] != revisions["control"] or revisions["base"] == revisions["trial"]:
        raise ValueError("need two base builds and a distinct candidate revision")
    check_independent_steps(roots)
    check_controls(archives)
    compilers = {arm: root / "images/pcc1" for arm, root in roots.items()} if native else {}
    if native:
        check_controls(compilers)
        for compiler in compilers.values():
            costs.check_native_linkage(compiler)
    tools = [sys.executable, __file__, costs.__file__, user.__file__, trials.__file__,
             host.__file__, feature_resume.__file__, paired_verdict.__file__]
    paths = [*program.parent.rglob("*.py"), *tools, *archives.values(), *compilers.values()]
    for root in roots.values():
        paths.append(root / "revision")
        paths.append(root / "runtime/libpy_runtime_pcc_py.a.provenance.json")
        paths.extend((root / "source/pcc").rglob("*.py"))
    inputs = {str(p): trials.sha(p) for p in paths}

    def source_files(arm):
        source = roots[arm] / "source"
        return {str(p.relative_to(source)): inputs[str(p)] for p in (source / "pcc").rglob("*.py")}

    if source_files("base") != source_files("control"):
        raise ValueError("control compiler sources differ from base")
    def compile_one(arm, directory):
        driver = [str(compilers[arm])] if native else [sys.executable, "-B", "-m", "pcc"]
        # The compiler embeds the filenames of imported standard-library
        # modules. Compile the control from the exact base path after checking
        # the second snapshot. Still use its independent archive and compiler.
        source = roots["base" if arm == "control" else arm] / "source"
        image, build = costs.compile_program(
            directory, source, archives[arm], driver, program, timeout, host=not native, timed=time_builds,
        )
        build["source_root"] = str(source)
        return image, build

    builds, images = {}, {}
    commands = {"cpython": costs.reference_command(group, program)}
    orders = [trials.order("python-features", i) for i in range(-1, pairs)]
    plan = dict(orders=orders, schema="pcc.python-feature-pairs.v1", group=group, revisions=revisions,
                driver="pcc1" if native else "pcc0", inputs=inputs, builds=builds,
                commands=commands, size=size, batches=batches, pairs=pairs, features=list(features),
                target=target, wait_limit=min(wait_limit, trials.MAX_WAIT_SECONDS),
                rechecks=rechecks, verdict_policy=paired_verdict.POLICY, ceiling=ceiling)
    if saved:
        images = feature_resume.reuse(resume, saved, plan, out, tools)
        plan["resumed_from"] = saved["evidence_sha256"]
        builds.update(saved["plan"]["builds"])
    else:
        with trials.performance_lock():
            for arm in ARMS:
                images[arm], builds[arm] = compile_one(arm, out / arm)
    commands.update({arm: [str(images[arm])] for arm in ARMS})
    digests = check_controls(images)
    if digests["base"] == digests["trial"]:
        raise ValueError("the candidate did not change the program")
    inputs.update({str(images[arm]): digests[arm] for arm in ARMS})
    if time_builds:
        with trials.performance_lock():
            plan["compile_trials"] = timed_builds(out, pairs, compile_one, digests)
    trials._save(out / "plan.json", plan)
    report = _execution_pairs(plan, out, names, timeout, wait_limit, saved)
    if any(trials.sha(path) != digest for path, digest in inputs.items()):
        raise ValueError("feature trial input changed")
    if report["schema"] != trials.STOPPED:
        trials._save(out / "report.json", report)
    feature_resume.update_queue(queue, out, report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arm in ARMS:
        parser.add_argument("--" + arm, type=Path, required=True)
    parser.add_argument("--group", choices=costs.groups(), required=True)
    parser.add_argument("--feature", action="append", default=[], help="measure just this case of the group, repeatable")
    parser.add_argument("--target", help="judge win feasibility on this selected feature at the largest size")
    parser.add_argument("--idea", help="candidate record of the target, with the ceiling of what it can save")
    parser.add_argument("--wait-limit", type=int, default=1800, help="quiet admission budget in seconds, at most 1800")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--resume", type=Path, help="continue a load-stopped execution in a new --out directory")
    parser.add_argument("--recheck", type=Path, metavar="REPORT",
                        help="measure the suspected losses of this report again, on twice its pairs")
    parser.add_argument("--queue", type=Path, default=performance_lock_path(trials.ROOT).parent,
                        help="directory for the shared timing pause (default: main checkout build directory)")
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--time-builds", action="store_true",
                        help="also compare uncached compiler CPU and elapsed time on Darwin")
    parser.add_argument("--pairs", type=int, default=5)
    parser.add_argument("--batches", type=int, default=128)
    parser.add_argument("--size", type=int, default=64)
    args = parser.parse_args()
    options = dict(features=args.feature, pairs=args.pairs, size=args.size, batches=args.batches)
    if args.recheck:
        if args.feature or args.target or args.time_builds:
            parser.error("a recheck takes its features from the report and has no target")
        options = recheck_options(json.loads(args.recheck.read_bytes()), args.group, args.pairs)
    roots = {arm: getattr(args, arm).resolve(strict=True) for arm in ARMS}
    queue = args.queue.resolve(strict=True) / ".pcc-feature-timing-paused.json"
    with try_exclusive_file_lock(queue.with_suffix(".lock")) as alone:
        if not alone:
            raise SystemExit("another feature trial of this queue is running")
        report = compare(roots, args.out.resolve(), args.group, native=args.native, **options,
                         time_builds=args.time_builds, target=args.target, idea=args.idea,
                         wait_limit=args.wait_limit,
                         resume=args.resume.resolve(strict=True) if args.resume else None, queue=queue)
    if report["schema"] == trials.STOPPED:
        if report["result"]["reason"] in feature_resume.LOAD_STOPS:
            raise SystemExit(3)
        return
    if args.time_builds:
        for key in ("cpu_s", "elapsed_ns"):
            build = report["compile_trials"][key]
            print("compile", key, build["verdict"],
                  f"{build['change_pct']:+.1f}% control {build['control_noise_pct']:.1f}% "
                  f"wins {build['wins']}/{report['pairs']}")
    for row in report["results"]:
        if row["count"] == report["size"] * 16:
            comparison = row["comparison"]
            print(row["feature"], comparison["verdict"],
                  f"{comparison['change_pct']:+.1f}% control {comparison['control_noise_pct']:.1f}% "
                  f"wins {comparison['wins']}/{report['pairs']}")


if __name__ == "__main__":
    main()
