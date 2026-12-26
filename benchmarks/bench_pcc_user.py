"""Time the public CLI and its compiled programs against the same CPython script.

Use a frozen build of pcc1, its source root and runtime archive. Run this
module under scripts/run_process_tree_sample.py with --performance-lock.
The first run of each route starts with an empty private cache. Repetitions
keep that cache. Time the initial launch of every fresh image and repeated
launches of the first image separately. The OS file cache stays warm.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import sys
import time

from scripts import run_pcc_compile_ab as ab
from scripts.verify_nolibpython import check_native_linkage


def environment(directory: Path, source: Path, archive: Path, *, host: bool) -> dict[str, str]:
    directory.mkdir()
    tmp = directory / "tmp"
    tmp.mkdir()
    env = {
        "PATH": "/nonexistent",
        "HOME": str(directory),
        "TMPDIR": str(tmp),
        "XDG_CACHE_HOME": str(directory / "cache"),
        "LANG": os.environ.get("LANG", "en_US.UTF-8"),
        "PCC_SOURCE_ROOT": str(source),
        "PCC_REPO_ROOT": str(source),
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
        env.update(PYTHONPATH=str(source), PYTHONPYCACHEPREFIX=str(directory / "pycache"),
                   PCC_NO_AUTO_PCC1="1")
    return env


def measure(command, env, directory, name, timeout):
    # The same timer wraps every command. Its coarse wall field can round
    # short programs to zero, so keep a high resolution end-to-end clock too.
    path = directory / (name + ".time")
    timed = [str(ab.TIME_BINARY), "-lp", "-o", str(path), *command]
    start = time.perf_counter_ns()
    run = ab._run_process(timed, env=env, cwd=directory, timeout=timeout)
    wall = time.perf_counter_ns() - start
    if run.returncode:
        raise RuntimeError(f"{name} exited {run.returncode}\n{run.stderr[-1600:]}")
    metrics = ab.parse_time_output(path.read_text())
    metrics["elapsed_ns"] = wall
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
    if sys.platform != "darwin" or args.runs < 1 or args.timeout < 1:
        parser.error("requires Darwin time -lp, positive repetitions and timeout")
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
        "clock": "Elapsed process time including the same Darwin time wrapper for every invocation",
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
