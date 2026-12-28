"""Counted operations on the same C extensions as the Python compatibility tests.

Use cases()[feature].program to define op(count) in a benchmark driver.
prepare(case, out, archive) builds the extension with host PCC's self backend.
The CLI checks results only. Use --reference explicitly for the CPython arm.
"""
from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
import hashlib
import importlib
import json
import os
from pathlib import Path
from textwrap import dedent, indent

from tests.python import capi_extension_probe as probe


ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Case:
    feature: str
    phase: str
    source_file: str
    module: str | None = None
    source_sha256: str | None = None
    symbols: tuple[str, ...] = ()
    program: str | None = None
    expected_64: int | None = None
    reason: str | None = None


def _loop(value, body, setup=""):
    program = dedent(setup).strip() + "\n\ndef op(count: int) -> int:\n"
    program += "    total = 0\n    for i in range(count):\n"
    program += indent(dedent(body).strip(), "        ") + "\n    return total\n"
    return program, value * 64


_OPERATIONS = {
    "buffer-slots": _loop(1, """
        current = bufslots.check()
        total += current == releases[0] + 1
        releases[0] = current
    """, "releases = [0]"),
    "matrix-slots": _loop(83, """
        total += (matrix @ matrix) + (matrix @ 1) + (1 @ matrix) + matrixslot.square(matrix)
    """, "matrix = matrixslot.Matrix()"),
    "extension-scalars": _loop(49, """
        total += int(scalars.Index) + int(float(scalars.Index))
        total += int(scalars.Wide) == 1208925819614629174706177
        total += float(scalars.Wide) == -1.25
        total += scalars.as_double(scalars.Wide) == -1.25
    """),
    "warnings": _loop(45, """
        with warnings.catch_warnings(record=True) as log:
            warnings.simplefilter("always")
            total += warnprobe.emit() + len(log)
    """, "import warnings"),
    "tracebacks": _loop(4, """
        exc = ValueError(i)
        total += tbprobe.exchange(exc, trace) is trace
        total += tbprobe.roundtrip(exc) is exc
        total += exc.__traceback__ is trace
        total += tbprobe.exchange(exc, None) is None
    """, """
        def saved_trace():
            try:
                raise KeyError("source")
            except KeyError as exc:
                return exc.__traceback__

        trace = saved_trace()
    """),
    "descriptor-slots": _loop(43, """
        fields = {"x": 42}
        total += cytypes.check(holder, fields) is fields
        total += holder.x
    """, """
        class Holder:
            pass

        holder = Holder()
    """),
    "metaclass-spec": _loop(2, """
        total += cytypes.declared_name() == "cytypes.Descriptor"
        total += cytypes.qualified(int) == "int"
    """),
    "cython-options": _loop(7, """
        options = {}
        total += cyoptions.identity()
        total += cyoptions.update(options, {"value": 5}) is options
        total += options["value"]
    """),
    "callbacks": _loop(7, """
        receiver = []
        callback = cycb.make(receiver, "runtime")
        total += callback() is receiver
        total += callback.__module__ == "runtime"
        total += cycb.classify(KeyError) + len(cycb.buffer())
    """),
    "cython-modules": _loop(4, """
        fresh = cymods.make("unregistered")
        total += fresh.__name__ == "unregistered"
        total += cymods.lookup("unregistered") is None
        fresh.temp = i
        cymods.drop_temp(fresh)
        total += not hasattr(fresh, "temp")
        total += cymods.is_range(range(i))
    """),
    "cython-operators": _loop(14, """
        items = [2]
        total += cyops.apply(0, items, [4]) is items
        total += cyops.apply(1, items, 2) is items
        total += items[1] + len(items) + len(cyops.decode(1))
    """),
    "integer-constants": _loop(257, """
        first, second = cyints.numbers()
        total += first == 18446744073709551616
        total += second == 210306068529402873165736369884012333109
        total += cyints.parse("0x_FF", 0)
    """),
    "static-free": _loop(2416, "total += readyfree.check()"),
    "type-flags": _loop(3, """
        total += flagdemo.flags(flagdemo.Fixed) == flagdemo.Fixed.__flags__
        flags = flagdemo.flags(flagdemo.Heap)
        total += flags == flagdemo.Heap.__flags__
        total += bool(flags & (1 << 9))
    """),
    "extension-descriptors": _loop(17, """
        total += cls.origin(position) + cls.count(position, 1, 2)
        total += desckinds.definition(cls.index) + desckinds.definition(cls.start)
        total += cls.origin is cls.origin
    """, """
        cls = desckinds.Position
        position = cls()
    """),
}

