#!/usr/bin/env python3
"""Compile pcc's library once in a CI run, for the wheel and for the tests.

``hatch_build.py`` puts the library's compiled modules into a wheel
(``pcc/frontends/python/library_objects.py``). They take a CI machine about
forty minutes. A pytest job that has no such file compiles the modules of
``asyncio`` or ``pickle`` within the time limit of the first test that imports
them. The job that builds a platform's wheel therefore runs

    python scripts/ci_library_objects.py --out build/library-objects

before the build and uploads the file. ``PCC_BUILD_LIBRARY_OBJECTS`` hands it to
the build, and ``ci_pytest_markers.py`` puts it into the checkout of each test
job of that platform with ``install``.
"""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def install(directory: Path, root: Path, target: str, compiler: Path) -> dict:
    """Put a run's library file where this checkout's pcc and pcc1 look for it.

    Both ignore a file of other sources without a word, and every test would
    compile the library again. That is an error here.
    """
    from pcc.frontends.python import library_objects
    from pcc.tools.runtime_archive_provenance import program_codegen_checksum

    name = target + ".pcl"
    source = Path(directory) / name
    if source.is_symlink() or not source.is_file():
        raise ValueError(f"{directory} has no library file {name}")
    destination = Path(root) / "pcc" / "runtime" / "library" / name
    if destination.exists() or destination.is_symlink():
        raise ValueError(f"refuse existing library file: {destination}")
    chosen = os.environ.get(library_objects.SETTING)
    os.environ[library_objects.SETTING] = str(source)
    try:
        accepted = {
            "pcc0": library_objects.open_library(target, program_codegen_checksum("")),
            "pcc1": library_objects.open_library(target, "", _digest(Path(compiler))),
        }
    finally:
        if chosen is None:
            del os.environ[library_objects.SETTING]
        else:
            os.environ[library_objects.SETTING] = chosen
    refused = [name for name, library in accepted.items() if library is None]
    if refused:
        raise ValueError(f"the library file belongs to another compiler than this {' and '.join(refused)}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    return {"path": destination.relative_to(root).as_posix(), "size": destination.stat().st_size,
            "sha256": _digest(destination)}


def main(argv=None) -> int:
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from scripts.bootstrap_platform import source_identity
    from scripts.ci_stage1_compiler import stage1_compiler

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="a new directory for the file")
    parser.add_argument("--receipt", type=Path, default=Path("build/worker-prior-gate/stage1.json"))
    args = parser.parse_args(argv)
    compiler = stage1_compiler(args.receipt, source_identity(allow_dirty=True))
    out = (args.out / (host_target_triple() + ".pcl")).resolve()
    if out.exists():
        raise RuntimeError(f"refuse an existing library file: {out}")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_library_objects.py"),
                    "--out", str(out), "--native", str(compiler)], cwd=ROOT, check=True)
    line = f"PCC_BUILD_LIBRARY_OBJECTS={out}\n"
    print(line, end="")
    github_env = os.environ.get("GITHUB_ENV")
    if github_env:
        with open(github_env, "a", encoding="utf-8") as stream:
            stream.write(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
