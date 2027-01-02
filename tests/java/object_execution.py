"""Owned native execution of a program from the Java object domain.

The program, the C observer (ObjectRuntimeObserve.c) and a startup are
compiled, assembled and linked by PCC alone for the host: arm64 Mach-O on
Apple silicon, x86-64 ELF on Linux.

With PCC_TEST_OBJECT_TARGET=wasm64-unknown-unknown the same tests build and run
WebAssembly. That needs the target's runtime archive (scripts/build_runtime_archive.py),
which has the C library, and a JavaScript engine.
"""
import functools
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile

import pytest

from pcc.frontends.java import compile_sources

LINUX, DARWIN, WASM64 = "x86_64-unknown-linux-gnu", "arm64-apple-darwin", "wasm64-unknown-unknown"
CHOSEN = os.environ.get("PCC_TEST_OBJECT_TARGET", "")
assert CHOSEN in ("", WASM64), CHOSEN
HOST = CHOSEN or (DARWIN if sys.platform == "darwin" and platform.machine() == "arm64"
                  else LINUX if sys.platform == "linux" and platform.machine() == "x86_64" else None)
UNAVAILABLE = None if HOST else "requires an arm64 Darwin or x86-64 Linux host for owned execution"
if HOST == WASM64:
    from tests import wasm64_host
    UNAVAILABLE = wasm64_host.UNAVAILABLE or None
# The name of an executable, and what runs it.
PROGRAM = "program.mjs" if HOST == WASM64 else "program"


def command(path):
    return [*wasm64_host.engine(), str(path)] if HOST == WASM64 else [str(path)]


OBSERVER = Path(__file__).with_name("ObjectRuntimeObserve.c")

DARWIN_STARTUP = """.section __TEXT,__text,regular,pure_instructions
.globl _main
.p2align 2
_main:
  stp x29, x30, [sp, #-16]!
  mov x29, sp
  bl _observe
  ldp x29, x30, [sp], #16
  ret
.globl _observed_entry
.p2align 2
_observed_entry:
  b _ENTRY
.globl _observe_write
.p2align 2
_observe_write:
  b _write
.globl _observe_exit
.p2align 2
_observe_exit:
  b __exit
"""
LINUX_STARTUP = """.intel_syntax noprefix
.text
.globl _start
_start:
  mov edi, dword ptr [rsp]
  lea rsi, [rsp+8]
  call observe
  mov edi, eax
  mov eax, 60
  syscall
.globl observed_entry
observed_entry:
  jmp ENTRY
.globl observe_write
observe_write:
  mov eax, 1
  syscall
  ret
.globl observe_exit
observe_exit:
  mov eax, 60
  syscall
"""
WASM64_STARTUP = """target triple = "wasm64-unknown-unknown"
declare i32 @observe(i32, ptr)
declare void @"ENTRY"(i32)
declare i64 @write(i32, ptr, i64)
declare void @_exit(i32)
define i32 @main(i32 %count, ptr %arguments, ptr %environment) {
  %status = call i32 @observe(i32 %count, ptr %arguments)
  ret i32 %status
}
define void @observed_entry(i32 %selector) {
  call void @"ENTRY"(i32 %selector)
  ret void
}
define void @observe_write(i32 %descriptor, ptr %text, i64 %length) {
  %written = call i64 @write(i32 %descriptor, ptr %text, i64 %length)
  ret void
}
define void @observe_exit(i32 %status) {
  call void @_exit(i32 %status)
  ret void
}
"""


def forbidden(*args, **kwargs):
    raise AssertionError("a Java object program started an external build tool")


def c_object(name, path, text, **options):
    """Host object bytes of C code, compiled by PCC."""
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    evaluator = CEvaluator(backend="self", target_triple=HOST)
    units = evaluator.compile_translation_units([TranslationUnit(name, str(path), text)],
                                                use_system_cpp=False, use_compile_cache=False, **options)
    with tempfile.TemporaryDirectory(prefix="pcc_test_c_") as directory:
        output = Path(directory) / "code.o"
        evaluator.emit_compiled_units(units, emit_obj=str(output))
        return output.read_bytes()


@functools.lru_cache(maxsize=None)
def observer_object():
    """The observer, compiled once per test process."""
    return c_object(OBSERVER.name, OBSERVER, OBSERVER.read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=None)
def _provider_object(name, target, archive):
    """Link a leaf implementation without replacing the observer's heap."""
    from pcc.backend.owned_object_emit import emit_owned_object
    from tests.owned_runtime_c_fixture import runtime_ir, runtime_member

    with tempfile.TemporaryDirectory(prefix="pcc_test_provider_") as directory:
        if archive:
            return runtime_member(Path(directory), name).read_bytes()
        source = Path(__file__).resolve().parents[2] / "pcc/runtime/py" / (name + ".py")
        text = runtime_ir(source, Path(directory) / (name + ".ll"), target)
        return emit_owned_object(text.read_text(), target)


