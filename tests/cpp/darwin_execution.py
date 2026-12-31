"""Owned native execution of C++ translation units on an arm64 Darwin host.

Each unit is compiled by PCC for arm64-apple-darwin (C++ frontend, shared C
code generator, owned object emitter); an observer `main` assembled by PCC's
own assembler calls `int cpp_test_entry()`, writes its result as four
little-endian bytes and returns it; PCC's own Mach-O linker links them. No
external compiler, assembler or linker runs. The Linux x86-64 lane stays in
tests.cpp.owned_execution.

The reference helper compiles the same unchanged units with a development
`clang++ -std=c++17`, or the standard that a test names (PCC_CPP_REFERENCE, else
PATH), and an equivalent observer main. It is a labeled reference experiment, never PCC ownership evidence.
"""
import functools
import os
import platform
import shutil
import subprocess
import sys

import pytest

TARGET = 'arm64-apple-darwin'
UNAVAILABLE = (None if sys.platform == 'darwin' and platform.machine() == 'arm64'
               else 'requires an arm64 Darwin host for owned Mach-O execution')
REFERENCE = os.environ.get('PCC_CPP_REFERENCE') or shutil.which('clang++')
# The expected values and symbol names are those of PCC's C++ targets: 64-bit
# long and the Itanium C++ ABI.
REFERENCE_UNAVAILABLE = ('the Windows reference compiler has 32-bit long and the Microsoft C++ ABI'
                         if sys.platform == 'win32' else None if REFERENCE
                         else 'select a development C++17 compiler with PCC_CPP_REFERENCE or PATH')
# Apple's <math.h> leaves INFINITY and NAN to the compiler's <float.h> in C++20. LLVM 20's defines them only without
# __STRICT_ANSI__, so its own library does not compile with the strict option alone.
STANDARD_OPTIONS = ('-U__STRICT_ANSI__',) if sys.platform == 'darwin' else ()

OBSERVER = '''.section __TEXT,__text,regular,pure_instructions
.globl _main
.p2align 2
_main:
  stp x29, x30, [sp, #-32]!
  mov x29, sp
  bl _{symbol}
  str w0, [sp, #16]
  add x1, sp, #16
  mov x2, #4
  mov x0, #1
  bl _write
  ldr w0, [sp, #16]
  ldp x29, x30, [sp], #32
  ret
'''
# No library headers: the observer declares the POSIX write it calls.
REFERENCE_MAIN = '''extern "C" long write(int, const void*, unsigned long);
int cpp_test_entry();
int main() {
  int value = cpp_test_entry();
  write(1, &value, 4);
  return value & 255;
}
'''


@functools.lru_cache(maxsize=None)
def reference_clang_major():
    """__clang_major__ of the reference compiler, or 0 without a Clang."""
    if not REFERENCE:
        return 0
    macros = subprocess.run([REFERENCE, '-dM', '-E', '-x', 'c++', os.devnull],
                            capture_output=True, text=True, timeout=60).stdout
    return next((int(line.split()[2]) for line in macros.splitlines()
                 if line.startswith('#define __clang_major__ ')), 0)


def allocation_support(ir):
    """The driver's allocation functions and unwinder, if the unit's IR declares any."""
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    if not any(line.startswith('declare ') and any(name in line for name in ('@_Zn', '@_Zd', '@__pcc_cxx_', '@__cxa_guard_'))
               for line in ir.splitlines()):
        return []
    units = CEvaluator(target_triple=TARGET)._cxx_allocation_support_units([('unit.cpp', '', None, [])])
    return [unit[1] for unit in units]


# For a program that prints: `recorded()` is one number for all the text that it printed.
RECORDER = '''#undef snprintf
extern "C" int snprintf(char *, unsigned long, const char *, ...);
static char recorded_text[8192];
static int recorded_size;
static int recorded() {
    unsigned total = 0;
    for (int i = 0; i < recorded_size; i++) total = total * 31 + recorded_text[i];
    return total & 0x7fffffff;
}
#define printf(...) (recorded_size += snprintf(recorded_text + recorded_size, sizeof recorded_text - recorded_size, __VA_ARGS__))
'''


