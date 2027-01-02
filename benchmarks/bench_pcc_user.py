"""Time the public CLI and its compiled programs against the same CPython script.

Use a frozen build of pcc1, its source root and runtime archive. Run this
module under scripts/run_process_tree_sample.py with --performance-lock.
compare_runtime and compare_cached wait for a quiet host and take the lock
for each group themselves. Run those two with --no-performance-lock.
The first run of each route starts with an empty private cache. Repetitions
keep that cache. Time the initial launch of every fresh image and repeated
launches of the first image separately. The OS file cache stays warm.
"""

from __future__ import annotations

import argparse
import collections
import contextlib
import hashlib
import json
import os
from pathlib import Path
import statistics
import sys
import time

from scripts import linux_program, run_pcc_compile_ab as ab
from scripts.verify_nolibpython import check_native_linkage


def environment(directory: Path, source: Path, archive: Path, *, host: bool) -> dict[str, str]:
    directory.mkdir()
    (directory / "tmp").mkdir()
    return _launch_environment(directory, source, archive, host=host)


def _launch_environment(directory: Path, source: Path, archive: Path, *, host: bool) -> dict[str, str]:
    env = {
        "PATH": "/nonexistent",
        "HOME": str(directory),
        "TMPDIR": str(directory / "tmp"),
        "XDG_CACHE_HOME": str(directory / "cache"),
        # Both compilers can import package initializers from the source
        # tree. Keep their bytecode outside the measured source closure.
        "PYTHONPYCACHEPREFIX": str(directory / "pycache"),
        "LANG": os.environ.get("LANG", "en_US.UTF-8"),
        "PCC_SOURCE_ROOT": str(source),
        "PCC_REPO_ROOT": str(source),
        # A prebuilt compiler may otherwise inspect the runtime sources
        # embedded in its own build path while checking this archive.
        "PCC_RUNTIME_DIR": str(source / "pcc" / "runtime"),
        "PCC_RUNTIME_ARCHIVE": str(archive),
        "PCC_PY_RUN_CACHE_DIR": str(directory / "scripts"),
        "PCC_PY_FRONTEND_IR_CACHE_DIR": str(directory / "frontend"),
        "PCC_SELF_BACKEND_OBJECT_CACHE_DIR": str(directory / "objects"),
        "CC": "/nonexistent",
        "CXX": "/nonexistent",
    }
    if "LC_ALL" in os.environ:
        env["LC_ALL"] = os.environ["LC_ALL"]
    if host:
        env.update(PYTHONPATH=str(source), PCC_NO_AUTO_PCC1="1")
    return env


def _timer(path):
    """The words in front of a command that make this system write its costs."""
    if sys.platform == "linux":
        return linux_program.command("count", path)
    return [str(ab.TIME_BINARY), "-lp", "-o", str(path)]


def _read_timer(path):
    """Linux has no footprint, and instructions only where the processor counts them."""
    return json.loads(path.read_text()) if sys.platform == "linux" else ab.parse_time_output(path.read_text())


def _median_counts(rows):
    return {"instructions": statistics.median(row["instructions"] for row in rows)} if "instructions" in rows[0] else {}


def measure(command, env, directory, name, timeout):
    # The same timer wraps every command. Its coarse wall field can round
    # short programs to zero, so keep a high resolution end-to-end clock too.
    path = directory / (name + ".time")
    timed = [*_timer(path), *command]
    start = time.perf_counter_ns()
    run = ab._run_process(timed, env=env, cwd=directory, timeout=timeout)
    wall = time.perf_counter_ns() - start
    if run.returncode:
        raise RuntimeError(f"{name} exited {run.returncode}\n{run.stderr[-1600:]}")
    metrics = _read_timer(path)
    # The Linux timer has such a clock itself. Ours would add the 50 ms that
    # its interpreter takes to start.
    metrics.setdefault("elapsed_ns", wall)
    return metrics, (run.stdout, run.stderr)