_SEPARATE = {
    "visit-pointer-slot": ("compile", "Addressable C visitor operands require compiler rejection controls."),
    "module-state": ("link", "The standalone C probe links PCC-private module and GC root operations."),
    "exception-exports": ("link", "PyInit_excexports publishes the exceptions once during import."),
    "mutex": ("runtime", "The contention probe sleeps twice for 30 ms per call. Check correctness only."),
}


def _producer(source_file):
    """Read the C source and the ABI expectations from their existing owner."""
    path = ROOT / source_file
    owner = importlib.import_module(source_file[:-3].replace("/", "."))
    if Path(owner.__file__).resolve() != path or owner.run_native is not probe.run_native:
        raise ValueError(f"unexpected C API producer for {source_file}")
    calls = [node for node in ast.walk(ast.parse(path.read_bytes()))
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "run_native"]
    call, = calls
    name = ast.literal_eval(call.args[1])
    symbols = tuple(sorted(ast.literal_eval(call.args[5])))
    if (ast.unparse(call.args[2]) != "EXTENSION" or not symbols
            or owner.EXTENSION.count("PyInit_" + name + "(") != 1):
        raise ValueError(f"unrecognized C API probe for {source_file}")
    expected = (ast.literal_eval(call.args[4]) if isinstance(call.args[4], ast.Constant)
                else owner.EXPECTED)
    return owner, name, symbols, hashlib.sha256(owner.EXTENSION.encode()).hexdigest(), expected


def _extension(feature, source_file, operation, phase="runtime", reason=None):
    _, module, symbols, digest, _ = _producer(source_file)
    program = expected = None
    if operation is not None:
        body, expected = operation
        program = f"import {module}\n" + body
    return Case(feature, phase, source_file, module, digest, symbols, program, expected, reason)


def cases() -> dict[str, Case]:
    """One row per C API feature. Only rows with a program have a counted operation."""
    inventory = json.loads((ROOT / "specs/features/python.json").read_bytes())
    result = {}
    for row in inventory["features"]:
        feature = row["id"]
        if not feature.startswith("python.capi-"):
            continue
        key = feature.removeprefix("python.capi-")
        sources = [test.split("::")[0] for test in row["tests"]]
        if key in _OPERATIONS:
            result[feature] = _extension(feature, sources[0], _OPERATIONS[key])
        else:
            phase, reason = _SEPARATE[key]
            if key in ("mutex", "exception-exports"):
                result[feature] = _extension(feature, sources[0], None, phase, reason)
            else:
                source = ("tests/python/test_capi_module_state_publication.py"
                          if key == "module-state" else "tests/c/test_c_fail_closed.py")
                if source not in sources:
                    raise ValueError(f"missing C API evidence for {feature}")
                result[feature] = Case(feature, phase, source, reason=reason)
    return result


def capsule_case() -> Case:
    """Supplementary NumPy ownership operation outside the language inventory."""
    return _extension("capsule-lifetime", "tests/python/test_capi_capsule_lifetime.py", _loop(2, """
        before = owners.destroyed()
        capsule = owners.make()
        total += type(capsule).__name__ == "PyCapsule"
        del capsule
        total += owners.destroyed() - before
    """))


def _inputs(case):
    if not case.module:
        raise ValueError(case.reason)
    owner, module, symbols, digest, expected = _producer(case.source_file)
    if (module, symbols, digest) != (case.module, case.symbols, case.source_sha256):
        raise ValueError(f"changed extension producer for {case.feature}")
    if case.program is None:
        return owner.EXTENSION, owner.PROGRAM, expected
    # Exercise reuse, including the cumulative buffer release counter.
    return owner.EXTENSION, case.program + "\nprint(op(64))\nprint(op(64))\n", f"{case.expected_64}\n" * 2


def _site(out):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError(f"expected an empty output directory: {out}")
    site = out / "site"
    site.mkdir()
    return site


