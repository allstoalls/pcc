"""Bench runner — compares pcc-static vs CPython on micro-benchmarks.

Doesn't touch codegen. Each scenario is a self-contained .py file in
``benchmarks/python/scenarios/``; the runner compiles it with pcc-static, runs
it, and times it against the Python that runs this script.

Both sides must print the same output. The two programs alternate, so a change
in machine load affects both. The table reports the median user plus system CPU
time and the median wall time of each side, startup included.

Usage::

    python -m benchmarks.bench_runner               # all scenarios
    python -m benchmarks.bench_runner typed_loop    # one scenario
    python -m benchmarks.bench_runner --runs 5      # 5 timings per side
"""
from __future__ import annotations

import argparse
import dataclasses
import os
import resource
import statistics
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCENARIOS_DIR = Path(__file__).resolve().parent / "python" / "scenarios"


@dataclasses.dataclass
class Result:
    scenario: str
    pcc: list[tuple[float, float]]
    cpython: list[tuple[float, float]]
    error: str = ""


def _median(samples: list[tuple[float, float]], index: int) -> float:
    return statistics.median(sample[index] for sample in samples)


def _run_once(cmd: list[str]) -> tuple[tuple[float, float], str]:
    """Run ``cmd``; return its (CPU seconds, wall seconds) and its output."""
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    wall = time.perf_counter() - t0
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} exited {proc.returncode}:\n{proc.stderr}")
    cpu = (after.ru_utime - before.ru_utime) + (after.ru_stime - before.ru_stime)
    return (cpu, wall), proc.stdout


def _compile_with_pcc(src: Path, out: Path) -> bool:
    """Compile a scenario with pcc-static. Returns True on success."""
    cmd = [
        sys.executable, "-m", "pcc",
        str(src), "-o", str(out),
        "--ir-scaffold=on",
        "--python-libpython=off",
    ]
    proc = subprocess.run(
        cmd, capture_output=True, text=True,
        cwd=str(REPO_ROOT),
        env={**os.environ, "PCC_PYTHON_LIBPYTHON": "off"},
        timeout=600,
    )
    if proc.returncode != 0 or not out.is_file():
        sys.stderr.write(
            f"[bench_runner] pcc compile of {src.name} failed:\n{proc.stderr}\n"
        )
        return False
    return True


def run_scenario(name: str, runs: int, build_dir: Path) -> Result | None:
    src = SCENARIOS_DIR / f"{name}.py"
    if not src.exists():
        sys.stderr.write(f"[bench_runner] no scenario {name} at {src}\n")
        return None

    exe = build_dir / f"{name}.out"
    if not _compile_with_pcc(src, exe):
        return Result(name, [], [], "pcc compile failed")

    pcc_cmd = [str(exe)]
    cpython_cmd = [sys.executable, str(src)]
    result = Result(name, [], [])
    try:
        for index in range(runs + 1):
            pcc_time, pcc_output = _run_once(pcc_cmd)
            cpython_time, cpython_output = _run_once(cpython_cmd)
            if pcc_output != cpython_output:
                return Result(name, [], [], "outputs differ")
            if index:  # the first pair warms the file cache
                result.pcc.append(pcc_time)
                result.cpython.append(cpython_time)
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        sys.stderr.write(f"[bench_runner] {error}\n")
        return Result(name, [], [], "run failed")
    return result


def _format_table(results: list[Result]) -> str:
    lines = [
        "| scenario | pcc CPU | CPython CPU | CPU ratio | pcc wall | CPython wall | wall ratio |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        if r.error:
            lines.append(f"| {r.scenario} | {r.error} | | | | | |")
            continue
        cells = [r.scenario]
        for index in (0, 1):
            pcc, cpython = _median(r.pcc, index), _median(r.cpython, index)
            ratio = f"{pcc / cpython:.2f}" if cpython else "n/a"
            cells += [f"{pcc:.3f}s", f"{cpython:.3f}s", ratio]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("scenarios", nargs="*", help="subset to run")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--build-dir", type=Path, default=Path("/tmp/pcc-bench"))
    args = parser.parse_args(argv)

    args.build_dir.mkdir(parents=True, exist_ok=True)

    if args.scenarios:
        names = args.scenarios
    else:
        if not SCENARIOS_DIR.exists():
            sys.stderr.write(
                f"[bench_runner] no scenarios at {SCENARIOS_DIR} — "
                f"add benchmarks/python/scenarios/<name>.py files\n"
            )
            return 1
        names = sorted(p.stem for p in SCENARIOS_DIR.glob("*.py"))

    if not names:
        sys.stderr.write("[bench_runner] no scenarios\n")
        return 1

    results: list[Result] = []
    for name in names:
        r = run_scenario(name, args.runs, args.build_dir)
        if r is not None:
            results.append(r)
            sys.stderr.write(f"  {name}: {r.error or 'done'}\n")

    print(_format_table(results))
    return 1 if any(r.error for r in results) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