def scenario(script: Path, compiler: Path, root: Path, archive: Path, out: Path,
             runs: int, timeout: int) -> dict:
    """Keep direct script use, explicit compilation and executable runs separate."""
    out.mkdir()
    # Source discovery walks the script directory. Keep the growing logs,
    # images and compiler caches outside that search root.
    source_dir = out / "src"
    source_dir.mkdir()
    program = source_dir / script.name
    program.write_bytes(script.read_bytes())
    initial_digest = ab.sha256_path(program)
    python = sys.executable
    env = {key: environment(out / key, root, archive, host=key == "pcc0")
           for key in ("pcc0", "pcc1", "script", "run")}
    expected = None
    rows = []
    for iteration in range(runs + 1):
        def record(label, cmd, route, *, compare=True):
            nonlocal expected
            metrics, output = measure(cmd, env[route], out, f"{iteration}-{label}", timeout)
            if compare:
                if expected is None:
                    expected = output
                if output != expected:
                    raise ValueError(f"{label} produced different output for {script.name}")
            rows.append(dict(iteration=iteration, phase=label, **metrics))

        reverse = iteration % 2 == 1
        if not reverse:
            record("cpython", [python, "-I", str(program)], "run")
        record("pcc1_script", [str(compiler), str(program)], "script")
        compilers = [("pcc0", [python, "-m", "pcc"]), ("pcc1", [str(compiler)])]
        for label, command in reversed(compilers) if reverse else compilers:
            exe = out / label / "program"
            record(label + "_compile", [*command, str(program), "-o", str(exe)],
                   label, compare=False)
            rows[-1]["libraries"] = check_native_linkage(exe)
            rows[-1]["image_sha256"] = ab.sha256_path(exe)
            record(label + "_fresh_executable", [str(exe)], "run")
            # Each compile must produce a new file. Reuse exactly the same
            # image for the steady-state execution samples.
            exe.rename(out / label / f"program-{iteration}")
            record(label + "_executable", [str(out / label / "program-0")], "run")
        if reverse:
            record("cpython", [python, "-I", str(program)], "run")
        if ab.sha256_path(script) != initial_digest or ab.sha256_path(program) != initial_digest:
            raise ValueError("benchmark program changed during measurement")
    summary = {}
    for label in sorted({row["phase"] for row in rows}):
        samples = [row for row in rows if row["phase"] == label]
        summary[label] = {
            "first_ms": samples[0]["elapsed_ns"] / 1e6,
            "repeat_ms": statistics.median(row["elapsed_ns"] for row in samples[1:]) / 1e6,
            "max_rss_bytes": max(row["max_rss_bytes"] for row in samples),
        }
    return {
        "source": str(script), "source_sha256": initial_digest,
        "result_sha256": hashlib.sha256(json.dumps(expected).encode()).hexdigest(),
        "rows": rows, "summary": summary,
    }


def _program_environment(out):
    env = dict(PATH="/nonexistent", LANG=os.environ.get("LANG", "en_US.UTF-8"),
               HOME=str(out), TMPDIR=str(out), PYTHONPATH="", PCC_PACKAGE_SITE="")
    if "LC_ALL" in os.environ:
        env["LC_ALL"] = os.environ["LC_ALL"]
    return env


