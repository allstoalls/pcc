"""Compile pcc's library once for a release: ``pcc/runtime/library/TARGET.pcl``.

    python scripts/build_library_objects.py [--jobs N] [--out FILE] [MODULE ...]

A program that imports ``asyncio`` then links the finished objects instead of
compiling 260 modules (``pcc/frontends/python/library_objects.py``). The script
compiles one small program for each public library module, or for the named
ones, with a cache of its own, stops each before the link, and packs what the
cache kept of library modules. A module whose object depends on the program
has one object for each kind of program met here; a program of another kind
compiles that module itself.

The file belongs to the compiler sources and the target it was made with.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Programs that use several modules at once meet questions that no single
# import raises.
TOGETHER = (
    "asyncio dataclasses json logging typing", "argparse json os pathlib re sys",
    "collections dataclasses datetime enum functools itertools json typing",
    "concurrent.futures logging queue threading time", "csv io json sqlite3 zipfile",
    "asyncio contextvars signal socket ssl", "http.client http.server json urllib.request",
    "abc contextlib copy pickle weakref", "decimal fractions math random statistics",
    "multiprocessing os subprocess sys time", "unittest unittest.mock", "asyncio http.client json urllib.parse",
)
# Modules that end the program or do something visible when imported, and
# packages whose modules have programs of their own.
_SKIPPED = ("antigravity", "this", "__phello__", "idlelib", "lib2to3", "turtledemo", "test")

_COMPILE = '''
import sys
import pcc.frontends.python.pipeline as pipeline

class _Compiled(Exception):
    pass

def _stop(*_arguments, **_options):
    raise _Compiled

# Every module is compiled and kept by then.
pipeline._explicit_runtime_archive = _stop
try:
    pipeline.compile_python(sys.argv[1], sys.argv[2], backend="self", runtime_archive="none")
except _Compiled:
    pass
except Exception as error:
    text = str(error)
    if "_Compiled" not in text and "_Compiled" not in type(error).__name__:
        raise
'''


def public_modules() -> list[str]:
    """The importable modules of ``pcc/stdlib`` that a program names."""
    from pcc.frontends.python.pipeline_dependency_closure import _native_stdlib_root_for_path

    library = ROOT / "pcc" / "stdlib"
    assert _native_stdlib_root_for_path(str(library / "json" / "__init__.py"))
    names = []
    for path in sorted(library.rglob("*.py")):
        parts = path.relative_to(library).with_suffix("").parts
        if parts[-1] == "__init__":
            parts = parts[:-1]
        if not parts or parts[0] in _SKIPPED or any(part.startswith("_") for part in parts):
            continue
        names.append(".".join(parts))
    return names


def compile_program(modules: str, work: Path, number: int, environment: dict) -> tuple[str, str]:
    """Compile a program that imports the modules; its name and error text."""
    source = work / f"program_{number}.py"
    source.write_text("".join(f"import {name}\n" for name in modules.split()), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-c", _COMPILE, str(source), str(work / f"program_{number}.out")],
        cwd=ROOT, env=environment, capture_output=True, text=True,
    )
    return modules, "" if result.returncode == 0 else (result.stderr or result.stdout)[-600:]


def kept_library_files(cache: Path) -> list[tuple[str, str, Path]]:
    """The cache's files about library modules, as (directory key, name, path)."""
    rows = []
    for path in sorted(cache.glob("??/*/*")):
        with path.open("rb") as stream:
            first = stream.readline()
        if path.suffix == ".pcm":
            place = first.decode("utf-8", "surrogateescape").rstrip("\n").split("\t")[-1]
        elif path.suffix == ".pcx":
            place = json.loads(first)[-1]
        else:
            continue
        if place:
            rows.append((path.parent.name, path.name, path))
    return rows


def main() -> int:
    from pcc.frontends.python import library_objects, module_object_cache
    from pcc.frontends.python.pipeline_targets import host_target_triple

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("modules", nargs="*")
    parser.add_argument("--jobs", type=int, default=0, help="processes of one compile (default: automatic)")
    parser.add_argument("--programs", type=int, default=1, help="programs compiled at once")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--cache", type=Path, help="keep and reuse this directory of objects")
    parser.add_argument("--native", type=Path, action="append", default=[],
                        help="a pcc1 of the same sources, which may use the file")
    options = parser.parse_args()
    target = host_target_triple()
    out = options.out or ROOT / "pcc" / "runtime" / "library" / (target + ".pcl")
    started = time.monotonic()
    work = Path(tempfile.mkdtemp(prefix="pcc-library-"))
    cache = (options.cache or work / "cache").resolve()
    environment = {
        name: value for name, value in os.environ.items()
        if not name.startswith("PCC_")
    }
    environment.update(
        PYTHONPATH=str(ROOT), PCC_MODULE_OBJECT_CACHE_DIR=str(cache), PCC_LIBRARY_OBJECTS="off",
        PCC_MODULE_OBJECT_CACHE_BYTES=str(64 * 1024 ** 3),
    )
    if options.jobs:
        environment["PCC_PY_FRONTEND_JOBS"] = str(options.jobs)
    programs = list(options.modules) or list(TOGETHER) + public_modules()
    failures = 0
    try:
        # The first programs bring most modules; the others mostly find them.
        rows = [compile_program(programs[0], work, 0, environment)]
        with ThreadPoolExecutor(max(options.programs, 1)) as pool:
            rows += pool.map(
                lambda row: compile_program(row[1], work, row[0], environment), enumerate(programs[1:], 1))
        for modules, error in rows:
            if error:
                failures += 1
                print(f"not compiled: {modules}\n{error}", file=sys.stderr)
        kept = kept_library_files(cache)
        with ThreadPoolExecutor(min(os.cpu_count() or 2, 8)) as pool:
            packed = list(pool.map(lambda row: library_objects.pack(row[2].read_bytes()), kept))
        compiler = module_object_cache._compiler_checksum("")
        if not compiler:
            print("the compiler's sources cannot be named", file=sys.stderr)
            return 1
        size = library_objects.write_library(
            str(out), target, compiler, [hashlib.sha256(path.read_bytes()).hexdigest() for path in options.native],
            [(row[0], row[1], data) for row, data in zip(kept, packed)])
    finally:
        shutil.rmtree(work, ignore_errors=True)
    objects = sum(row[1].endswith(".pcm") for row in kept)
    print(f"{out}: {len(programs) - failures} of {len(programs)} programs, {objects} objects, "
          f"{size / 1e6:.1f} MB, {time.monotonic() - started:.0f} s")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
