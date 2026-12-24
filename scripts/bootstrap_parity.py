"""Direct pcc0/native controls for each published bootstrap compiler.

The supervisor invokes the host reference separately. Every native command
uses the same source tree and runtime, with host compiler discovery disabled.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from scripts.verify_nolibpython import check_native_linkage


ROOT = Path(__file__).resolve().parents[1]
CLI_CASES = (
    (("--help",), 0),
    (("--tooling-capabilities",), 0),
    (("env", "info", "--json"), 0),
    (("sync", "--help"), 0),
    (("sync",), 2),
    (("--unknown-option",), 2),
    (("--gpu-backend", "none", "--help"), 0),
    (("--gpu-backend", "metal", "--help"), 0),
    (("--gpu-backend", "invalid", "-c", "print(42)"), 2),
    (("--backend", "llvm", "input.c"), 2),
)


def native_environment(environment: dict[str, str], directory: Path) -> dict[str, str]:
    blocked = str(directory / "forbidden-host-tool")
    return dict(environment, PATH=blocked, PCC_HOST_PYTHON=blocked, PCC_HOST_PCC=blocked,
                CC=blocked, CXX=blocked, LD=blocked, AR=blocked)


def _run(command, environment, timeout=30):
    completed = subprocess.run(
        command, cwd=ROOT, env=environment, capture_output=True, timeout=timeout, check=False
    )
    return (completed.returncode, completed.stdout.replace(b"\r\n", b"\n"),
            completed.stderr.replace(b"\r\n", b"\n"))


_CLI_RESULT_LIMIT = 640


def _bounded_stream(data: bytes, limit: int) -> str:
    # Bound work before repr: escaped binary bytes may be four characters
    # each, and an unsuccessful compiler can produce arbitrarily long output.
    prefix = repr(data[:limit])
    if len(data) <= limit and len(prefix) <= limit:
        return prefix
    marker = "...<truncated>..."
    if limit <= len(marker):
        return repr(data[-limit:])[-limit:]
    head = (limit - len(marker)) // 4
    tail = limit - len(marker) - head
    return prefix[:head] + marker + repr(data[-tail:])[-tail:]


def _bounded_cli_result(result) -> str:
    status, stdout, stderr = result
    prefix = f"rc={status}, stdout="
    divider = ", stderr="
    available = _CLI_RESULT_LIMIT - len(prefix) - len(divider)
    # Prioritize the traceback tail but retain stdout context. Reuse space
    # from a short/empty stream rather than truncating the other needlessly.
    out = _bounded_stream(stdout, available // 3)
    err = _bounded_stream(stderr, available - len(out))
    out = _bounded_stream(stdout, available - len(err))
    return prefix + out + divider + err


def _cli(compiler, host, native):
    for args, status in CLI_CASES:
        expected = _run([sys.executable, "-m", "pcc", *args], host)
        actual = _run([str(compiler), *args], native)
        if expected[0] != status or not (expected[1] or expected[2]) or actual != expected:
            raise ValueError(
                f"CLI {args!r} differs, pcc0={_bounded_cli_result(expected)}, "
                f"{compiler.name}={_bounded_cli_result(actual)}"
            )
    print(f"stage parity: {len(CLI_CASES)} command results match pcc0")


def _compile_and_run(command, args, output, environment, execution_env):
    result = _run([*command, *args, "-o", str(output)], environment, timeout=90)
    if result[0] or not output.is_file():
        # Windows reports the failing instruction before up to 48 frames.
        # A tail alone retained only the oldest callers on a deep stack.
        stderr = result[2]
        fault = stderr.rfind(b"PCC_UNHANDLED_EXCEPTION ")
        detail = stderr[fault:fault + 4096] if fault >= 0 else stderr[-1024:]
        raise ValueError(f"{output.name} compile failed ({result[0]}): {detail!r}")
    check_native_linkage(output)
    return _run([str(output)], execution_env)


def _package_site(compiler, directory, host, native):
    """Exercise installed-style worker discovery with a private package."""
    site = directory / "site"
    package = site / "private_value"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("VALUE = 42\n", encoding="utf-8")
    source = directory / "consumer.py"
    source.write_text("import private_value\nprint(private_value.VALUE)\n", encoding="utf-8")
    oracle = _run([sys.executable, str(source)], dict(host, PYTHONPATH=str(site)))
    if oracle != (0, b"42\n", b""):
        raise ValueError(f"CPython package control failed: {str(oracle)[:640]}")
    command = [str(compiler)]
    installed = dict(native, PCC_PACKAGE_SITE=str(site))
    if os.name == "posix":
        # Provide only the selected compiler on PATH. No other stage or
        # external compiler in the build directory may satisfy this probe.
        bindir = directory / "bin"
        bindir.mkdir()
        (bindir / compiler.name).symlink_to(compiler.resolve(strict=True))
        installed["PATH"] = str(bindir)
        command = [compiler.name]
    for label, prefix, env in (
        ("pcc0", [sys.executable, "-m", "pcc"], dict(host, PCC_PACKAGE_SITE=str(site))),
        ("native", command, installed),
    ):
        suffix = ".exe" if os.name == "nt" else ""
        output = directory / ("consumer-" + label + suffix)
        observed = _compile_and_run(prefix, ["--backend", "self", "--ir-scaffold=on",
                                            str(source)], output, env, native)
        if observed != oracle:
            raise ValueError(f"{label} package consumer differs: {str(observed)[:640]}")
    print("stage parity: private package import matches pcc0 and CPython")


def _target_library(compiler, directory, host, native):
    """The public target option selects the full Python compiler interface."""
    source = directory / "cross.py"
    source.write_text("def plus(n: int) -> int:\n    return n + 2\n", encoding="utf-8")
    target = "x86_64-unknown-linux-gnu"
    reference = None
    for label, command, env in (
        ("pcc0", [sys.executable, "-m", "pcc"], host),
        ("native", [str(compiler)], native),
    ):
        output = directory / (label + ".ll")
        # The stage's direct assembly route cannot produce library IR.
        # Leave executable builds untouched and let both compilers select
        # the public --python-library route from the requested output.
        library_env = env.copy()
        library_env.pop("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", None)
        library_env.pop("PCC_DIRECT_INDEXED_KERNEL_EMIT", None)
        library_env.pop("PCC_HOST_INDEXED_PROCESS_SPLIT", None)
        observed = _run([*command, "--backend", "self", "--python-library", "--target", target,
                         "--ir-scaffold=on", "--emit-llvm=" + str(output), str(source)], library_env)
        if observed[0] != 0 or not output.is_file():
            raise ValueError(f"{label} target library failed: {observed[2][-1024:]!r}")
        emitted = output.read_text(encoding="utf-8")
        if f'target triple = "{target}"' not in emitted or "define " not in emitted:
            raise ValueError(f"{label} did not emit a library for {target}")
        if reference is None:
            reference = emitted
        elif emitted != reference:
            raise ValueError(f"{label} target library IR differs from pcc0")
    print(f"stage parity: Python library emission for {target} matches pcc0")


def _c_programs(compiler, directory, host, native):
    single = directory / "single.c"
    single.write_text("int main(void) { return 6 * 7; }\n", encoding="utf-8")
    units = directory / "units"
    units.mkdir()
    (units / "value.h").write_text("#define OFFSET 17\nint value(void);\n", encoding="utf-8")
    (units / "value.c").write_text(
        '#include "value.h"\nint value(void) { return OFFSET; }\n', encoding="utf-8"
    )
    (units / "main.c").write_text(
        '#include "value.h"\nint main(void) { return value() + 25; }\n', encoding="utf-8"
    )
    for source, flags in ((single, []), (units, ["--separate-tus"])):
        for name, command, env in (
            ("pcc0", [sys.executable, "-m", "pcc"], host),
            ("native", [str(compiler)], native),
        ):
            suffix = ".exe" if os.name == "nt" else ""
            output = directory / (source.stem + "-" + name + suffix)
            args = ["--backend", "self", "--no-cache", *flags, str(source)]
            observed = _compile_and_run(command, args, output, env, native)
            if observed != (42, b"", b""):
                raise ValueError(f"{output.name} execution differs: {str(observed)[:640]}")
    print("stage parity: C single and separate translation units match pcc0")


def _checked_pass_report(report, label):
    """Fail-open optimization failures can be invisible in a smoke exit code."""
    if (report.get("opt_level") != 2 or report.get("enabled") is not True
            or report.get("disabled_passes") != []):
        raise ValueError(f"{label} did not enable the complete O2 pipeline")
    passes = report.get("passes")
    stats = report.get("stats")
    if not isinstance(passes, dict) or not isinstance(stats, dict):
        raise ValueError(f"{label} missing optimization pass report")
    for name, row in passes.items():
        if not isinstance(row, dict) or row.get("failures") != 0:
            raise ValueError(f"{label} failed optimization pass {name}: {str(row)[:640]}")
    for name in ("canonicalize", "alloc-decision", "ssa-loop-phi", "loop-rotate"):
        if not passes.get(name, {}).get("runs"):
            raise ValueError(f"{label} did not run optimization pass {name}")
    if stats.get("loop-rotate.rotate", 0) < 1:
        raise ValueError(f"{label} did not rotate the array walk")
    return {
        **report,
        "passes": {name: {k: v for k, v in row.items() if k != "total_time_ms"}
                   for name, row in passes.items()},
        "stats": {k: v for k, v in stats.items() if not k.endswith(".time_ms")},
    }


def _optimizer_parity(compiler, directory, native):
    """Compare the same uncached C++ input before target object emission."""
    from pcc.frontends.c.evaluator.native_artifact import (
        REQUEST_SCHEMA, RESPONSE_SCHEMA, artifact_from_wire, compile_request,
    )

    source = directory / "counter.cpp"
    code = (
        "struct Counter { int number; bool present; };\n"
        "void init(Counter *self) { self->number = 0; self->present = false; }\n"
        "int length(const int *a) { int i = 0; while (a[i]) { ++i; } return i; }\n"
        "int main() { Counter val; init(&val); return val.present; }\n"
    )
    source.write_text(code, encoding="utf-8")
    request = {
        "schema": REQUEST_SCHEMA,
        "unit": {"name": source.name, "path": str(source), "source": code},
        "base_dir": str(directory), "use_system_cpp": False, "include_dirs": [], "cpp_args": [],
        "cache_dir": None, "use_compile_cache": False, "frontend_opt_level": 2,
        "backend_sig": None, "target_triple": "x86_64-unknown-linux-gnu",
        "fsanitize": None, "evaluation_entry": None,
    }
    inputs = directory / "counter-request.json"
    output = directory / "counter-response.json"
    raw = json.dumps(request, sort_keys=True).encode("utf-8")
    inputs.write_bytes(raw)
    reference = compile_request(request)
    expected = _checked_pass_report(reference["pass_report"], "pcc0")
    rc, _, stderr = _run([str(compiler), "--pcc-c-unit-artifact-worker",
                          str(inputs), str(output)], native)
    if rc or not output.is_file():
        raise ValueError(f"{compiler.name} C++ worker failed ({rc}): {stderr[-640:]!r}")
    response = json.loads(output.read_bytes())
    if (not isinstance(response, dict) or response.get("schema") != RESPONSE_SCHEMA
            or response.get("outcome") != "passed"
            or response.get("request_sha256") != hashlib.sha256(raw).hexdigest()):
        raise ValueError(f"{compiler.name} C++ worker response does not match the request")
    actual = artifact_from_wire(response.get("artifact"), source.name)
    observed = _checked_pass_report(actual["pass_report"], compiler.name)
    for field in expected.keys() | observed.keys():
        if field not in expected or field not in observed or expected[field] != observed[field]:
            raise ValueError(f"{compiler.name} C++ pass report differs from pcc0 in {field}")
    # pass_stats is the human-readable rendering of the same timed report.
    for field in ("ir_text", "external_defs", "func_return_types", "function_symbols", "return_type"):
        if actual[field] != reference[field]:
            raise ValueError(f"{compiler.name} C++ {field} differs from pcc0")
    print("stage parity: C++ optimization passes and IR match pcc0")


def verify(compiler: Path, smoke_source: Path, native_stdout: bytes, environment: dict) -> int:
    directory = smoke_source.parent
    host = dict(environment, PYTHONPATH=str(ROOT), PCC_NO_AUTO_PCC1="1",
                PCC_OWNED_STDLIB_ONLY="1")
    native = native_environment(host, directory)
    try:
        _cli(compiler, host, native)
        output = directory / ("host-smoke.exe" if os.name == "nt" else "host-smoke")
        observed = _compile_and_run(
            [sys.executable, "-m", "pcc"],
            ["--ir-scaffold=on", "--backend", "self", str(smoke_source)], output, host, native,
        )
        if observed != (0, native_stdout.replace(b"\r\n", b"\n"), b""):
            raise ValueError(f"Python smoke differs from pcc0: {str(observed)[:640]}")
        print("stage parity: Python output matches pcc0")
        _package_site(compiler, directory, host, native)
        _c_programs(compiler, directory, host, native)
        _optimizer_parity(compiler, directory, native)
        _target_library(compiler, directory, host, native)
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        print(f"stage parity failed for {compiler.name}: {error}", file=sys.stderr)
        return 96
    return 0


def main(argv=None) -> int:
    """Run the same stage barrier under a portable supervisor's tree guard."""
    from scripts import bootstrap

    compiler, directory, stage = sys.argv[1:] if argv is None else argv
    options = bootstrap.Options(dict(os.environ, PCC_BOOTSTRAP_OUT_DIR=directory))
    return bootstrap.stage_exec_barrier(Path(compiler), int(stage), options)


if __name__ == "__main__":
    raise SystemExit(main())