def compare_programs(python: Path, runs: dict[str, tuple[Path, Path]], out: Path, *,
                     dependencies=(), repeats=7, timeout=60) -> dict:
    """Rotate launches of two existing applications and the original Python program.

    Each compiler supplies (script, executable). Qualify the loaded libraries
    separately, then include those files in dependencies. Measure process
    startup, imports, work and exit together. This is a workload comparison,
    independent of compile time and the paired compiler change protocol.
    """
    from scripts import pcc_optimization_trials as trials

    if set(runs) != {"pcc0", "pcc1"} or repeats < 1 or timeout <= 0:
        raise ValueError("need pcc0, pcc1 and positive repeats and timeout")
    if runs["pcc0"][1].samefile(runs["pcc1"][1]):
        raise ValueError("expected two independent application images")
    inputs = {python, Path(__file__), *dependencies}
    for source, image in runs.values():
        check_native_linkage(image)
        inputs.update((source, image))
    digests = {p: ab.sha256_path(p) for p in inputs}
    first, second = runs["pcc0"][0], runs["pcc1"][0]
    if digests[first] != digests[second]:
        raise ValueError("compilers used different programs")
    out.mkdir(parents=True)
    env = _program_environment(out)
    commands = {"cpython": [str(python), "-I", "-B", str(first)],
                **{arm: [str(runs[arm][1])] for arm in ("pcc0", "pcc1")}}
    order = list(commands)
    expected, rows = None, []
    for i in range(repeats + 1):
        row = {}
        for arm in order:
            row[arm], answer = measure(commands[arm], env, out, f"{i}-{arm}", timeout)
            if expected is None:
                expected = answer
            if answer != expected or answer[1]:
                raise ValueError(f"{arm} output differs or has diagnostics")
        rows.append(row)
        order = order[1:] + order[:1]
    if any(ab.sha256_path(p) != digest for p, digest in digests.items()):
        raise ValueError("application inputs changed during measurement")
    summary = {arm: {
        "ms": statistics.median(row[arm]["elapsed_ns"] for row in rows[1:]) / 1e6,
        "rss": max(row[arm]["max_rss_bytes"] for row in rows[1:]),
        **_median_counts([row[arm] for row in rows[1:]]),
    } for arm in commands}
    report = {
        "schema": "pcc.program-launch.v1", "commands": commands,
        "files": {str(p): value for p, value in digests.items()}, "answer": trials.digest(expected),
        "host": [sys.platform, os.uname().release, os.uname().machine],
        "warmup": rows[0], "samples": rows[1:], "summary": summary,
    }
    trials._save(out / "report.json", report)
    return report


def profile_launches(program: Path, out: Path, *, program_sha256, answer_sha256, repeats=9, timeout=45):
    """Attribute short native launches after compare_programs has checked their output.

    Pass the application path separately. Never execute commands taken from a
    report. Counts exclude all other images from symbol attribution. Waiting
    for the observer can add samples in the system loader.
    """
    from scripts import pcc_profile as profiler, pcc_optimization_trials as trials

    def capture(directory):
        return profiler._capture_launch(program, directory, _program_environment(directory), timeout)

    report = _profile_image(program, out, program_sha256, answer_sha256, repeats, timeout, capture)
    trials._save(out / "profile.json", report)
    return report


def _profile_image(program, out, program_sha256, answer_sha256, repeats, timeout, capture):
    from scripts import pcc_profile as profiler, pcc_optimization_trials as trials

    if sys.platform != "darwin" or not program.is_absolute() or program.resolve() != program:
        raise ValueError("need an absolute macOS application image")
    if repeats < 1 or timeout <= 0 or trials.sha(program) != program_sha256:
        raise ValueError("invalid sample request or different application")
    check_native_linkage(program)
    identity = profiler._binary_identity(program)
    symbols = profiler._symbols(program)
    if not symbols:
        raise ValueError("missing application symbols")
    text_base = profiler._text_vmaddr(program)
    out.mkdir(parents=True)
    counts = collections.Counter()
    rows = []
    for index in range(repeats):
        directory = out / str(index)
        directory.mkdir()
        pid, answer, target = capture(directory)
        if trials.digest(answer) != answer_sha256 or profiler._binary_identity(program) != identity:
            raise ValueError("sampled image or output changed")
        raw = target.read_text(errors="replace")
        slide = profiler._process_load(raw, pid, program.name, checked_launch=True) - text_base
        own, total, outside = profiler._self_time(raw, program.name, symbols=symbols, slide=slide)
        if not own or total != outside + sum(own.values()):
            raise ValueError("sample did not capture the application")
        counts.update(own)
        rows.append(dict(pid=pid, slide=slide, total=total, outside=outside,
                         application=sum(own.values()), sample_sha256=trials.sha(target)))
    if trials.sha(program) != program_sha256:
        raise ValueError("sampled application changed")
    return dict(program_sha256=program_sha256, answer_sha256=answer_sha256,
                launches=rows, self_samples=counts.most_common(), application=sum(counts.values()))


