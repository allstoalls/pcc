"""Compile pcc's library once for a release: ``pcc/runtime/library/TARGET.pcl``.

    python scripts/build_library_objects.py [--jobs N] [--out FILE] [--wheelhouse DIR] [MODULE ...]

A program that imports ``asyncio`` then links the finished objects instead of
compiling 260 modules (``pcc/frontends/python/library_objects.py``). The script
compiles one small program for each public library module, or for the named
ones, with a cache of its own, stops each before the link, and packs what the
cache kept of library modules. A module whose object depends on the program
has one object for each kind of program met here; a program of another kind
compiles that module itself.

The file belongs to the compiler sources and the target it was made with.
With --wheelhouse the compiler also sees the local wheels in a private site.
Named modules still take precedence over the default list of imports.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import keyword
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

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


def check_package_wheel(wheel: Path, target: str) -> str:
    """Admit a PCC wheel and its PEP 427 records before shipping it."""
    import base64
    import csv
    from email.parser import BytesParser
    from io import StringIO
    import re
    from zipfile import ZipFile

    match = re.fullmatch(
        r"([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)*)-([0-9][\w.+]*)-(pcc3-pcc_native-([\w]+))\.whl",
        wheel.name, re.ASCII,
    )
    if not match:
        raise ValueError(f"expected a pcc-native wheel: {wheel.name}")
    project, version, tag, platform_tag = match.groups()
    platform = target.removeprefix("py3-none-").replace("manylinux_2_17_", "linux_")
    # A package can need newer system libraries than the compiler. Its
    # minimum is checked again on the installation host before selection.
    if platform_tag != platform:
        mac = re.fullmatch(r"macosx_([0-9]{2})_0_(arm64|x86_64)", platform_tag)
        if (not mac or platform != "macosx_12_0_" + mac[2]
                or int(mac[1]) < 12 or 15 < int(mac[1]) < 26):
            raise ValueError(f"package target does not match {target}: {wheel.name}")
    key = project.lower().replace("_", "-")
    info = f"{project}-{version}.dist-info/"
    with ZipFile(wheel) as source:
        parser = BytesParser()
        metadata = parser.parsebytes(source.read(info + "METADATA"), headersonly=True)
        layout = parser.parsebytes(source.read(info + "WHEEL"), headersonly=True)
        if (metadata.get("Name", "").lower().replace("_", "-") != key
                or metadata.get("Version") != version or layout.get_all("Tag") != [tag]
                or layout.get("Root-Is-Purelib", "").lower() != "false"):
            raise ValueError(f"wheel metadata mismatch: {wheel.name}")
        record = info + "RECORD"
        entries = {}
        for entry in source.infolist():
            name = entry.filename
            if (name in entries or "\\" in name or ":" in name
                    or any(part in ("", ".", "..") for part in name.split("/"))
                    or (entry.external_attr >> 16) & 0o170000 == 0o120000
                    or ".cpython-" in name or ".abi3." in name):
                raise ValueError(f"invalid PCC wheel member: {name}")
            if name == record:
                entries[name] = ["", ""]
            else:
                data = source.read(entry)
                checksum = base64.urlsafe_b64encode(hashlib.sha256(data).digest())
                entries[name] = ["sha256=" + checksum.decode().rstrip("="), str(len(data))]
        for name, digest, size in csv.reader(StringIO(source.read(record).decode())):
            if entries.pop(name, None) != [digest, size]:
                raise ValueError(f"wheel RECORD mismatch: {name}")
        if entries:
            raise ValueError(f"incomplete wheel RECORD: {wheel.name}")
    return key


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


def _wheel_programs(members: set[Path]) -> list[str]:
    """Import the outermost modules, including packages under a namespace."""
    from pcc.package.schema import NATIVE_EXTENSION_SUFFIXES, pcc_native_wheel_tag

    names = set()
    native_suffix = "." + pcc_native_wheel_tag("")
    for path in members:
        if path.suffix == ".py":
            parts = path.parts[:-1] if path.name == "__init__.py" else path.with_suffix("").parts
        elif path.suffix in NATIVE_EXTENSION_SUFFIXES and native_suffix in path.name:
            parts = (*path.parts[:-1], path.name.split(".", 1)[0])
        else:
            continue
        if parts and all(part.isidentifier() and not keyword.iskeyword(part) for part in parts):
            names.add(parts)
    return sorted(".".join(parts) for parts in names
                  if not any(parts[:i] in names for i in range(1, len(parts))))


def prepare_wheelhouse(directory: Path, work: Path, environment: dict) -> tuple[list[str], dict[str, Path]]:
    """Give the compiler only the wheels installed into this build's site."""
    from pcc.driver.cli_bootstrap import _native_install_manifest_json
    from pcc.package.environment import current_platform_tag

    directory = directory.expanduser()
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("expected a local wheel directory")
    wheels = sorted(directory.glob("*.whl"))
    if not wheels:
        raise ValueError("wheel directory contains no wheels")
    home = work / "home"
    home.mkdir()
    site = work / "site-packages"
    environment.pop("VIRTUAL_ENV", None)
    environment.update(
        HOME=str(home), USERPROFILE=str(home), XDG_DATA_HOME=str(home / "data"),
        XDG_CACHE_HOME=str(home / "cache"), PYTHONNOUSERSITE="1",
        PCC_PACKAGE_SITE=str(site),
    )
    frozen = work / "wheels"
    frozen.mkdir()
    projects = set()
    members = set()
    places = {}
    for source in wheels:
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"expected a regular wheel file: {source}")
        wheel = frozen / source.name
        shutil.copyfile(source, wheel)
        project = check_package_wheel(wheel, "py3-none-" + current_platform_tag())
        if project in projects:
            raise ValueError(f"multiple wheels for {project}")
        projects.add(project)
        receipt = json.loads(_native_install_manifest_json(
            str(wheel.resolve()), str(site), str(home / "packages"), [], "pcc-native",
            resolved_from_override="bundled-wheel"))
        if not receipt.get("install_success") or not receipt.get("artifact_sha256"):
            raise ValueError(f"cannot install {wheel.name}: {receipt.get('error') or receipt.get('diagnostics')}")
        digest = receipt["artifact_sha256"]
        for filename in receipt["wheel_files"]:
            member = Path(filename).relative_to(site)
            if member in members or member.name == "pcc-package.json":
                raise ValueError(f"conflicting wheel member: {member}")
            members.add(member)
            if member.suffix == ".py":
                places[f"<wheel>/{digest}/{member.as_posix()}"] = site / member
    return _wheel_programs(members), places


