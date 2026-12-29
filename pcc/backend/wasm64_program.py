"""Link a program for wasm64-unknown-unknown and write what runs it.

The suffix of the output chooses its form: ``.html`` is a page that runs the
program when a browser opens it, ``.mjs`` and ``.js`` run under Node or Deno,
and any other name receives the WebAssembly module, for a page that loads it
with ``pcc/runtime/wasm64/host.mjs``. The first two carry the module gzipped.
"""
import base64
import gzip
import os

from .wasm64_link import archive_definitions, link_wasm64

TARGET = "wasm64-unknown-unknown"
# What pcc/runtime/wasm64/host.mjs supplies.
HOST_FUNCTIONS = frozenset(("pcc_host_syscall",))

_SCRIPT_END = """
const words = globalThis.process ? globalThis.process.argv.slice(1) : ['program'];
const environment = globalThis.process ? globalThis.process.env : {};
const status = await run(await unpack('__PCC_MODULE__'), { args: words, env: environment });
if (globalThis.process) globalThis.process.exitCode = status;
"""


def link_wasm64_program(objects: list[tuple[str, bytes]], runtime: str) -> bytes:
    """One module from a program's objects and the runtime archive's path."""
    with open(runtime, "rb") as stream:
        definitions = archive_definitions(stream.read())
    return link_wasm64(objects, ["_start"], archive=definitions, host_functions=HOST_FUNCTIONS)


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