def _cached_program(directory: Path) -> tuple[Path, int, int, str]:
    files = [p for p in (directory / "scripts").rglob("*") if p.is_file()]
    if len(files) != 1 or files[0].is_symlink():
        raise ValueError("expected one cached executable in " + str(directory))
    path = files[0]
    state = path.stat()
    return path, state.st_ino, state.st_mtime_ns, ab.sha256_path(path)


def profile_cached(compiler, root, archive, script, out, *, arm, repeats=9, timeout=45):
    """Sample the compiler that launches an existing compare_cached script.

    Use caller-supplied paths. A hit can exec a different image under the same
    PID. Only attribute samples from the initial compiler. Never time this run.
    """
    from scripts import pcc_profile as profiler, pcc_optimization_trials as trials
    from scripts.run_pcc_stage1_build import _require_immutable_source

    if arm not in trials.ARMS or script.parent.name != "src" or script.resolve() != script:
        raise ValueError("expected a measured arm and its absolute script path")
    directory = script.parent.parent
    home = directory / arm
    measured = json.loads((directory / "report.json").read_bytes())
    if measured["schema"] != "pcc.cached-script.v1":
        raise ValueError("expected a cached script comparison")
    build = measured["builds"][arm]
    cached = _cached_program(home)
    if cached[0].name == compiler.name or cached[3] != build["image"]:
        raise ValueError("ambiguous or changed cached image")
    check_native_linkage(cached[0])
    env = _launch_environment(home, root, archive, host=False)

    def verify_inputs():
        _require_immutable_source(root, ab)
        sources = {str(p.relative_to(root)): trials.sha(p) for p in ab.build_source_files(root)}
        if (trials.digest(sources) != build["sources"] or trials.sha(archive) != build["archive"]
                or trials.sha(script) != measured["source"]):
            raise ValueError("cached comparison inputs changed")

    def capture(folder):
        result = profiler._capture_launch(
            compiler, folder, env, timeout, arguments=(str(script),), cwd=directory,
        )
        if _cached_program(home) != cached:
            raise ValueError("sampled command rebuilt or replaced the cached image")
        return result

    verify_inputs()
    report = _profile_image(compiler, out, build["compiler"], measured["answer"], repeats, timeout, capture)
    verify_inputs()
    for launch in report["launches"]:
        launch["compiler"] = launch.pop("application")
    report.update(arm=arm, compiler_samples=report.pop("application"),
                  compiler_sha256=report.pop("program_sha256"), image_sha256=cached[3],
                  source_sha256=measured["source"])
    trials._save(out / "profile.json", report)
    return report


