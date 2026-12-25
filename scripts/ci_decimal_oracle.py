"""Admit a C-accelerated, exact-version CPython for the decimal oracle only.

Some CPython tool-cache builds omit libmpdec. Their decimal fallback is not
the C module whose conversions, errors and contexts PCC compares. Do not
change the pytest/uv/Stage1 interpreter or the decimal workload to hide that.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys

from scripts.ci_pytest_shards import shard_files

ROOT = Path(__file__).resolve().parents[1]
ENV = "PCC_DECIMAL_ORACLE_PYTHON"
MODULE = "tests/python/test_native_decimal_module.py"

# Run under the candidate itself, with -I: do not accept the fallback or a
# shadow module through the checkout, PYTHONPATH or the user's site packages.
PROBE = r'''
import decimal, _decimal, importlib.machinery, json, platform, struct, sys
loader = _decimal.__spec__.loader
assert isinstance(loader, importlib.machinery.ExtensionFileLoader) or loader is importlib.machinery.BuiltinImporter
assert decimal.Decimal is _decimal.Decimal and decimal.Context is _decimal.Context
assert decimal.getcontext is _decimal.getcontext and decimal.setcontext is _decimal.setcontext
current = decimal.getcontext()
precision = current.prec
for bad in (5, None):
    try:
        decimal.setcontext(bad)
    except TypeError:
        pass
    else:
        raise AssertionError("decimal.setcontext accepted an invalid context")
    assert decimal.getcontext() is current and current.prec == precision
with decimal.localcontext(decimal.Context(prec=5)) as ctx:
    assert decimal.Decimal("0.1") + decimal.Decimal("0.2") == decimal.Decimal("0.3")
    assert decimal.Decimal(1) / decimal.Decimal(3) == decimal.Decimal("0.33333")
    assert ctx.flags[decimal.Inexact] and ctx.flags[decimal.Rounded]
assert decimal.getcontext() is current
print(json.dumps(dict(implementation=sys.implementation.name,
    version=list(sys.version_info[:3]), releaselevel=sys.version_info.releaselevel,
    system=platform.system(), machine=platform.machine(), pointer_bits=8*struct.calcsize("P"),
    executable=sys.executable, accelerator=_decimal.__spec__.origin,
    libmpdec=_decimal.__libmpdec_version__, checked=True)))
'''


class OracleError(ValueError):
    pass


def pinned_version(root=ROOT):
    version = (root / ".python-version").read_text(encoding="utf-8").strip()
    parts = version.split(".")
    if len(parts) != 3 or not all(part.isdecimal() for part in parts):
        raise OracleError("decimal oracle needs an exact CPython release")
    return version


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def qualify(executable, version, *, run=subprocess.run):
    """Return measured provider identity, or fail before the native compile."""
    path = Path(executable)
    if not path.is_absolute() or not path.is_file() or "\n" in str(path) or "\r" in str(path):
        raise OracleError("decimal oracle needs an absolute executable path")
    result = run([str(path), "-I", "-B", "-c", PROBE], capture_output=True, text=True, timeout=30)
    if result.returncode != 0 or result.stderr:
        raise OracleError("C-accelerated decimal oracle failed: " + (result.stderr or result.stdout)[-2000:])
    try:
        row = json.loads(result.stdout)
    except (ValueError, TypeError) as error:
        raise OracleError("decimal oracle did not return its checked identity") from error
    expected = dict(implementation="cpython", version=[int(part) for part in version.split(".")],
                    releaselevel="final", system=platform.system(), machine=platform.machine(),
                    pointer_bits=8 * struct.calcsize("P"), checked=True)
    if (not isinstance(row, dict) or any(row.get(key) != value for key, value in expected.items())
            or row.get("checked") is not True
            or not isinstance(row.get("executable"), str)
            or Path(row["executable"]).resolve() != path.resolve()
            or not isinstance(row.get("accelerator"), str)
            or not isinstance(row.get("libmpdec"), str) or not row["libmpdec"]):
        raise OracleError("decimal oracle version/architecture/accelerator/semantics are not admitted: " + repr(row))
    origin = row["accelerator"]
    if origin != "built-in" and (not Path(origin).is_absolute() or not Path(origin).is_file()):
        raise OracleError("decimal C accelerator does not identify its actual extension")
    return dict(row, invocation=str(path), executable_sha256=digest(path),
                accelerator_sha256=None if origin == "built-in" else digest(origin))


def oracle_python(root=ROOT, environ=None):
    """Test-time admission; an explicit invalid override never falls back."""
    env = os.environ if environ is None else environ
    chosen = env.get(ENV, sys.executable)
    return qualify(chosen, pinned_version(root))["invocation"]


def owns_decimal(root, marker, partition, shard):
    return (marker == "integration" and partition == "remainder"
            and MODULE in shard_files(root, shard, marker))


def prepare(root, marker, partition, shard, *, install_dir, github_env, receipt, environ=None,
            probe=qualify, run=subprocess.run):
    """Only the selected marker job may provision a separate uv-managed oracle."""
    env = os.environ if environ is None else environ
    report = dict(schema="pcc.decimal-oracle.v1", marker=marker, partition=partition,
                  shard=shard, module=MODULE, status="NOT_OWNED")
    try:
        if not owns_decimal(root, marker, partition, shard):
            return report
        version = pinned_version(root)
        report.update(status="FAILED", required_version=version)
        explicit = ENV in env
        selected = env.get(ENV, sys.executable)
        try:
            identity = probe(selected, version)
            provider = "explicit" if explicit else "host"
        except OracleError as error:
            report["host_rejection"] = str(error)
            if explicit:
                raise
            # A separate install dir and --no-bin mean neither the host uv
            # project nor a PATH executable is selected/replaced. This runs
            # before the marker owner forbids Python downloads inside tests.
            managed_env = dict(env, UV_PYTHON_INSTALL_DIR=str(install_dir))
            install = ["uv", "python", "install", "--managed-python", "--no-bin", version]
            # --no-project alone still permits the active or nearby venv.
            # Resolve only the separately installed managed base interpreter.
            found = ["uv", "python", "find", "--system", "--managed-python", "--no-project", version]
            for command, timeout in ((install, 180), (found, 30)):
                result = run(command, cwd=root, env=managed_env, capture_output=True,
                             text=True, timeout=timeout)
                report.setdefault("managed_commands", []).append(
                    dict(argv=command, returncode=result.returncode,
                         stdout=result.stdout, stderr=result.stderr))
                if result.returncode != 0:
                    raise OracleError("managed decimal oracle setup failed: " + result.stderr[-2000:])
            selected = result.stdout.strip()
            # Do not accept an unrelated installation or shell output.
            if not Path(selected).resolve().is_relative_to(Path(install_dir).resolve()):
                raise OracleError("managed decimal oracle was not installed in its dedicated directory")
            identity = probe(selected, version)
            provider = "uv-managed"
        path = identity["invocation"]
        if "\n" in path or "\r" in path:
            raise OracleError("invalid oracle path for GITHUB_ENV")
        with Path(github_env).open("a", encoding="utf-8") as stream:
            stream.write(ENV + "=" + path + "\n")
        report.update(status="ADMITTED", provider=provider, identity=identity)
        return report
    except Exception as error:
        report.update(status="FAILED", error=str(error))
        raise
    finally:
        receipt = Path(receipt)
        receipt.parent.mkdir(parents=True, exist_ok=True)
        receipt.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--marker", required=True)
    parser.add_argument("--partition", required=True)
    parser.add_argument("--shard", required=True)
    parser.add_argument("--install-dir", type=Path, required=True)
    parser.add_argument("--github-env", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(ROOT, args.marker, args.partition, args.shard,
        install_dir=args.install_dir, github_env=args.github_env, receipt=args.receipt), sort_keys=True))


if __name__ == "__main__":
    main()
