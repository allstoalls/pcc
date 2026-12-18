#!/usr/bin/env python3
"""Count the NumPy C and C++ sources that pcc compiles to an object.

This measures compilation only. It runs pcc's C and C++ frontends and self
backend, for the machine it runs on, over every source in an existing Meson
build's compile_commands.json. It does not link, import or run NumPy and does
not compile the Cython steps.

The compiler is host pcc on CPython, or the native executable that --compiler
names, such as pcc1. A native compiler gets an environment without programs to
delegate to. It cannot report calls without a prototype, so compare its count
with the objects and the "no prototype" units of host pcc together.

Two choices make the numbers comparable between machines:

- The scalar configuration. NumPy's own CPU template is rendered with no
  enabled feature and the per-source SIMD definitions are dropped, so a source
  built for several CPU targets is compiled for its baseline code each time.
- An object that calls a function without a prototype is not a success. pcc
  follows C89 there and assumes ``int``, which loses a floating or pointer
  result, so such a unit is listed as ``implicit``.

The build directory is one that Meson has configured on this machine and whose
generated sources exist, such as pcc's package build leaves in the NumPy
source tree. Its config.h holds what Meson learned from the platform compiler.
"""
from __future__ import annotations

import argparse
import collections
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CPU_HEADER = "npy_cpu_dispatch_config.h"
# Definitions that select SIMD code, a BLAS or an option of another compiler.
DROPPED_DEFINE = re.compile(
    r"-D(NPY_HAVE_|NPY_MTARGETS_CURRENT|ACCELERATE|HAVE_CBLAS|BLAS_SYMBOL|_LIBCPP|TOOLCHAIN)")
IMPLICIT = "numpy-compile-census: implicit declaration of "
UNIT_TIMEOUT = 240


def run_pcc(arguments):
    """Run the pcc command line here and report calls without a prototype."""
    from pcc.frontends.c.codegen import c_codegen

    declare = c_codegen.CCodeGenerator._declare_implicit_function

    def reporting(self, name, call_arg_count=0):
        symbol = self._BUILTIN_SYMBOL_ALIASES.get(name) or name
        if symbol not in c_codegen.LIBC_FUNCTIONS:
            print(IMPLICIT + symbol, file=sys.stderr)
        return declare(self, name, call_arg_count=call_arg_count)

    c_codegen.CCodeGenerator._declare_implicit_function = reporting
    sys.argv = ["pcc", *arguments]
    runpy.run_module("pcc", run_name="__main__", alter_sys=True)


def copy_generated(build, destination):
    """Copy Meson's generated sources and headers, without its products."""
    shutil.copytree(build, destination, ignore=shutil.ignore_patterns(
        "*.o", "*.so", "*.a", "*.d", "meson-logs", "meson-private"))


def use_scalar_configuration(source, generated):
    from scripts.numpy_private_config_plan import plan
    from scripts.numpy_source_config import render_command
    from scripts.numpy_source_frontier import MANIFEST
    from scripts.numpy_source_private_config import CPU_TEMPLATE

    headers = list(generated.rglob(CPU_HEADER))
    if not headers:
        raise ValueError(f"the Meson build has no {CPU_HEADER}")
    values = plan(source, json.loads(MANIFEST.read_text()))["cpu_values"]
    with tempfile.TemporaryDirectory() as work:
        inputs = Path(work, "values.json")
        inputs.write_text(json.dumps(values))
        rendered = Path(work, CPU_HEADER)
        subprocess.run(render_command(source, source / CPU_TEMPLATE, rendered, inputs,
                                      interpreter=sys.executable), check=True, timeout=60)
        for header in headers:
            shutil.copyfile(rendered, header)


def read_units(build, generated):
    """Return the recorded C and C++ compilations, reading generated files from the copy."""
    from scripts.numpy_head_gate import _is_historical_core_surface

    def relocate(name):
        path = os.path.normpath(build / name)
        inside = path == str(build) or path.startswith(str(build) + os.sep)
        return str(generated) + path[len(str(build)):] if inside else path

    units = []
    for entry in json.loads((build / "compile_commands.json").read_text()):
        tokens = shlex.split(entry["command"])
        source = relocate(entry["file"])
        if not source.endswith((".c", ".cc", ".cpp", ".cxx")):
            continue
        if not any(token == "-c" for token in tokens):
            continue
        includes = [relocate(token[2:]) for token in tokens if token.startswith("-I")]
        units.append({
            "output": entry["output"],
            "source": source,
            "language": "C" if source.endswith(".c") else "C++",
            "group": "core" if _is_historical_core_surface(entry["output"]) else "other",
            "includes": [path for path in dict.fromkeys(includes) if "Python.framework" not in path],
            "defines": [token for token in tokens
                        if token.startswith("-D") and not DROPPED_DEFINE.match(token)],
        })
    return units