def _launch_pairs(out, commands, envs, expected, pairs, rounds, timeout, caches=None):
    from scripts import pcc_optimization_trials as trials, perf_host_load as host

    valid, attempts = [], []
    admission = trials.Admission(timeout)
    while len(valid) < pairs:
        with contextlib.ExitStack() as held:
            try:
                preflight = held.enter_context(admission.turn())
            except TimeoutError:
                return attempts, dict(reason="wait_limit", completed=len(valid),
                                      limit_seconds=min(timeout, trials.MAX_WAIT_SECONDS))
            item = {"preflight": preflight, "order": [], "rows": {}, "load": []}
            attempts.append(item)
            for arm in trials.order("script", len(valid)):
                samples = []
                before = host.sample()
                for repeat in range(rounds):
                    metrics, answer = measure(commands[arm], envs[arm], out,
                                              f"{len(attempts)}-{arm}-{repeat}", timeout)
                    if answer != expected:
                        raise ValueError(f"{arm} produced different output on reuse")
                    samples.append(metrics)
                load = host.window(before, host.sample(), os.cpu_count())
                if caches is not None and arm != "reference" and _cached_program(out / arm) != caches[arm]:
                    raise ValueError(f"{arm} rebuilt or replaced the executable")
                item["order"].append(arm)
                item["load"].append(load)
                item["rows"][arm] = {
                    "ms": statistics.median(row["elapsed_ns"] for row in samples) / 1e6,
                    "rss": max(row["max_rss_bytes"] for row in samples),
                    **_median_counts(samples),
                    "samples": samples,
                }
                if load["background_percent"] is None:
                    raise ValueError("missing CPU sample or too few repeats for a 100 ms measurement")
                if load["background_percent"] > 20:
                    break
        trials._save(out / f"attempt-{len(attempts):04d}.json", item)
        if not admission.record(out, len(valid), load["background_percent"]):
            if admission.consecutive >= 3:
                return attempts, dict(reason="repeated_exclusion", cause=admission.previous, completed=len(valid))
            continue
        valid.append(item["rows"])
        state = trials.progress(valid, "ms", pairs)
        trials._save(out / "progress.json", state)
        if state["reason"]:
            return attempts, dict(reason=state["reason"], progress=state, completed=len(valid))
    summary = {k: {**trials._score(valid, k),
                      "cpython": statistics.median(row["reference"][k] for row in valid)}
               for k in ("ms", "instructions", "rss") if k in valid[0]["base"]}
    return attempts, summary


def compare_runtime(python: Path, runs: dict[str, tuple[Path, Path, Path]], out: Path, *,
                    dependencies=(), pairs=5, rounds=3, timeout=300):
    """Time already qualified applications from three independent runtime builds.

    Supply (source, program, runtime archive) for base, control and trial.
    The original program runs once per launch in all arms, including CPython.
    Test the loaded extension paths separately and pass them in dependencies.
    The control recompiles the base. Executables can embed different site
    paths, so require identical runtime archive bytes and distinct files.
    """
    from scripts import pcc_optimization_trials as trials

    if set(runs) != set(trials.ARMS) or pairs < 5 or rounds < 1 or timeout <= 0:
        raise ValueError("need base, trial, control, five pairs and positive rounds and timeout")
    files = {python, Path(__file__), *dependencies}
    for source, program, archive in runs.values():
        files.update((source, program, archive))
        check_native_linkage(program)
    for index in (1, 2):
        stats = [row[index].stat() for row in runs.values()]
        identities = {(st.st_dev, st.st_ino) for st in stats}
        if len(identities) != len(runs):
            raise ValueError("need independent application and archive builds")
    hashes = {f: ab.sha256_path(f) for f in files}
    if len({hashes[source] for source, _, _ in runs.values()}) != 1:
        raise ValueError("application source differs")
    if hashes[runs["base"][2]] != hashes[runs["control"][2]]:
        raise ValueError("control runtime differs from base")
    if hashes[runs["trial"][2]] == hashes[runs["base"][2]]:
        raise ValueError("runtime candidate is unchanged")
    out.mkdir(parents=True)
    commands = {"reference": [str(python), "-I", "-B", str(runs["base"][0])],
                **{arm: [str(row[1])] for arm, row in runs.items()}}
    envs = {arm: _program_environment(out) for arm in commands}
    plan = {
        "schema": "pcc.runtime-launch.v1", "commands": commands,
        "pairs": pairs, "rounds": rounds, "files": {str(p): digest for p, digest in hashes.items()},
        "arms": {arm: list(map(str, row)) for arm, row in runs.items()},
        "host": [sys.platform, os.uname().release, os.uname().machine],
    }
    trials._save(out / "plan.json", plan)
    expected, warmup = None, {}
    with trials.performance_lock():
        for arm, command in commands.items():
            warmup[arm], answer = measure(command, envs[arm], out, "warm-" + arm, timeout)
            if expected is None:
                expected = answer
            if answer != expected or answer[1]:
                raise ValueError(f"{arm} output differs or has diagnostics")
    attempts, summary = _launch_pairs(out, commands, envs, expected, pairs, rounds, timeout)
    if any(ab.sha256_path(p) != digest for p, digest in hashes.items()):
        raise ValueError("runtime inputs changed during measurement")
    if "reason" in summary:
        return trials.stopped(out, plan, attempts, **summary)
    report = dict(plan, answer=trials.digest(expected), warmup=warmup,
                  attempts=attempts, summary=summary)
    trials._save(out / "report.json", report)
    return report


