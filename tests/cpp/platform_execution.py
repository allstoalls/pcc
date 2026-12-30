"""Host-owned C++ emission for Linux x86_64, Linux arm64 and Darwin arm64 tests.

This is not native pcc1. External compilers are reference owners only. Cross
objects are deliberately separate from linking/running on the actual target.
Linux x86_64 uses the existing ELF adapter.
"""

from dataclasses import dataclass
import platform
import re
import sys

import pytest

from tests.cpp.owned_execution import (
    ENTRY,
    TARGET as LINUX_TARGET,
    HostArtifact,
    compile_host_cpp,
    entry_definition,
    generate_owned_cpp_unit,
)

DARWIN_TARGET = "arm64-apple-darwin"
LINUX_ARM_TARGET = "aarch64-unknown-linux-gnu"
TARGETS = (LINUX_TARGET, LINUX_ARM_TARGET, DARWIN_TARGET)


@dataclass(frozen=True)
class TargetObjects:
    target: str
    ir: tuple[str, ...]
    objects: tuple[bytes, ...]
    entry_symbol: str


def native_target() -> str:
    machine = platform.machine()
    if sys.platform == "linux" and machine in ("x86_64", "AMD64"):
        return LINUX_TARGET
    if sys.platform == "linux" and machine in ("arm64", "aarch64"):
        return LINUX_ARM_TARGET
    if sys.platform == "darwin" and machine == "arm64":
        return DARWIN_TARGET
    raise RuntimeError("C++ execution requires Linux x86_64, Linux arm64 or Darwin arm64")


def compile_target_objects(units, *, target: str) -> TargetObjects:
    """Only parse/lower/emit; never pretend a cross object was executed."""
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.cpp import CppParser

    if target not in TARGETS:
        raise ValueError("unsupported C++ test target: " + target)
    if not units or len({name for name, _ in units}) != len(units):
        raise ValueError("C++ project needs distinct translation units")
    ir_texts, objects = [], []
    entry = None
    for filename, source in units:
        parser = CppParser(target_triple=target)
        ast = parser.parse(source, filename)
        selected = entry_definition(parser.scope.lookup(ENTRY))
        if selected is not None:
            if entry is not None:
                raise ValueError("C++ project defines its entry more than once")
            entry = selected
        generator = generate_owned_cpp_unit(ast, source, filename, target)
        ir = str(generator.module)
        ir_texts.append(ir)
        objects.append(emit_owned_object(ir, target))
    if entry is None or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", entry):
        raise ValueError("C++ project needs one valid int cpp_test_entry()")
    return TargetObjects(target, tuple(ir_texts), tuple(objects), entry)


def darwin_observer_object(entry: str) -> bytes:
    """Observe an int, not source semantics; preserve all four result bytes.

    Darwin's LC_MAIN calls _main. The owned startup calls the C++ entry, saves
    its result across libSystem write, and returns it. A short write is a test
    failure rather than an exit-code-only success. No host assembler is used.
    """
    from pcc.backend.arm64_asm_driver import assemble_file
    from pcc.backend.macho_obj import emit_object

    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", entry):
        raise ValueError("invalid C++ observer entry symbol")
    assembly = (
        ".section __TEXT,__text,regular,pure_instructions\n"
        ".p2align 2\n.globl _main\n_main:\n"
        "  paciasp\n  stp x29, x30, [sp, #-32]!\n  mov x29, sp\n"
        f"  bl _{entry}\n"
        "  str w0, [sp, #16]\n"
        "  mov x0, #1\n  add x1, sp, #16\n  mov x2, #4\n  bl _write\n"
        "  cmp x0, #4\n  b.ne Lwrite_failed\n"
        "  ldr w0, [sp, #16]\n  b Ldone\n"
        "Lwrite_failed:\n  mov w0, #125\n"
        "Ldone:\n  ldp x29, x30, [sp], #32\n  autiasp\n  ret\n"
        ".subsections_via_symbols\n"
    )
    sections, undefined = assemble_file(assembly)
    return emit_object(sections, undefined=undefined)


