"""Regenerate the configured NumPy Cython units before the object census.

The caller supplies a native generator. Meson owns the source paths and options.
Run in a new tree with the same relative layout so generated filenames match a
separately produced Cython reference. Never consume a recorded .pyx.c product.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

from scripts import numpy_cython_inputs
from scripts.verify_nolibpython import check_native_linkage


def _jobs(build):
    jobs = {}
    for entry in json.loads((build / "compile_commands.json").read_text()):
        if not entry["file"].endswith(".pyx"):
            continue
        tokens = shlex.split(entry["command"])
        target = Path(entry["output"])
        if (Path(entry["directory"]).resolve() != build or not tokens
                or tokens[-3:-1] != [entry["file"], "-o"] or Path(tokens[-1]) != target
                or not str(target).endswith(".pyx.c") or target.is_absolute()
                or ".." in target.parts or target in jobs):
            raise ValueError(f"invalid or duplicate Cython output: {target.as_posix()}")
        source = Path(entry["file"])
        relative = source.relative_to(build.parents[2]) if source.is_absolute() else source
        if ".." in relative.parts or relative.parts[:1] != ("numpy",):
            raise ValueError(f"invalid configured Cython input: {source.as_posix()}")
        jobs[target] = tokens[1:-3], source
    return jobs


def _stage_zstd(library, root):
    """Expose only this verified library to compression.zstd in the generator."""
    if sys.platform == "darwin":
        key, filename = "DYLD_LIBRARY_PATH", "libzstd.1.dylib"
    elif sys.platform == "linux":
        key, filename = "LD_LIBRARY_PATH", "libzstd.so.1"
    else:
        raise ValueError("staging libzstd for Cython requires Darwin or Linux")
    source = library.resolve(strict=True)
    root.mkdir()
    target = root / filename
    shutil.copyfile(source, target)
    return {key: str(root)}, {
        "path": str(source), "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        "name": filename, "libraries": check_native_linkage(target),
    }


def _generate(tool, directory, flags, source, output, reference, library_env):
    target = directory / output
    target.parent.mkdir(parents=True, exist_ok=True)
    depfile = Path(str(target) + ".dep")
    if any(p.exists() or p.is_symlink() for p in (target, depfile)):
        raise ValueError(f"pre-existing Cython output: {target}")
    env = {k: os.environ[k] for k in ("LANG", "LC_ALL", "SYSTEMROOT") if k in os.environ}
    env.update(PATH="/nonexistent", CC="/nonexistent", CXX="/nonexistent",
               LD="/nonexistent", AR="/nonexistent", PCC_HOST_PCC="/nonexistent",
               PCC_HOST_PYTHON="/nonexistent", HOME=str(directory), TMPDIR=str(directory))
    env.update(library_env)
    command = [str(tool), *flags, str(source), "-o", str(output)]
    row = {"source": str(source), "source_sha256": hashlib.sha256((directory / source).read_bytes()).hexdigest(),
           "output": str(output), "options": flags, "status": "failed"}
    try:
        process = subprocess.run(command, cwd=directory, env=env, capture_output=True, timeout=150)
    except subprocess.TimeoutExpired:
        return dict(row, error="Cython generation timed out")
    target.with_suffix(".log").write_bytes(process.stderr)
    if process.returncode or target.is_symlink() or not target.is_file() or target.stat().st_size == 0:
        return dict(row, error=f"Cython exit {process.returncode}, see {target.with_suffix('.log')}")
    data = target.read_bytes()
    row.update(sha256=hashlib.sha256(data).hexdigest(), size=len(data))
    if reference is not None:
        expected = (reference / output).read_bytes()
        row["reference_sha256"] = hashlib.sha256(expected).hexdigest()
        if data != expected:
            return dict(row, error=f"Cython output differs from the reference: {output}")
    if "-M" in flags or "--depfile" in flags:
        key = ("source/" + source.relative_to(directory.parents[2]).as_posix()
               if source.is_absolute() else "configured/" + source.as_posix())
        dependencies = numpy_cython_inputs.dependencies(directory, output, key)
        if dependencies[key] != row["source_sha256"]:
            raise ValueError(f"Cython source changed during generation: {source}")
        row["dependencies"] = dependencies
        row["depfile_sha256"] = hashlib.sha256(depfile.read_bytes()).hexdigest()
    row["status"] = "generated"
    return row


def regenerate(build: Path, generated: Path, units, tool: Path, *, reference=None, limited_api=None,
               zstd=None, compiler=None, archive=None, source_plan=None):
    """Bind only newly generated and, if requested, byte-checked inputs."""
    if limited_api is not None and not re.fullmatch(r"0x[0-9a-fA-F]{8}", limited_api):
        raise ValueError("Py_LIMITED_API requires a hexadecimal Python version")
    tool = tool.resolve(strict=True)
    digest = hashlib.sha256(tool.read_bytes()).hexdigest()
    libraries = check_native_linkage(tool)
    jobs = _jobs(build) if source_plan is None else source_plan.cython
    source = build.parents[2]
    stage = generated.parent / "cython"
    directory = stage / build.relative_to(source)
    if reference is not None:
        reference = reference.resolve(strict=True)
        if reference.is_relative_to(stage.resolve()):
            raise ValueError("the Cython reference must be independent of the replay")
    directory.mkdir(parents=True)
    library_env, provider = {}, None
    if zstd is not None:
        library_env, provider = _stage_zstd(zstd, stage / "libraries")
    inputs = numpy_cython_inputs.prepare(source, stage, directory, compiler=compiler, archive=archive)
    outputs = {}
    for unit in units:
        if not unit["source"].endswith(".pyx.c"):
            continue
        dest = Path(unit["source"])
        relative = dest.relative_to(generated)
        if relative not in jobs or dest.exists():
            raise ValueError(f"missing Cython rule or stale C input: {relative}")
        if relative not in outputs:
            flags, original = jobs[relative]
            path = stage / original.relative_to(source) if original.is_absolute() else original
            outputs[relative] = _generate(tool, directory, flags, path, relative, reference, library_env)
        unit["cython"] = outputs[relative]
        if limited_api:
            if any(flag.split("=")[0] == "-DPy_LIMITED_API" for flag in unit["defines"]):
                raise ValueError("Meson already selected Py_LIMITED_API")
            unit["defines"].append("-DPy_LIMITED_API=" + limited_api)
        if unit["cython"]["status"] == "generated":
            unit["source"] = str(directory / relative)
    if not outputs:
        raise ValueError("no Cython-generated C input selected")
    if source_plan is not None and set(outputs) != set(jobs):
        raise ValueError("incomplete NumPy Cython source plan")
    if hashlib.sha256(tool.read_bytes()).hexdigest() != digest:
        raise ValueError("native Cython executable changed during generation")
    if provider is not None:
        staged = stage / "libraries" / provider["name"]
        if hashlib.sha256(staged.read_bytes()).hexdigest() != provider["sha256"]:
            raise ValueError("staged libzstd changed during generation")
    numpy_cython_inputs.verify_inputs(source, stage, directory, inputs)
    # The application also loads NumPy from the generated package tree.
    for name in inputs["copies"]:
        if name.endswith("/__init__.py"):
            target = generated / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(directory / name, target)
    return {"tool": str(tool), "sha256": digest, "zstd": provider, "inputs": inputs,
            "libraries": libraries, "limited_api": limited_api, "outputs": list(outputs.values())}