def compare_cached(script: Path, builds: dict, out: Path, *, pairs=5, rounds=16, timeout=300):
    """Alternate two pcc1 builds, a second base and CPython on one script path.

    Each build is (compiler, sealed source directory, runtime). The second
    base can be its independently compiled, byte-identical fixed point.
    Time only hits, check parity and file reuse separately. Use the external
    process-tree guard with --no-performance-lock.
    """
    from scripts import pcc_optimization_trials as trials
    from scripts.run_pcc_stage1_build import _require_immutable_source

    if set(builds) != set(trials.ARMS) or pairs < 5 or rounds < 1 or timeout <= 0:
        raise ValueError("need base, trial, control, five pairs and positive rounds and timeout")
    if os.path.samefile(builds["base"][0], builds["control"][0]):
        raise ValueError("control requires an independent build")
    if builds["base"][1:] != builds["control"][1:]:
        raise ValueError("base and control inputs differ")
    if ab.sha256_path(builds["base"][0]) != ab.sha256_path(builds["control"][0]):
        raise ValueError("control differs from the original build")
    out.mkdir(parents=True)
    src = out / "src"
    src.mkdir()
    program = src / script.name
    program.write_bytes(script.read_bytes())
    inputs = {script, program, Path(sys.executable), Path(__file__)}
    for compiler, root, archive in builds.values():
        _require_immutable_source(root, ab)
        inputs.update(ab.build_source_files(root))
        inputs.update((compiler, archive))
        check_native_linkage(compiler)
    identities = {p: ab.sha256_path(p) for p in inputs}
    commands = {"reference": [sys.executable, "-I", str(program)]}
    envs = {"reference": environment(out / "reference", *builds["base"][1:], host=False)}
    caches, cold = {}, {}
    with trials.performance_lock():
        _, expected = measure(commands["reference"], envs["reference"], out, "reference", timeout)
        for arm, (compiler, root, archive) in builds.items():
            envs[arm] = environment(out / arm, root, archive, host=False)
            commands[arm] = [str(compiler), str(program)]
            cold[arm], answer = measure(commands[arm], envs[arm], out, arm, timeout)
            if answer != expected:
                raise ValueError(f"{arm} produced different output at first compilation")
            caches[arm] = _cached_program(out / arm)
            check_native_linkage(caches[arm][0])
    attempts, summary = _launch_pairs(out, commands, envs, expected, pairs, rounds, timeout, caches)
    if any(ab.sha256_path(p) != digest for p, digest in identities.items()):
        raise ValueError("measurement inputs changed")
    if "reason" in summary:
        return trials.stopped(out, dict(pairs=pairs, rounds=rounds, source=identities[program],
                                        files={str(k): v for k, v in identities.items()}), attempts, **summary)
    report = {
        "schema": "pcc.cached-script.v1", "pairs": pairs, "rounds": rounds,
        "source": identities[program], "answer": trials.digest(expected),
        "builds": {arm: {"compiler": identities[c], "archive": identities[a],
                         "sources": trials.digest({str(p.relative_to(root)): identities[p]
                                                  for p in ab.build_source_files(root)}),
                         "image": caches[arm][3]} for arm, (c, root, a) in builds.items()},
        "tools": {str(p): identities[p] for p in (Path(sys.executable), Path(__file__))},
        "host": [sys.platform, os.uname().release, os.uname().machine],
        "cold": cold, "attempts": attempts,
        "summary": summary,
    }
    trials._save(out / "report.json", report)
    return report