def prepare(case: Case, out: Path, archive: Path) -> Path:
    """Build only the owned C extension. Return the path to load from its private site."""
    source, _, _ = _inputs(case)
    if probe.NO_SHARED_LINKER:
        raise ValueError(probe.NO_SHARED_LINKER)
    archive = Path(archive).resolve(strict=True)
    site = _site(out)
    path = site.parent / (case.module + ".c")
    path.write_bytes(source.encode())
    image = probe.extension_library(path, case.module, set(case.symbols), archive, site.parent)
    if hashlib.sha256(path.read_bytes()).hexdigest() != case.source_sha256:
        raise ValueError("C extension source changed during compilation")
    library = site / (case.module + ".so")
    with library.open("xb") as stream:
        stream.write(image)
    return library


def reference(case: Case, out: Path) -> Path:
    """Explicit CPython reference build and output check using the existing test producer."""
    source, program, expected = _inputs(case)
    site = _site(out)
    library = site / (case.module + ".so")
    program += (f"\nif {case.module}.__file__ != {str(library)!r}:\n"
                "    raise RuntimeError('unexpected reference extension')\n")
    probe.run_reference(site, case.module, source, program, expected)
    return library


def checked_library(case: Case, directory: Path, *, cpython: bool) -> Path:
    """Require the exact extension verified with this source and toolchain."""
    directory = directory.resolve(strict=True)
    receipt = json.loads((directory / "verified.json").read_bytes())
    path = directory / "site" / (case.module + ".so")
    compiler = "CPython reference" if cpython else "pcc0"
    if (receipt.get("feature") != case.feature or receipt.get("phase") != "runtime"
            or receipt.get("source_sha256") != case.source_sha256
            or receipt.get("extension_compiler") != compiler
            or receipt.get("extension") != str(path) or path.resolve(strict=True) != path
            or receipt.get("image_sha256") != hashlib.sha256(path.read_bytes()).hexdigest()):
        raise ValueError(f"unexpected {compiler} extension for {case.feature}")
    return path


def measured_sources(feature: str, directory: Path, reference: Path, owned: Path):
    """Return a common Python workload and its two independently verified sites."""
    case = capsule_case() if feature == "capsule-lifetime" else cases()[feature]
    if case.program is None:
        raise ValueError(case.reason)
    baseline = checked_library(case, reference, cpython=True)
    native = checked_library(case, owned, cpython=False)
    if baseline.samefile(native):
        raise ValueError("the two engines need separately built extensions")
    source = case.program + "\nimport sys\n"
    source += f"if {case.module}.__file__ != sys.argv[3]:\n"
    source += "    raise RuntimeError('unexpected extension path')\n"
    source += f"CASES = {{{feature!r}: (op, {case.expected_64})}}\n"
    (directory / "subject.py").write_text(source, encoding="utf-8")
    return baseline, native


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("feature")
    parser.add_argument("--out", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reference", action="store_true", help="build with the CPython reference toolchain")
    mode.add_argument("--pcc1", type=Path, help="use native pcc1 for the Python driver only")
    args = parser.parse_args()
    case = capsule_case() if args.feature == "capsule-lifetime" else cases()[args.feature]
    directory = args.out.resolve()
    os.environ.update(HOME=str(directory), XDG_CACHE_HOME=str(directory / "cache"),
                      TMPDIR=str(directory), PYTHONDONTWRITEBYTECODE="1", PCC_NO_AUTO_PCC1="1")
    if args.reference:
        library = reference(case, directory)
        driver = "CPython"
    else:
        from tests.integration.pcc_native_e2e import compile_run_assert_no_libpython

        archive = Path(os.environ["PCC_RUNTIME_ARCHIVE"]).resolve(strict=True)
        library = prepare(case, directory, archive)
        _, program, expected = _inputs(case)
        driver = str(args.pcc1.resolve(strict=True)) if args.pcc1 else "pcc0"
        compile_run_assert_no_libpython(
            args.pcc1 if args.pcc1 else "pcc0", directory, driver_src=program,
            expected_stdout=expected.removesuffix("\n"), compile_site=str(library.parent),
            expected_extensions=(library,), label=case.feature,
        )
    result = dict(feature=case.feature, phase=case.phase, driver=driver,
                  extension_compiler="CPython reference" if args.reference else "pcc0",
                  source_sha256=case.source_sha256, extension=str(library),
                  image_sha256=hashlib.sha256(library.read_bytes()).hexdigest())
    with (directory / "verified.json").open("x") as stream:
        json.dump(result, stream, indent=2)


if __name__ == "__main__":
    main()
