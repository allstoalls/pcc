"""Compile small Python programs with this checkout and compare them with CPython.

    uv run python scripts/compare_with_cpython.py FILE [N ...] [--archive PATH]

Lines that start with ``#---`` split FILE into separate programs, numbered from 0, so
one failure hides no other. Each program runs under this interpreter and as a native
program. Output and exit status must agree. The exit status is 0 when all of them do.

Nothing here builds a runtime archive or pcc1. ``scripts/build_runtime_archive.py``
makes the archive. ``--work-dir`` keeps the programs and reuses compiled objects
between runs; without it everything is temporary.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.build_runtime_archive import current_archive  # noqa: E402

RUN_TIMEOUT = 60
SHOWN_DIFFERENCES = 5
COMPILE = """
import sys
from pcc.frontends.python.pipeline import compile_python
compile_python(sys.argv[1], sys.argv[2], backend="self", runtime_archive=sys.argv[3])
"""


def split_programs(source: str) -> dict[int, str]:
    """The programs of one file by number. Empty ones keep their number but do not run."""
    parts = re.split(r"(?m)^#---.*\n?", source)
    return {number: part for number, part in enumerate(parts) if part.strip()}


def run(command: list[str], directory: Path, env: dict[str, str], timeout: float):
    try:
        done = subprocess.run(command, cwd=directory, env=env, capture_output=True, text=True,
                              errors="backslashreplace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return "timeout", "", ""
    return done.returncode, done.stdout, done.stderr


def differences(want, got) -> str:
    """Describe how two ``run`` results differ, or return an empty string."""
    if want[:2] == got[:2]:
        return ""
    lines = [f"exit {want[0]} under CPython, {got[0]} natively"] if want[0] != got[0] else []
    expected, actual = want[1].split("\n"), got[1].split("\n")
    for index in range(max(len(expected), len(actual))):
        left = expected[index] if index < len(expected) else "<none>"
        right = actual[index] if index < len(actual) else "<none>"
        if left != right:
            lines.append(f"line {index + 1}\n  want {left[:170]}\n  got  {right[:170]}")
        if len(lines) > SHOWN_DIFFERENCES:
            lines.append("...")
            break
    if want[0] != got[0]:
        lines.append(" | ".join(got[2].strip().split("\n")[-2:])[:300])
    return "\n".join(lines)


def compile_failure(result) -> str:
    code, _output, errors = result
    if code == "timeout":
        return "compile timed out"
    named = [line for line in errors.split("\n") if re.search("[Ee]rror", line) and not line.startswith("  ")]
    return "compile failed: " + (named[-1] if named else errors[-400:]).strip()[:400]


def compare(number: int, source: str, directory: Path, env: dict[str, str], archive: str, timeout: float) -> str:
    script = directory / f"p{number}.py"
    program = directory / (f"p{number}" + (".exe" if os.name == "nt" else ".bin"))
    script.write_text(source, encoding="utf-8")
    program.unlink(missing_ok=True)
    want = run([sys.executable, script.name], directory, env, RUN_TIMEOUT)
    built = run([sys.executable, "-c", COMPILE, script.name, program.name, archive], directory, env, timeout)
    if built[0] != 0:
        return compile_failure(built)
    return differences(want, run([str(program)], directory, env, RUN_TIMEOUT))


def environment(cache: Path) -> dict[str, str]:
    from pcc.driver.bootstrap_cache_identity import bootstrap_object_cache_identity
    path = os.pathsep.join(part for part in (str(ROOT), os.environ.get("PYTHONPATH", "")) if part)
    return dict(
        os.environ, PYTHONPATH=path, PCC_NO_AUTO_PCC1="1", PCC_TEST_NO_NATIVE_PROVISIONING="1",
        PCC_SELF_LINK="pcc", PCC_PY_FRONTEND_JOBS="1",
        PCC_SELF_BACKEND_OBJECT_CACHE_DIR=str(cache),
        PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY=bootstrap_object_cache_identity(),
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("file", type=Path)
    parser.add_argument("numbers", type=int, nargs="*", help="only these programs")
    parser.add_argument("--archive", help="runtime archive; the checkout's current one by default")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=900.0, help="seconds for one compile")
    parser.add_argument("--work-dir", type=Path, help="keep programs and compiled objects here")
    args = parser.parse_args(argv)
    programs = split_programs(args.file.read_text(encoding="utf-8"))
    unknown = sorted(set(args.numbers) - set(programs))
    if unknown:
        parser.error("no such program: " + ", ".join(map(str, unknown)))
    chosen = {number: text for number, text in programs.items() if not args.numbers or number in args.numbers}
    archive = os.path.abspath(args.archive) if args.archive else current_archive()
    if not archive or not os.path.isfile(archive):
        print("no current runtime archive; run scripts/build_runtime_archive.py first", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="pcc-compare-") as temporary:
        work = (args.work_dir or Path(temporary)).resolve()
        directory = work / args.file.stem
        directory.mkdir(parents=True, exist_ok=True)
        env = environment(work / "objects")
        failed = 0
        with concurrent.futures.ThreadPoolExecutor(max(1, args.jobs)) as pool:
            jobs = {number: pool.submit(compare, number, text, directory, env, archive, args.timeout)
                    for number, text in chosen.items()}
            for number, job in jobs.items():
                problem = job.result()
                if problem:
                    failed += 1
                    title = chosen[number].strip().split("\n", 1)[0][:70]
                    print(f"== {args.file.name} {number}: {title}\n{problem}", flush=True)
    print(f"{len(chosen) - failed} of {len(chosen)} match")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