def _compile_application(compiler, script, root, archive, directory, timeout, rss_limit):
    """Measure a fresh public invocation, with an external process-tree limit."""
    from scripts import perf_host_load as host, run_process_tree_sample as sampler

    env = environment(directory, root, archive, host=False)
    env.update(PCC_HOST_PCC="/nonexistent", PCC_HOST_PYTHON="/nonexistent",
               LD="/nonexistent", AR="/nonexistent")
    binary = directory / "application"
    clock = directory / "time"
    # Keep enforcement outside the timed compiler. Passing a bootstrap
    # worker budget through to pcc1 would select a different scheduler.
    args = sampler._parser().parse_args([
        "--no-performance-lock", "--cwd", str(directory),
        "--result", str(directory / "tree.json"), "--samples", str(directory / "samples.tsv"),
        "--stdout", str(directory / "stdout"), "--stderr", str(directory / "stderr"),
        "--timeout", str(timeout), "--max-tree-rss-bytes", str(rss_limit),
        "--linux-physical-preflight-reserve-bytes" if sys.platform == "linux" else "--darwin-preflight-reserve-bytes",
        str(4 << 30),
        "--", "/usr/bin/env", "-i", *(k + "=" + v for k, v in env.items()),
        *_timer(clock), str(compiler), str(script), "-o", str(binary),
    ])
    before = host.sample()
    tree = sampler.run(args)
    load = host.window(before, host.sample(), os.cpu_count())
    if tree["status"] != "COMPLETE" or tree["returncode"] != 0:
        raise RuntimeError(f"compiler failed in {directory}: {tree['status']}, exit {tree['returncode']}")
    metrics = _read_timer(clock)
    return dict(**metrics, elapsed_s=metrics["wall_s"], tree_rss_bytes=tree["peak_tree_rss_bytes"],
                peak_processes=tree["peak_process_count"]), load, binary