def compile_unit(unit, objects, python_includes, target, compiler=None):
    product = objects / unit["output"]
    product.parent.mkdir(parents=True, exist_ok=True)
    command = [
        *([str(compiler)] if compiler else [sys.executable, str(Path(__file__).resolve()), "--run-pcc"]),
        f"--target={target}",
        "--backend=self", "--no-cache", "--emit-obj", str(product),
        *(f"--cpp-arg=-I{path}" for path in [*python_includes, *unit["includes"]]),
        *(f"--cpp-arg={define}" for define in unit["defines"]),
        unit["source"],
    ]
    # No compiler to delegate to: every object here comes from pcc.
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1",
               PCC_NO_AUTO_PCC1="1", PCC_DISABLE_PARALLEL="1",
               CC="/nonexistent", CXX="/nonexistent")
    if compiler:
        env.pop("PYTHONPATH")
        # Its own headers come from this checkout, not from where it was built.
        env.update(PATH="/nonexistent", PCC_REPO_ROOT=str(ROOT), PCC_SOURCE_ROOT=str(ROOT))
    try:
        ran = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True,
                             timeout=UNIT_TIMEOUT)
        lines, code = ran.stderr.splitlines(), ran.returncode
    except subprocess.TimeoutExpired:
        lines, code = [f"Error: no result after {UNIT_TIMEOUT} seconds"], None
    implicit = sorted({line.removeprefix(IMPLICIT) for line in lines if line.startswith(IMPLICIT)})
    messages = [line for line in lines if line.strip() and not line.startswith(IMPLICIT)]
    product.with_name(product.name + ".log").write_text("\n".join([shlex.join(command), *messages]) + "\n")
    built = code == 0 and product.is_file()
    errors = [line for line in messages if re.search("error", line, re.IGNORECASE)] or messages
    return {
        "output": unit["output"], "source": unit["source"],
        "language": unit["language"], "group": unit["group"],
        "status": "failed" if not built else "implicit" if implicit else "object",
        "implicit": implicit,
        "error": "" if built else (errors[-1] if errors else f"pcc exited with {code}"),
    }


def summarize(rows):
    """Return {"core C": {"object": n, "total": n}, ...}."""
    table = {}
    for row in rows:
        cell = table.setdefault(f"{row['group']} {row['language']}", {"object": 0, "total": 0})
        cell["total"] += 1
        cell["object"] += row["status"] == "object"
    return table


def revision():
    def git(*arguments):
        return subprocess.run(["git", "-C", str(ROOT), *arguments], capture_output=True, text=True,
                              check=True).stdout.strip()
    modified = git("status", "--porcelain", "--untracked-files=no", "--", "pcc", "utils")
    return git("rev-parse", "HEAD") + ("-modified" if modified else "")


def main(argv=None):
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from pcc.package.build_exec import _materialize_pcc_capi_include, _pcc_runtime_include_dir

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--build-dir", type=Path, required=True,
                        help="NumPy's configured Meson build (<source>/build/pcc-package/meson-build)")
    parser.add_argument("--out", type=Path, required=True, help="new directory for the result")
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    parser.add_argument("--only", action="append", default=[], metavar="TEXT",
                        help="compile only units whose output path contains TEXT")
    parser.add_argument("--compiler", type=Path, metavar="PCC1",
                        help="native pcc executable to count instead of host pcc")
    options = parser.parse_args(argv)
    build, out = options.build_dir.resolve(), options.out.resolve()
    source = build.parents[2]
    compiler = options.compiler and options.compiler.resolve(strict=True)
    out.mkdir(parents=True)
    generated = out / "generated"
    copy_generated(build, generated)
    use_scalar_configuration(source, generated)
    python_includes = [_materialize_pcc_capi_include(out, execute=True), _pcc_runtime_include_dir()]
    units = [unit for unit in read_units(build, generated)
             if not options.only or any(text in unit["output"] for text in options.only)]
    target = host_target_triple()
    with ThreadPoolExecutor(options.jobs) as pool:
        rows = list(pool.map(
            lambda unit: compile_unit(unit, out / "objects", python_includes, target, compiler), units))
    report = {
        "claim": f"{'native' if compiler else 'host'} pcc object emission; no link, import or execution",
        "compiler": compiler and {"path": str(compiler), "sha256": hashlib.sha256(compiler.read_bytes()).hexdigest()},
        "revision": revision(), "target": target, "configuration": "scalar",
        "numpy": source.name, "summary": summarize(rows), "units": rows,
    }
    (out / "census.json").write_text(json.dumps(report, indent=1) + "\n")
    print(f"{source.name}, {target}, " + (f"{compiler} with the headers of " if compiler else "pcc ") + report["revision"])
    for name, cell in sorted(report["summary"].items()):
        print(f"{name}: {cell['object']}/{cell['total']}")
    reasons = collections.Counter(
        "no prototype: " + ", ".join(row["implicit"]) if row["status"] == "implicit" else row["error"]
        for row in rows if row["status"] != "object")
    for reason, count in reasons.most_common():
        print(f"{count:4} {reason[:200]}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--run-pcc"]:
        run_pcc(sys.argv[2:])
    else:
        main()
