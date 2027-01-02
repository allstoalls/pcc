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
import re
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
    "object-helpers": _loop(24, """
        items = [i, 1, 2, 3]
        total += len(objprobe.get_slice(items, 1, 3))
        objprobe.del_slice(items, 1, 3)
        total += len(items)
        numbers = {i}
        total += objprobe.set_pop(numbers) == i
        data = bytearray(b"abc")
        objprobe.resize(data, 2)
        total += len(data)
        total += len(objprobe.decode(b"h\\0i\\0", None, -1)[0])
        total += objprobe.contiguous(data, 0x100, "C")[0] == 97
        total += len(objprobe.bad_text("%5d")) + len(repr(objprobe.Number(7)))
    """),
    "send": _loop(15, """
        source = steps(5)
        total += objprobe.send_value(source, None)[1]
        total += objprobe.send_value(source, 3)[1]
        status, result = objprobe.send_value(source, None)
        total += result + (status == "return")
        source = steps(4)
        total += objprobe.next_slot(source)[1]
        objprobe.next_slot(source)
        total += objprobe.next_slot(source)[1]
    """, """
        def steps(result):
            got = yield 1
            yield got
            return result
    """),
    "type-tuples": _loop(5, """
        bases, mro = objprobe.replace_base(Derived, Standard)
        total += Derived.__bases__ is bases
        total += Derived.__mro__ is mro
        total += isinstance(made, Standard)
        objprobe.replace_base(Derived, objprobe.Stand)
        total += isinstance(made, objprobe.Stand)
        total += not isinstance(made, Standard)
    """, """
        class Standard:
            pass

        Derived = objprobe.Derived
        made = Derived()
    """),
    "datetime-layout": _loop(5629, """
        total += sum(dateprobe.sizes())
        total += dateprobe.fields(stamp)[0] + dateprobe.fields(moment)[4]
        total += dateprobe.fields(delta)[1]
    """, """
        import datetime  # the extension asks for the module that the program holds

        made = dateprobe.make()
        stamp, moment, delta = made[1], made[6], made[7]
    """),
    "exception-subtypes": _loop(14, """
        try:
            statusexc.fail(3, "lost")
        except Status as error:
            total += error.code() + len(error.args)
        try:
            raise Status(4)
        except Exception as error:
            total += error.code()
        total += statusexc.caught(thrower)
    """, """
        Status = statusexc.Status

        def thrower():
            raise Status(5)
    """),
    "spec-bases": _loop(7, """
        joined = bases.join((bases.Mixin, bases.Left))
        both = joined()
        total += both.left() + both.left() + len(joined.__mro__)
        total += both.who() == "mixin"
        total += joined.__base__ is bases.Left
    """),
    "heap-type-cycles": _loop(4, """
        first = nodes.Node()
        second = nodes.Node()
        first.link(second)
        second.link(first)
        del first, second
        gc.collect()
        total += sum(nodes.counts())
    """, "import gc"),
    "special-methods": _loop(14, """
        source = counts.count(4)
        total += aiter(source) is source
        total += finish(drain(source))
        total += len("%(a)s" % keyed)
    """, """
        async def drain(source):
            total = 0
            async for value in source:
                total += value
            return total + await anext(source, 4)

        def finish(step):
            try:
                step.send(None)
            except StopIteration as stop:
                return stop.value

        keyed = counts.Keyed()
    """),
    "contexts-and-names": _loop(15, """
        items = [3, 1, 2]
        total += capinames.sort(items) + items[2] + capinames.reverse(items) + items[2]
        context = capinames.copy(saved)
        capinames.enter(context)
        total += color.get() == "red"
        color.set("green")
        capinames.leave(context)
        total += color.get() == "blue"
        total += len(capinames.encode("name")) + len(capinames.decode(b"name")[0])
        total += capinames.fspath("name") == "name"
    """, """
        import contextvars

        color = contextvars.ContextVar("color")
        color.set("red")
        saved = capinames.current()
        color.set("blue")
    """),
    "sys-attributes": _loop(7, """
        total += sysvalues.value("version_info")[0]
        total += sysvalues.value("modules")["sysvalues"] is sysvalues
        total += sysvalues.value("no_such_name") is NotImplemented
        total += sysvalues.pending()
    """),
    "slots": _loop(41, """
        inner = slotprobe.inner(spec, 0)
        total += slotprobe.module_facts(inner)[0] + len(inner.hello())
        total += slotprobe.by_token(Sub)[0] + len(slotprobe.constants())
    """, """
        import types

        class Sub(slotprobe.Box):
            pass

        spec = types.SimpleNamespace(name="inner")
    """),
    "critical-sections": _loop(24, """
        before = sections.total()
        sections.nested(left, right, 8)
        sections.both(right, left, 8)
        sections.locked(8)
        total += sections.total() - before
    """, "left, right = [], []"),
    "extension-lock": _loop(17, """
        before = gilguard.total()
        total += gilguard.turn(8) + gilguard.call(work)
        total += gilguard.total() - before
    """, """
        def work():
            return gilguard.turn(8) + 1
    """),
    "integer-layout": _loop(16, """
        wide = (1 << 70) + i
        needed, data = intlayout.native(wide, 16, 1)
        total += needed + (intlayout.fromnative(data[:16], 1, 0) == wide)
        total += (intlayout.export(wide)[2] == wide) + intlayout.writer(0, 2)
    """),
    "memory-views": _loop(43, """
        view = mv.view(20)
        mv.fill(b"hello world, a buffer")
        total += len(view) + view.nbytes + bytes(view[:5]).count(b"l")
        view[0:2] = b"xy"
        total += bytes(mv.view(2)) == b"xy"
    """),
    "error-results": _loop(43, """
        total += sum(error is not None for name, value, error in er.probe(plain))
    """, """
        class Plain:
            pass

        plain = Plain()
    """),
    "native-subclasses": _loop(30, """
        copied = copy.copy(slotted)
        total += copied.value + len(copied.a)
        copied = copy.copy(extended)
        total += copied.value + copied.x + Extended(5).value + nativesub.WithArgs(6).value
    """, """
        import copy

        class Slotted(nativesub.WithArgs):
            __slots__ = ("a",)

        class Extended(nativesub.WithArgs):
            pass

        slotted, extended = Slotted(8), Extended(7)
        slotted.a, extended.x = "a", 3
    """),
    "type-dict": _loop(6, """
        total += typedict.find(Plain, "count")[1] + typedict.find(typedict.C, "c_method")[0]
        total += typedict.size(table)
    """, """
        class Plain:
            count = 3

        table = {"a": 1, "b": 2}
    """),
}