def linux_arm_executable(objects, entry, *, observe, thread_storage=False):
    """Call the original entry. Optionally publish the complete four-byte result."""
    from pcc.backend.arm64_elf_driver import assemble_file
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable

    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", entry):
        raise ValueError("invalid C++ observer entry symbol")
    assembly = (
        ".section __TEXT,__text,regular,pure_instructions\n"
        ".p2align 2\n.globl _start\n_start:\n"
        + ("  mov x0, sp\n  bl cpp_test_thread_pointer\n  msr tpidr_el0, x0\n" if thread_storage else "")
        + f"  bl {entry}\n"
    )
    if observe:
        assembly += (
            "  sub sp, sp, #16\n  str w0, [sp]\n"
            "  mov x0, #1\n  mov x1, sp\n  mov x2, #4\n  mov x8, #64\n  svc #0\n"
            "  cmp x0, #4\n  b.ne Lwrite_failed\n  ldr w0, [sp]\n  b Ldone\n"
            "Lwrite_failed:\n  mov w0, #125\nLdone:\n"
        )
    assembly += "  mov x8, #93\n  svc #0\n"
    return link_static_executable(
        [assemble_file(assembly), *(parse_relocatable(obj) for obj in objects)], entry="_start",
    )


def linux_x86_main_object(data, support=(), memory=()):
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    from pcc.backend.x86_64_asm_driver import assemble_file
    from tests.cpp.owned_execution import THREAD_POINTER

    startup = assemble_file(
        ".intel_syntax noprefix\n.text\n.globl _start\n_start:\n"
        + (THREAD_POINTER if support else "")
        + "  call main\n  mov edi,eax\n  mov rax,60\n  syscall\n"
    )
    return link_static_executable(
        [startup, *(parse_relocatable(obj) for obj in (data, *support, *memory))], entry="_start")


def link_main_object(data, target, ir_texts=(), *, test_support_objects=()):
    """Link a program defining main, with no extra writes to stdout.

    ``ir_texts`` is its IR, which tells whether it needs the C++ runtime.
    """
    if target == DARWIN_TARGET:
        if test_support_objects:
            raise ValueError("explicit ELF test support is not a Darwin runtime")
        return _link_with_system_library([data, *exception_support(ir_texts)])
    from tests.cpp.static_runtime import memory_objects, runtime_objects
    support, memory = runtime_objects(target, ir_texts), memory_objects(target, ir_texts)
    # Explicit observer/test objects do not select the thread-storage runtime.
    extras = (*memory, *test_support_objects)
    if target == LINUX_ARM_TARGET:
        return linux_arm_executable((data, *support, *extras), "main", observe=False, thread_storage=bool(support))
    if target == LINUX_TARGET:
        return linux_x86_main_object(data, support, extras)
    raise ValueError("unsupported C++ test target: " + target)


def _link_with_system_library(objects):
    """A Darwin program of the C++ frontend's objects, without the owned runtime."""
    from pcc.backend.macho_exec import link_executable
    from tests.darwin_system_library import lend_system_library

    with pytest.MonkeyPatch.context() as patch:
        lend_system_library(patch)
        return link_executable(objects)


def exception_support(ir_texts):
    """The driver's support units, for the Darwin programs that need them."""
    from pcc.backend.owned_object_emit import emit_owned_object
    from tests.cpp.darwin_execution import allocation_support

    return [emit_owned_object(ir_text, DARWIN_TARGET) for ir_text in allocation_support("\n".join(ir_texts))]


def compile_native_cpp(units) -> HostArtifact:
    """Own emission/link/signing on the real host, never a reference fallback."""
    target = native_target()
    if target == LINUX_TARGET:
        return compile_host_cpp(units)
    compiled = compile_target_objects(units, target=target)
    if target == LINUX_ARM_TARGET:
        from tests.cpp.static_runtime import memory_objects, runtime_objects
        support = runtime_objects(target, compiled.ir)
        executable = linux_arm_executable((*compiled.objects, *support, *memory_objects(target, compiled.ir)),
                                          compiled.entry_symbol, observe=True,
                                          thread_storage=bool(support))
        return HostArtifact(compiled.ir, compiled.objects, executable)
    observer = darwin_observer_object(compiled.entry_symbol)
    support = exception_support(compiled.ir)
    executable = _link_with_system_library([observer, *compiled.objects, *support])
    return HostArtifact(
        compiled.ir, compiled.objects, executable,
        owner="host-python/pcc-cpp/pcc-self/pcc-macho",
    )
