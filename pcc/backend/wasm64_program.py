"""Link a program for wasm64-unknown-unknown and write what runs it.

The suffix of the output chooses its form: ``.html`` is a page that runs the
program when a browser opens it, ``.mjs`` and ``.js`` run under Node or Deno,
and any other name receives the WebAssembly module, for a page that loads it
with ``pcc/runtime/wasm64/host.mjs``. The first two carry the module gzipped.
"""
import base64
import gzip
import os

from .c_library_names import DIVISIONS, library_aliases
from .wasm64_encode import UNWIND_ENDED
from .wasm64_link import archive_definitions, link_wasm64

TARGET = "wasm64-unknown-unknown"
# What pcc/runtime/wasm64/host.mjs supplies.
HOST_FUNCTIONS = frozenset(("pcc_host_syscall",))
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


def unwind_object() -> bytes:
    """The shared entry that throws: the engine finds the frame that catches."""
    from .owned_object_emit import emit_owned_object

    return emit_owned_object(
        'target triple = "' + TARGET + '"\n'
        "declare void @llvm.pcc.unwind.enter(ptr, ptr, ptr)\n"
        "define void @__pcc_unwind(ptr %exception, ptr %frame) {\n"
        "  call void @llvm.pcc.unwind.enter(ptr null, ptr null, ptr %exception)\n"
        "  unreachable\n}\n", TARGET)


def unwind_ended_object() -> bytes:
    """What C++ does with an exception that nothing catches. Java defines its own."""
    from .owned_object_emit import emit_owned_object

    return emit_owned_object(
        'target triple = "' + TARGET + '"\ndeclare void @__pcc_cxx_terminate()\n'
        "define void @" + UNWIND_ENDED + "(ptr %exception) {\n"
        "  call void @__pcc_cxx_terminate()\n  unreachable\n}\n", TARGET)


def division_object() -> bytes:
    """C's functions that return a quotient and a remainder as one structure."""
    from .owned_object_emit import emit_owned_object
    lines = ['target triple = "' + TARGET + '"']
    for name, c_type in DIVISIONS:
        kind = "i32" if c_type == "int" else "i64"
        pair = "{ " + kind + ", " + kind + " }"
        lines += [
            "define " + pair + " @" + name + "(" + kind + " %a, " + kind + " %b) {",
            "  %q = sdiv " + kind + " %a, %b", "  %r = srem " + kind + " %a, %b",
            "  %first = insertvalue " + pair + " undef, " + kind + " %q, 0",
            "  %both = insertvalue " + pair + " %first, " + kind + " %r, 1",
            "  ret " + pair + " %both", "}",
        ]
    return emit_owned_object("\n".join(lines) + "\n", TARGET)


def library_definitions(runtime: str) -> dict[str, tuple[str, bytes]]:
    """What the runtime archive at a path defines, and the functions written here."""
    with open(runtime, "rb") as stream:
        definitions = archive_definitions(stream.read())
    divisions = division_object()
    for name, _kind in DIVISIONS:
        definitions[name] = ("wasm64_divisions.o", divisions)
    definitions["__pcc_unwind"] = ("wasm64_unwind.o", unwind_object())
    definitions[UNWIND_ENDED] = ("wasm64_unwind_ended.o", unwind_ended_object())
    return definitions


def link_wasm64_program(
    objects: list[tuple[str, bytes]], runtime: str, archives: list[str] | tuple[str, ...] = (),
) -> bytes:
    """One module from a program's objects, its archives and the runtime archive's path."""
    definitions: dict[str, tuple[str, bytes]] = {}
    for path in archives:
        with open(path, "rb") as stream:
            for name, (member, data) in archive_definitions(stream.read()).items():
                # Archives may have members of one name.
                definitions.setdefault(name, (path + "(" + member + ")", data))
    for name, found in library_definitions(runtime).items():
        definitions.setdefault(name, found)
    return link_wasm64(objects, ["_start"], archive=definitions, host_functions=HOST_FUNCTIONS,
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