def provider_objects(module):
    """The archive supplies its own definitions on wasm64."""
    from pcc.ir.stdlib_bindings import PROVIDERS

    if HOST == WASM64:
        return ()
    modules = {PROVIDERS[f.name].module for f in module.functions
               if f.is_declaration and f.name in PROVIDERS}
    # The reference library supplies the mathematical functions.
    leaves = {name for name in modules if name.startswith("freestanding_")} - {"freestanding_libc_numeric"}
    return tuple(_provider_object(name, HOST, os.environ.get("PCC_RUNTIME_ARCHIVE")) for name in sorted(leaves))


@functools.lru_cache(maxsize=1)
def wasm64_library():
    """What the target's runtime defines. The archive must be there: tests start no build."""
    from pcc.backend.wasm64_program import library_definitions
    from pcc.driver.cli_program_link import runtime_archive
    return library_definitions(str(runtime_archive(WASM64)))


def link_wasm64_observed(entry, objects):
    """A script that runs the observer around ENTRY of the objects."""
    from pcc.backend.c_library_names import library_aliases
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.wasm64_link import link_wasm64
    from pcc.backend.wasm64_program import HOST_FUNCTIONS, package_wasm64_program
    parts = [emit_owned_object(WASM64_STARTUP.replace("ENTRY", entry), WASM64), observer_object(), *objects]
    module = link_wasm64([("part" + str(index), data) for index, data in enumerate(parts)], ["_start"],
                         archive=wasm64_library(), host_functions=HOST_FUNCTIONS, aliases=library_aliases())
    return package_wasm64_program(module, PROGRAM)


def link_program(compilation):
    """The complete host executable image around `static void run(int selector)`."""
    assert compilation.managed_runtime and compilation.entry[1] == "(I)V"
    symbol = compilation.entry_symbol
    if HOST == WASM64:
        return link_wasm64_observed(symbol, [compilation.emit_object()])
    if HOST == DARWIN:
        from pcc.backend import macho_exec, macho_obj
        from pcc.backend.arm64_asm_driver import assemble_file
        sections, undefined = assemble_file(DARWIN_STARTUP.replace("ENTRY", symbol))
        startup = macho_obj.emit_object(sections, undefined=undefined)
        return macho_exec.link_executable([compilation.emit_object(), observer_object(),
                                           *provider_objects(compilation.module), startup])
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    from pcc.backend.x86_64_asm_driver import assemble_file
    return link_static_executable([assemble_file(LINUX_STARTUP.replace("ENTRY", symbol)),
                                   parse_relocatable(observer_object()), parse_relocatable(compilation.emit_object()),
                                   *map(parse_relocatable, provider_objects(compilation.module))],
                                  entry="_start")


def compile_for_host(sources, entry_class, descriptor="(I)V", assertions=False):
    return compile_sources(sources, entry_class=entry_class, descriptor=descriptor, target=HOST,
                           assertions=assertions)


class Outcome:
    """What one process did; growth is what the last call kept (handles, objects)."""

    def __init__(self, process):
        self.status, self.output = process.returncode, process.stdout.decode("utf-8")
        self.errors, self.growth, self.allocations = process.stderr.decode("utf-8"), None, None
        counts = re.search(r"observed allocations (\d+) growth (-?\d+) (-?\d+)\n\Z", self.errors)
        if counts:
            self.errors, self.growth = self.errors[:counts.start()], (int(counts[2]), int(counts[3]))
            self.allocations = int(counts[1])


def compile_and_link(sources, entry_class, directory, assertions=False):
    """Build `static void run(int selector)` of a class without any external tool."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(subprocess, "Popen", forbidden)
        image = link_program(compile_for_host(sources, entry_class, assertions=assertions))
    executable = Path(directory) / PROGRAM
    executable.write_bytes(image)
    executable.chmod(0o755)
    return executable


def build_calls(sources, calls, directory):
    """One executable for many programs: its selector chooses the call to run.

    CALLS are Java statements. Each names a public class of SOURCES; a program
    keeps its own package, so the programs share only the owned library.
    """
    cases = "".join("case " + str(index) + ": " + call + " break;\n" for index, call in enumerate(calls))
    driver = ("package driver;\npublic class Select {\npublic static void run(int selector) throws Exception {\n"
              "switch (selector) {\n" + cases + "}\n}\n}\n")
    return compile_and_link({**sources, "driver/Select.java": driver}, "driver.Select", directory)


def run_call(executable, selector, rounds=1):
    return Outcome(subprocess.run([*command(executable), str(selector), str(rounds)], capture_output=True, timeout=20))