_LOCAL_PATHS = (b"/site-packages/", b"\\site-packages\\", b"/Users/", b"/home/", b"\\Users\\",
                b"/root/", b"/private/var/folders/", b"/.pcc/environments/")


def _portable_record(data: bytes, source: Path | None, private: list[bytes]) -> bool:
    """Actual build roots are forbidden, even in documentation."""
    if any(prefix in data for prefix in private):
        return False
    if not any(prefix in data for prefix in _LOCAL_PATHS):
        return True
    if source is None:
        return False
    # A package may document a sample installation. Discount only complete
    # example docstrings from this wheel's source, never a path by itself.
    # Objects keep the literal, and exported trees may keep the cleaned JSON.
    import ast
    try:
        tree = ast.parse(source.read_bytes())
    except (OSError, SyntaxError, ValueError):
        return False
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        literal = ast.get_docstring(node, clean=False)
        if not literal or ">>> " not in literal or "\n" not in literal:
            continue
        for text in (literal, ast.get_docstring(node)):
            data = data.replace(text.encode("utf-8"), b"")
            data = data.replace(json.dumps(text)[1:-1].encode("ascii"), b"")
    return not any(prefix in data for prefix in _LOCAL_PATHS)


def kept_library_files(cache: Path, wheel_places=None, private_roots=()) -> list[tuple[str, str, bytes]]:
    """Keep stdlib modules and portable sources of this build's verified wheels."""
    from pcc.frontends.python import library_objects

    sources = wheel_places or {}
    blocked = []
    for root in private_roots:
        if root == root.parent:
            continue
        prefix = str(root) + os.sep
        blocked.extend((os.fsencode(prefix), json.dumps(prefix)[1:-1].encode("ascii")))

    def pack(path: Path):
        with path.open("rb") as stream:
            first = stream.readline()
            if path.suffix == ".pcm":
                place = first.decode("utf-8", "surrogateescape").rstrip("\n").split("\t")[-1]
            else:
                place = json.loads(first)[-1]
            if not place.startswith("<pcc>/") and place not in sources:
                return None
            data = first + stream.read()
        # Check the same bytes we pack. A portable header cannot authorize an
        # old install path in the recorded inputs, AST or native object.
        if wheel_places is not None and not _portable_record(data, sources.get(place), blocked):
            print(f"omitting nonportable record: {place} ({path.name})", file=sys.stderr)
            return None
        return path.parent.name, path.name, library_objects.pack(data)

    paths = [path for path in sorted(cache.glob("??/*/*"))
             if path.suffix in (".pcm", ".pcx") and not path.is_symlink()]
    with ThreadPoolExecutor(min(os.cpu_count() or 2, 8)) as pool:
        return [row for row in pool.map(pack, paths) if row is not None]