# Test modules with a table of extensions. These features use the named row.
_ROWS = {
    "object-helpers": "object_helpers",
    "send": "object_helpers",
    "type-tuples": "object_helpers",
    "exception-subtypes": "statusexc",
}

_SEPARATE = {
    "visit-pointer-slot": ("compile", "Addressable C visitor operands require compiler rejection controls."),
    "module-state": ("link", "The standalone C probe links PCC-private module and GC root operations."),
    "exception-exports": ("link", "PyInit_excexports publishes the exceptions once during import."),
    "mutex": ("runtime", "The contention probe sleeps twice for 30 ms per call. Check correctness only."),
    "fork": ("runtime", "Each call waits for a process, whose cost is the kernel's. Check correctness only."),
    "capsule-modules": ("compile", "The compiler reads the names from the extension. The program does no work for it."),
}
# Features without an extension of their own, and the test that covers them.
_COVERED_BY = {
    "module-state": "tests/python/test_capi_module_state_publication.py",
    "visit-pointer-slot": "tests/c/test_c_fail_closed.py",
    "capsule-modules": "tests/python/test_native_extension_module_discovery.py",
}


def _producer(source_file, feature):
    """Read (module, symbols, digest, C source, program, output) from their existing owner."""
    path = ROOT / source_file
    owner = importlib.import_module(source_file[:-3].replace("/", "."))
    if Path(owner.__file__).resolve() != path or owner.run_native is not probe.run_native:
        raise ValueError(f"unexpected C API producer for {source_file}")
    row = _ROWS.get(feature.removeprefix("python.capi-"))
    if row is None:
        calls = [node for node in ast.walk(ast.parse(path.read_bytes()))
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "run_native"]
        call, = calls
        name, source, program, expected, symbols = (
            getattr(owner, node.id) if isinstance(node, ast.Name) else ast.literal_eval(node)
            for node in call.args[1:6])
    elif isinstance(owner.CASES, dict):
        _, name, symbols = owner.CASES[row]
        source, program, expected = owner.sources(row)
    else:
        (name, source, program, expected, symbols), = [case for case in owner.CASES if case[0] == row]
    if not symbols or len(re.findall(rf"\bPy(?:Init|ModExport)_{name}\(", source)) != 1:
        raise ValueError(f"unrecognized C API probe for {source_file}")
    return name, tuple(sorted(symbols)), hashlib.sha256(source.encode()).hexdigest(), source, program, expected


def _extension(feature, source_file, operation, phase="runtime", reason=None):
    module, symbols, digest, *_ = _producer(source_file, feature)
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
            source = _COVERED_BY.get(key)
            if source is None:
                result[feature] = _extension(feature, sources[0], None, phase, reason)
            else:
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
    module, symbols, digest, source, program, expected = _producer(case.source_file, case.feature)
    if (module, symbols, digest) != (case.module, case.symbols, case.source_sha256):
        raise ValueError(f"changed extension producer for {case.feature}")
    if case.program is None:
        return source, program, expected
    # Exercise reuse, including the cumulative buffer release counter.
    return source, case.program + "\nprint(op(64))\nprint(op(64))\n", f"{case.expected_64}\n" * 2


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
    # The runner takes the arguments that are left as the names of its cases.
    source = case.program + "\nimport sys\n"
    source += f"if {case.module}.__file__ != sys.argv.pop(3):\n"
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
