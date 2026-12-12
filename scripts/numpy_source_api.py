"""Original NumPy multiarray API generator, host development evidence only."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import time

from scripts.numpy_source_config import BUILD, _input, sha

PREFIX = "numpy/_core/code_generators/"
UMATH = PREFIX + "generate_umath.py"
MULTIARRAY = PREFIX + "generate_numpy_api.py"
GENAPI = PREFIX + "genapi.py"
LEDGER = PREFIX + "numpy_api.py"
TEMPLATE_PROCESSOR = "numpy/distutils/conv_template.py"
INPUTS = (BUILD, UMATH, MULTIARRAY, GENAPI, LEDGER, TEMPLATE_PROCESSOR)
OUTPUTS = ("__umath_generated.c", "__multiarray_api.c", "__multiarray_api.h")
TOTAL_SECONDS = 15
STOCK_GENERATOR = """
from pathlib import Path
import runpy, sys
script = Path(sys.argv[1]).resolve()
sys.argv = [str(script), *sys.argv[2:]]
sys.path.insert(0, str(script.parent))
runpy.run_path(str(script), run_name="__main__")
"""


def _scanned_source_identity(source, raw):
    """Record the actual original genapi source scan ledger before/after."""
    lists = [node.value for node in ast.parse(raw).body
             if isinstance(node, ast.Assign)
             and any(isinstance(target, ast.Name) and target.id == "API_FILES"
                     for target in node.targets)
             and isinstance(node.value, ast.List)]
    if len(lists) != 1:
        raise ValueError("stock genapi scan ledger changed")
    result = {}
    for entry in lists[0].elts:
        if (not isinstance(entry, ast.Call) or not isinstance(entry.func, ast.Name)
                or entry.func.id != "join" or entry.keywords
                or not entry.args or not all(isinstance(arg, ast.Constant)
                                             and isinstance(arg.value, str) for arg in entry.args)):
            raise ValueError("stock genapi scan ledger entry changed")
        parts = [arg.value for arg in entry.args]
        if any(not part or part in (".", "..") or "/" in part or "\\" in part for part in parts):
            raise ValueError("stock genapi scan ledger path is not canonical")
        name = "numpy/_core/src/" + "/".join(parts)
        path = source / name
        if name in result or path.is_symlink() or not path.resolve().is_relative_to(source.resolve()):
            raise ValueError("stock genapi scan ledger contains an invalid input")
        result[name] = sha(path.read_bytes())
    return result


def plan(source: Path, manifest: dict, verified_source: dict):
    """Require full original tree admission, not a caller-supplied header."""
    if (verified_source.get("status") != "PASS"
            or verified_source.get("git_tree") != manifest["git_tree"]
            or not verified_source.get("file_count")
            or not verified_source.get("content_sha256")):
        raise ValueError("full original NumPy tree must be admitted before API generation")
    raw = {name: _input(source, manifest, name) for name in INPUTS}
    build = raw[BUILD].decode()
    # Exact stock Meson target/command ownership. These commands are replayed
    # below without replacing the generator or skipping its declared dependency.
    clauses = (
        "src_umath_api_c = custom_target('__umath_generated',",
        "output : '__umath_generated.c',",
        "input : 'code_generators/generate_umath.py',",
        "command: [py, '@INPUT@', '-o', '@OUTPUT@'],",
        "src_numpy_api = custom_target('__multiarray_api',",
        "output : ['__multiarray_api.c', '__multiarray_api.h'],",
        "input : 'code_generators/generate_numpy_api.py',",
        "command: [py, '@INPUT@', '-o', '@OUTDIR@', '--ignore', src_umath_api_c],",
    )
    if any(clause not in build for clause in clauses):
        raise ValueError("original Meson API generator graph changed")
    return {"inputs_sha256": {name: sha(data) for name, data in raw.items()},
            "scanned_source_sha256": _scanned_source_identity(source, raw[GENAPI]),
            "source_git_tree": verified_source["git_tree"],
            "source_content_sha256": verified_source["content_sha256"]}


def command(script: Path, arguments, *, interpreter):
    return [str(interpreter), "-I", "-B", "-c", STOCK_GENERATOR, str(script), *map(str, arguments)]


def produce(source, manifest, verified_source, out, *, run, env, cwd,
            timeout, rss_limit, report, interpreter):
    proof = plan(source, manifest, verified_source)
    report.update(status="UNRUN", mode="host-Python/stock-source-generator/development",
                  production_qualified=False, proof_total_seconds=TOTAL_SECONDS,
                  **proof, steps=[])
    work = out / "multiarray-api-work"
    work.mkdir()
    include = out / "multiarray-api"
    deadline = time.monotonic() + min(timeout, TOTAL_SECONDS)
    def remaining():
        value = deadline - time.monotonic()
        if value <= 0:
            raise TimeoutError("multiarray API generation total deadline elapsed")
        return value
    try:
        for name, script, args, expected in (
            ("umath", UMATH, ("-o", work / OUTPUTS[0]), (OUTPUTS[0],)),
            ("multiarray", MULTIARRAY, ("-o", work, "--ignore", work / OUTPUTS[0]), OUTPUTS[1:]),
        ):
            row = {"name": name, "status": "UNRUN"}
            report["steps"].append(row)
            row["command"] = command(source / script, args, interpreter=interpreter)
            row["process"] = run(row["command"], cwd=cwd, env=env, log_path=work / (name + ".log"),
                                 timeout=remaining(), rss_limit=rss_limit, native=False)
            raw = {name: (work / name).read_bytes() for name in expected}
            if any(not payload for payload in raw.values()):
                raise ValueError("stock API generator produced an empty file")
            row.update(status="PASS", outputs_sha256={name: sha(payload) for name,payload in raw.items()})
        # Recheck the actual dependency and all generated API bytes before
        # exposing an include path. None enters the original NumPy tree.
        generated = {}
        for row in report["steps"]:
            for name, expected in row["outputs_sha256"].items():
                data = (work / name).read_bytes()
                if sha(data) != expected:
                    raise ValueError("stock API generator changed a prior generated input")
                generated[name] = expected
        if set(generated) != set(OUTPUTS):
            raise ValueError("stock API generator output inventory changed")
        header = (work / "__multiarray_api.h").read_bytes()
        if b"PyArray_API" not in header or b"NPY_API_SYMBOL_ATTRIBUTE" not in header:
            raise ValueError("stock API header structure changed")
        if any(sha(_input(source, manifest, name)) != expected
               for name, expected in proof["inputs_sha256"].items()):
            raise ValueError("original API generator input changed")
        if _scanned_source_identity(source, _input(source, manifest, GENAPI)) != proof["scanned_source_sha256"]:
            raise ValueError("original API scan sources changed")
        include.mkdir()
        # Move all three artifacts into the separate include/archive evidence
        # folder; original generated dependency is retained, but not compiled.
        for name in OUTPUTS:
            (work / name).rename(include / name)
        report.update(status="MULTIARRAY_API_EMITTED", generated_sha256=generated,
                      include=str(include), production_qualified=False)
        return include
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError, TimeoutError) as exc:
        for row in report["steps"]:
            if row["status"] == "UNRUN":
                row["status"] = "FAILED"
        report.update(status="BLOCKED", reason=str(exc))
        return None
