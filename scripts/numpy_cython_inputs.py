"""Prepare the Cython package trees specified by NumPy 2.4.4's Meson rules."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil

from scripts import numpy_meson_renderer as renderer
from scripts.numpy_source_config import sha
from scripts.numpy_source_frontier import digest


# numpy/meson.build and numpy/random/meson.build copy these ten sources.
# Only the two _bounded_integers files come from a template rule.
COPIES = (
    "numpy/__init__.py", "numpy/__init__.pxd", "numpy/__init__.cython-30.pxd",
    "numpy/random/__init__.py", "numpy/random/__init__.pxd", "numpy/random/_common.pxd",
    "numpy/random/bit_generator.pxd", "numpy/random/c_distributions.pxd",
    "numpy/random/_generator.pyx", "numpy/random/mtrand.pyx",
)
TEMPLATES = {
    "numpy/random/_bounded_integers.pyx": "bf337d5703ed446bdedba9b88fb25591f784bb62399336f474bbbe40355fa210",
    "numpy/random/_bounded_integers.pxd": "487fc5c090e28051089e176589268d1f61f66486685f4db162135003cd60dbe8",
}
DRIVER = "numpy/_build_utils/tempita.py"
PROVIDER = (DRIVER, "numpy/_build_utils/tempita/__init__.py",
            "numpy/_build_utils/tempita/_tempita.py", "numpy/_build_utils/tempita/_looper.py")
# Pinned stock source tree a9a79aa3af7f1cf4452c7759870971c77fed867b.
# Cython 3.2.4 provides 128 declarations in its Includes package.
INCLUDES_SHA256 = "191dec7b4078d8b9e84bea0f33a4bc72f8e1167471f4cb95f8c798ab74c805ff"
PACKAGE_SHA256 = "54e9df6f70d48b2843861ff93273d2a87d5749fa123af598ca74fc5470de10a0"
RULES_SHA256 = "9681b32b89121bd21594c8da3fc55d7ca184612ae652f9136b405bd034fc6cb1"


def _file(path):
    if not path.is_file() or path.resolve() != path:
        raise ValueError(f"expected a regular Cython input: {path}")
    return digest(path)


def _package(root):
    return {p.relative_to(root).as_posix(): _file(p) for p in (root / "numpy").rglob("*")
            if p.suffix in (".pyx", ".pxd", ".pxi") or p.name == "__init__.py"}


def _fingerprint(files):
    return sha(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())


def source_plan(source):
    package = _package(source)
    rules = {name: _file(source / name) for name in (
        "numpy/meson.build", "numpy/random/meson.build", *PROVIDER,
        *(name + ".in" for name in TEMPLATES),
    )}
    if _fingerprint(package) != PACKAGE_SHA256 or _fingerprint(rules) != RULES_SHA256:
        raise ValueError("NumPy Cython sources or Tempita rules differ from the pinned release")
    return package, {name: package[name] for name in COPIES}, dict(TEMPLATES), rules


def _copy(source, destination, names):
    for name in names:
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() or target.is_symlink():
            raise ValueError(f"pre-existing Cython input: {target}")
        shutil.copyfile(source / name, target)


def prepare(source, stage, directory, *, compiler, archive):
    package, copies, outputs, rules = source_plan(source)
    _copy(source, stage, package)
    _copy(source, directory, copies)
    record = {"package_sha256": _fingerprint(package), "rules_sha256": _fingerprint(rules),
              "copies": copies, "templates": outputs}
    if outputs:
        work = stage / "tempita"
        work.mkdir()
        paths = [Path(name).relative_to("numpy/_build_utils") for name in PROVIDER]
        _copy(source / "numpy/_build_utils", work, paths)
        with renderer.built_renderer(work / "tempita.py", compiler=compiler, archive=archive) as built:
            executable, env, facts = built
            record["renderer"] = facts
            for name in outputs:
                output = directory / name
                output.parent.mkdir(parents=True, exist_ok=True)
                if output.exists() or output.is_symlink():
                    raise ValueError(f"pre-existing Tempita output: {output}")
                renderer._run([str(executable), str(source / (name + ".in")), "-o", str(output)],
                              work, env, "expand-" + output.suffix[1:], 60)
                if _file(output) != outputs[name]:
                    raise ValueError(f"Tempita output differs from the stock rendering: {name}")
    verify_inputs(source, stage, directory, record)
    return record


def verify_inputs(source, stage, directory, record):
    """Check both package spellings, including files imported only as dependencies."""
    package, copies, outputs, rules = source_plan(source)
    if (not isinstance(record, dict) or record.get("package_sha256") != _fingerprint(package)
            or record.get("rules_sha256") != _fingerprint(rules)
            or record.get("copies") != copies or record.get("templates") != outputs
            or _package(stage) != package or _package(directory) != {**copies, **outputs}):
        raise ValueError("Cython input inventory differs from the source plan")
    if outputs:
        facts = record.get("renderer")
        if not isinstance(facts, dict) or set(facts) != {
            "owner", "compiler_sha256", "runtime_sha256", "driver_sha256", "renderer_sha256", "libraries",
        }:
            raise ValueError("missing or invalid Tempita renderer evidence")
        work = stage / "tempita"
        for name in PROVIDER:
            if _file(work / Path(name).relative_to("numpy/_build_utils")) != rules[name]:
                raise ValueError(f"Tempita provider differs from source: {name}")
        if facts["driver_sha256"] != rules[DRIVER]:
            raise ValueError("Tempita driver identity differs")


def dependencies(directory, output, source):
    """Check the actual Cython -M inventory in the order-independent package layout.

    The two NumPy trees are distinct. Cython also reads its own declarations,
    including C API declarations in Cython/Includes/cpython.
    """
    depfile = directory / (str(output) + ".dep")
    _file(depfile)
    header, *paths = depfile.read_text().removesuffix("\n").split(" \\\n  ")
    if header != str(output) + ":" or not paths:
        raise ValueError(f"invalid Cython dependency file for {output}")
    root = directory.parents[2]
    headers = None
    hashes = {}
    for name in paths:
        path = (directory / name).absolute()
        if path.resolve(strict=True) != Path(os.path.abspath(path)):
            raise ValueError(f"indirect Cython dependency: {name}")
        path = path.resolve()
        if path.is_relative_to(directory / "numpy"):
            key = "configured/" + path.relative_to(directory).as_posix()
        elif path.is_relative_to(root / "numpy"):
            key = "source/" + path.relative_to(root).as_posix()
        else:
            provider = next((p for p in path.parents if p.parts[-2:] == ("Cython", "Includes")), None)
            if provider is None or path.suffix != ".pxd" or headers not in (None, provider):
                raise ValueError(f"unexpected Cython dependency: {name}")
            headers = provider
            key = "Cython/Includes/" + path.relative_to(provider).as_posix()
        if key in hashes:
            raise ValueError(f"duplicate Cython dependency: {name}")
        hashes[key] = _file(path)
    if headers is not None:
        includes = {p.relative_to(headers).as_posix(): _file(p) for p in headers.rglob("*.pxd")}
        if _fingerprint(includes) != INCLUDES_SHA256:
            raise ValueError("Cython declaration package differs from pinned inputs")
    if source not in hashes:
        raise ValueError(f"Cython dependency file omits the main source: {source}")
    return hashes