def run_owned_cpp(units, tmp_path, monkeypatch):
    """Compile every unit, run the observer, return cpp_test_entry()'s int."""
    from pcc.backend import macho_exec, macho_obj
    from pcc.backend.arm64_asm_driver import assemble_file
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.c.codegen.c_codegen import postprocess_ir_text
    from pcc.frontends.cpp import CppParser
    from tests.cpp.owned_execution import entry_definition, generate_owned_cpp_unit
    from tests.darwin_system_library import lend_system_library
    objects, entry, support = [], None, []
    with monkeypatch.context() as patch:
        lend_system_library(patch)
        patch.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('owned compile/link invoked a tool'))
        for filename, source in units:
            parser = CppParser(target_triple=TARGET)
            ast = parser.parse(source, filename)
            selected = entry_definition(parser.scope.lookup('cpp_test_entry'))
            if selected is not None:
                assert entry is None, 'cpp_test_entry is defined more than once'
                entry = selected
            generator = generate_owned_cpp_unit(ast, source, filename, TARGET)
            ir = postprocess_ir_text(str(generator.module))
            objects.append(emit_owned_object(ir, TARGET))
            support = support or allocation_support(ir)
        objects.extend(emit_owned_object(ir, TARGET) for ir in support)
        assert entry is not None, 'no unit defines int cpp_test_entry()'
        sections, undefined = assemble_file(OBSERVER.format(symbol=entry))
        image = macho_exec.link_executable([*objects, macho_obj.emit_object(sections, undefined=undefined)])
    binary = tmp_path / 'owned-cpp'
    binary.write_bytes(image)
    binary.chmod(0o700)
    run = subprocess.run([str(binary)], capture_output=True, timeout=10)
    assert run.stderr == b'' and len(run.stdout) == 4, run
    value = int.from_bytes(run.stdout, 'little', signed=True)
    assert run.returncode == value & 255, run
    return value


def run_reference_cpp(units, tmp_path, standard='c++17', *, export_executable_symbols=False):
    """The same unchanged units built by the reference compiler."""
    directory = tmp_path / 'reference'
    directory.mkdir()
    paths = []
    for name, text in (*units, ('observer_main.cpp', REFERENCE_MAIN)):
        (directory / name).write_text(text)
        paths.append(str(directory / name))
    # C++14 has sized deallocation. Apple's Clang and Clang with libstdc++ need the option.
    command = [REFERENCE, '-std=' + standard, *STANDARD_OPTIONS, '-w', '-fsized-deallocation', '-o', str(directory / 'reference'), *paths]
    if sys.platform == 'linux':
        # std::atomic<T>::is_lock_free() needs libatomic.
        command.append('-latomic')
        if export_executable_symbols:
            # glibc's backtrace_symbols requires executable symbols in the
            # dynamic symbol table; ordinary ELF executable links omit them.
            command.append('-rdynamic')
    compiled = subprocess.run(command, capture_output=True, timeout=120)
    assert compiled.returncode == 0, compiled.stderr.decode('utf-8', 'replace')
    run = subprocess.run([str(directory / 'reference')], capture_output=True, timeout=10)
    assert len(run.stdout) == 4, run
    return int.from_bytes(run.stdout, 'little', signed=True)


def reference_symbols(source, tmp_path):
    """The symbols that the reference compiler gives this unit."""
    unit, output = tmp_path / 'unit.cpp', tmp_path / 'unit.o'
    unit.write_text(source)
    command = [REFERENCE, '-std=c++17', '-w', '-c', str(unit), '-o', str(output)]
    # Apple's clang keeps the names of an older LLVM release unless it is asked for the current ones. GCC refuses the option.
    if subprocess.run([*command, '-fclang-abi-compat=latest'], capture_output=True, timeout=120).returncode:
        subprocess.run(command, check=True, capture_output=True, timeout=120)
    listing = subprocess.run(['nm', str(output)], check=True, capture_output=True, text=True, timeout=30).stdout
    return {line.split()[-1] for line in listing.splitlines()}


def reference_rejects(units, tmp_path, standard='c++17'):
    """Whether the reference compiler rejects the units (compile-only)."""
    directory = tmp_path / 'reference-reject'
    directory.mkdir()
    for name, text in units:
        (directory / name).write_text(text)
    # ISO rules: extensions such as string-literal to char* are errors.
    run = subprocess.run([REFERENCE, '-std=' + standard, *STANDARD_OPTIONS, '-pedantic-errors', '-fsyntax-only',
                          *[str(directory / name) for name, _ in units]],
                         capture_output=True, timeout=120)
    return run.returncode != 0, run.stderr.decode('utf-8', 'replace')