def compare_compilers(script, compilers, root, archive, reference, out, *, factor, idea,
                      arguments=(), libraries=None, pairs=5, timeout=1800, rss_limit=15 << 30):
    """Compare ordinary pcc1 builds of a sealed application to a checked pcc0 image.

    All compilers use the same read-only source root and runtime. The caller
    supplies independent base and control compilers, a trial and a reference
    executable. The trial runner owns the common lock for each full triple.
    """
    from scripts import pcc_optimization_trials as trials, run_process_tree_sample as sampler
    from scripts.run_pcc_stage1_build import _require_immutable_source

    if set(compilers) != set(trials.ARMS) or timeout <= 0 or rss_limit <= 0:
        raise ValueError("need three compilers with positive timeout and process-tree limit")
    if len({(p.stat().st_dev, p.stat().st_ino) for p in compilers.values()}) != 3:
        raise ValueError("need independent compilers")
    if not all(p.is_absolute() for p in [script, root, archive, out, reference, *compilers.values()]):
        raise ValueError("use absolute paths for all benchmark inputs")
    if libraries is not None and not libraries.is_absolute():
        raise ValueError("use an absolute path for staged libraries")
    if out.is_relative_to(script.parent) or out.is_relative_to(root):
        raise ValueError("outputs must be outside the sealed source trees")

    def identity():
        _require_immutable_source(root, ab)
        arms = {name: trials.sha(binary) for name, binary in compilers.items()}
        if arms["control"] != arms["base"] or arms["base"] == arms["trial"]:
            raise ValueError("need a byte-identical control and a distinct trial")
        sources = {}
        for path in [script.parent, *script.parent.rglob("*")]:
            if path.is_symlink() or path.stat().st_mode & 0o222:
                raise ValueError(f"unsealed application input: {path}")
            if path.is_file():
                sources[str(path.relative_to(script.parent))] = trials.sha(path)
        timer = Path(linux_program.__file__) if sys.platform == "linux" else ab.TIME_BINARY
        tools = [Path(__file__), Path(sampler.__file__), Path(sys.executable), timer]
        deps = {} if libraries is None else {p.name: trials.sha(p) for p in libraries.iterdir()}
        return dict(arms=arms, entry=script.name, arguments=list(arguments),
                    objects={"application": trials.sha(reference)}, inputs=trials.digest(sources),
                    toolchain=trials.digest({str(p.relative_to(root)): trials.sha(p)
                                             for p in ab.build_source_files(root)}),
                    runtime=trials.sha(archive), libraries=deps, rss_limit=rss_limit,
                    observer={str(p): trials.sha(p) for p in tools})

    for image in [reference, *compilers.values()]:
        check_native_linkage(image)
    if libraries is not None:
        for library in libraries.iterdir():
            check_native_linkage(library)

    answers = set()

    def execute(command, path, *, native=False):
        env = _program_environment(path)
        if native and libraries is not None:
            env["LD_LIBRARY_PATH" if sys.platform == "linux" else "DYLD_LIBRARY_PATH"] = str(libraries)
        result = ab._run_process([*command, *arguments], env=env, cwd=path, timeout=60)
        if result.returncode:
            raise RuntimeError(f"{command[0]} exited {result.returncode}: {result.stderr[-1000:]}")
        return result.stdout, result.stderr

    def measure_one(arm, path):
        metrics, load, binary = _compile_application(
            compilers[arm], script, root, archive, path, timeout, rss_limit,
        )
        check_native_linkage(binary)
        # Run the exact bytes from each timed compilation. A matching
        # compiler exit code alone does not certify the user's program.
        expected = execute([sys.executable, "-B", "-E", "-s", "-S", str(script)], path)
        answers.add(expected)
        if len(answers) != 1 or execute([str(binary)], path, native=True) != expected:
            raise ValueError(f"application output differs for {arm}")
        metrics.update(objects={"application": trials.sha(binary)}, answer=trials.digest(expected))
        return metrics, load

    args = argparse.Namespace(case="application", workers="auto", factor=factor, idea=idea, rounds=1,
                              counted=sys.platform != "linux" or linux_program.has_counter(), pairs=pairs,
                              timeout=timeout * 3 * (pairs + 2), output=out, replay=None)
    return trials.run(args, identity, measure_one)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pcc1", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("programs", nargs="+", type=Path)
    args = parser.parse_args(argv)
    if sys.platform not in ("darwin", "linux") or args.runs < 1 or args.timeout < 1:
        parser.error("requires macOS or Linux, positive repetitions and timeout")
    root = args.source_root.resolve(strict=True)
    archive = args.archive.resolve(strict=True)
    compiler = args.pcc1.resolve(strict=True)
    libraries = check_native_linkage(compiler)
    identity = {p: ab.sha256_path(p) for p in (compiler, archive, Path(sys.executable))}
    source = {p: ab.sha256_path(p) for p in ab.build_source_files(root)}
    out = args.out.resolve()
    out.mkdir(parents=True)
    report = {
        "schema": "pcc.user-costs.v1",
        "tools": {str(p): digest for p, digest in identity.items()},
        "compiler_libraries": libraries,
        "host_version": sys.version,
        "platform": [sys.platform, os.uname().release, os.uname().machine],
        "runs_after_first": args.runs,
        "clock": "Elapsed process time including the same timer process for every invocation",
        "input_root": str(root),
        "source_sha256": ab._source_manifest_identity(
            {str(p.relative_to(root)): digest for p, digest in source.items()}),
        "rss_scope": "maximum process RSS, not the sum of the process tree",
        "programs": [],
    }
    for index, program in enumerate(args.programs):
        result = scenario(program.resolve(strict=True), compiler, root, archive,
                          out / str(index), args.runs, args.timeout)
        report["programs"].append(result)
        print(program.name, json.dumps(result["summary"]), flush=True)
    if any(ab.sha256_path(p) != digest for p, digest in {**identity, **source}.items()):
        raise ValueError("compiler inputs changed during measurement")
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
