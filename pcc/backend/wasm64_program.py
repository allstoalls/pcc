"""Link a program for wasm64-unknown-unknown and write what runs it.

The suffix of the output chooses its form: ``.html`` is a page that runs the
program when a browser opens it, ``.mjs`` and ``.js`` run under Node or Deno,
and any other name receives the WebAssembly module, for a page that loads it
with ``pcc/runtime/wasm64/host.mjs``. The first two carry the module gzipped.
"""
import base64
import gzip
import os

from .wasm64_encode import UNWIND_ENDED
from .wasm64_link import archive_definitions, link_wasm64

TARGET = "wasm64-unknown-unknown"
# What pcc/runtime/wasm64/host.mjs supplies.
HOST_FUNCTIONS = frozenset(("pcc_host_syscall",))
# ``long double`` is ``double`` here, so each of these also has the name that
# ends in "l".
_DOUBLE_FUNCTIONS = (
    "acos asin atan atan2 cos sin tan acosh asinh atanh cosh sinh tanh exp exp2 expm1 frexp ilogb ldexp log log10 "
    "log1p log2 logb modf scalbn scalbln cbrt fabs hypot pow sqrt erf erfc ceil floor nearbyint rint lrint llrint "
    "round lround llround trunc fmod remainder remquo copysign nan nextafter fdim fmax fmin fma"
)
# C's functions that return a quotient and a remainder as one structure.
_DIVISIONS = (("div", "i32"), ("ldiv", "i64"), ("lldiv", "i64"), ("imaxdiv", "i64"))

_SCRIPT_END = """
import process from 'node:process';
const { readSync } = await import('node:fs');
const readInput = (size) => {
  const bytes = new Uint8Array(size);
  for (;;) {
    try {
      return bytes.subarray(0, readSync(0, bytes));
    } catch (error) {
      if (error.code === 'EOF') return bytes.subarray(0, 0);
      if (error.code !== 'EAGAIN') throw error;
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 5);
    }
  }
};
process.exitCode = await run(await unpack('__PCC_MODULE__'), { args: process.argv.slice(1), env: process.env, stdin: readInput });
"""


def library_aliases() -> dict[str, str]:
    """Other names of the functions that programs link."""
    names = {"strtold": "strtod", "nexttoward": "nextafter", "nexttowardl": "nextafter"}
    for name in _DOUBLE_FUNCTIONS.split(" "):
        names[name + "l"] = name
    # What C++ does with an exception that nothing catches.
    names[UNWIND_ENDED] = "__pcc_cxx_terminate"
    return names


def division_object() -> bytes:
    from .owned_object_emit import emit_owned_object

    lines = ['target triple = "' + TARGET + '"']
    for name, kind in _DIVISIONS:
        pair = "{ " + kind + ", " + kind + " }"
        lines += [
            "define " + pair + " @" + name + "(" + kind + " %a, " + kind + " %b) {",
            "  %q = sdiv " + kind + " %a, %b", "  %r = srem " + kind + " %a, %b",
            "  %first = insertvalue " + pair + " undef, " + kind + " %q, 0",
            "  %both = insertvalue " + pair + " %first, " + kind + " %r, 1",
            "  ret " + pair + " %both", "}",
        ]
    return emit_owned_object("\n".join(lines) + "\n", TARGET)


def unwind_object() -> bytes:
    """The shared entry that throws: the engine finds the frame that catches."""
    from .owned_object_emit import emit_owned_object

    return emit_owned_object(
        'target triple = "' + TARGET + '"\n'
        "declare void @llvm.pcc.unwind.enter(ptr, ptr, ptr)\n"
        "define void @__pcc_unwind(ptr %exception, ptr %frame) {\n"
        "  call void @llvm.pcc.unwind.enter(ptr null, ptr null, ptr %exception)\n"
        "  unreachable\n}\n", TARGET)


def library_definitions(runtime: str) -> dict[str, tuple[str, bytes]]:
    """What the runtime archive at a path defines, and the functions written here."""
    with open(runtime, "rb") as stream:
        definitions = archive_definitions(stream.read())
    divisions = division_object()
    for name, _kind in _DIVISIONS:
        definitions[name] = ("wasm64_divisions.o", divisions)
    definitions["__pcc_unwind"] = ("wasm64_unwind.o", unwind_object())
    return definitions


def link_wasm64_program(objects: list[tuple[str, bytes]], runtime: str) -> bytes:
    """One module from a program's objects and the runtime archive's path."""
    return link_wasm64(objects, ["_start"], archive=library_definitions(runtime), host_functions=HOST_FUNCTIONS,
                       aliases=library_aliases())


def link_wasm64_entry(program: bytes, symbol: str) -> bytes:
    """One module of an object that needs no runtime: call ``symbol``, then exit 0."""
    from .owned_object_emit import emit_owned_object

    start = ('target triple = "' + TARGET + '"\n'
             "declare void @" + symbol + "()\n"
             "define void @_start(ptr %block) {\n  call void @" + symbol + "()\n  ret void\n}\n")
    objects = [("program", program), ("start", emit_owned_object(start, TARGET))]
    return link_wasm64(objects, ["_start"], host_functions=HOST_FUNCTIONS)


def package_wasm64_program(module: bytes, output: str) -> bytes:
    """The bytes of ``output``: the module itself, or a file that also runs it."""
    suffix = os.path.splitext(output)[1].lower()
    if suffix not in (".html", ".mjs", ".js"):
        return module
    from pcc.driver.paths import resolve_pcc_dir_from_environment

    directory = os.path.join(resolve_pcc_dir_from_environment(__file__), "runtime", "wasm64")
    with open(os.path.join(directory, "host.mjs"), encoding="utf-8") as stream:
        host = stream.read()
    encoded = base64.b64encode(gzip.compress(module, mtime=0)).decode("ascii")
    if suffix == ".html":
        with open(os.path.join(directory, "page.html"), encoding="utf-8") as stream:
            page = stream.read()
        return page.replace("__PCC_HOST__", host).replace("__PCC_MODULE__", encoded).encode("utf-8")
    return (host + _SCRIPT_END.replace("__PCC_MODULE__", encoded)).encode("utf-8")