def main() -> int:
    from pcc.frontends.python import library_objects, module_object_cache
    from pcc.frontends.python.pipeline_targets import host_target_triple

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("modules", nargs="*")
    parser.add_argument("--jobs", type=int, default=0, help="processes of one compile (default: automatic)")
    parser.add_argument("--programs", type=int, default=1, help="programs compiled at once")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--cache", type=Path, help="keep and reuse this directory of objects")
    parser.add_argument("--wheelhouse", type=Path, help="also compile modules of these local PCC wheels")
    parser.add_argument("--native", type=Path, action="append", default=[],
                        help="a pcc1 of the same sources, which may use the file")
    options = parser.parse_args()
    target = host_target_triple()
    out = options.out or ROOT / "pcc" / "runtime" / "library" / (target + ".pcl")
    started = time.monotonic()
    work = Path(tempfile.mkdtemp(prefix="pcc-library-")).resolve()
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
    failures = 0
    try:
        wheel_modules, places, private = [], None, ()
        if options.wheelhouse is not None:
            wheel_modules, places = prepare_wheelhouse(options.wheelhouse, work, environment)
            private = (work, ROOT, cache, Path.home(), options.wheelhouse.expanduser().resolve())
        programs = list(options.modules) or list(TOGETHER) + public_modules() + wheel_modules
        # The first programs bring most modules; the others mostly find them.
        rows = [compile_program(programs[0], work, 0, environment)]
        with ThreadPoolExecutor(max(options.programs, 1)) as pool:
            rows += pool.map(
                lambda row: compile_program(row[1], work, row[0], environment), enumerate(programs[1:], 1))
        for modules, error in rows:
            if error:
                failures += 1
                print(f"not compiled: {modules}\n{error}", file=sys.stderr)
        if failures and options.wheelhouse is not None:
            return 1
        kept = kept_library_files(cache, places, private)
        compiler = module_object_cache._compiler_checksum("")
        if not compiler:
            print("the compiler's sources cannot be named", file=sys.stderr)
            return 1
        size = library_objects.write_library(
            str(out), target, compiler, [hashlib.sha256(path.read_bytes()).hexdigest() for path in options.native],
            kept)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    objects = sum(row[1].endswith(".pcm") for row in kept)
    print(f"{out}: {len(programs) - failures} of {len(programs)} programs, {objects} objects, "
          f"{size / 1e6:.1f} MB, {time.monotonic() - started:.0f} s")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
