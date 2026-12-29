"""`pcc FILE.java -o OUT`: a Java or Scala source program with a main method.

Step 5 of "Command-line entry" in docs/multilanguage-roadmap.md. The first
top-level class must declare `public static void main(String[] args)` (JLS
12.1.4); the startup array is not modeled, so main may not use it. The unit is
compiled by the owned Java source frontend, emitted by the self backend and
linked by pcc's own linker; no javac, JVM, C compiler or external linker runs.
The startup ignores SIGPIPE, as the JVM does, so a closed pipe makes
PrintStream writes fail silently instead of killing the process; it then calls
main and exits 0. System.out.print/println is the owned writer in
pcc/frontends/java/source_lowering.py.

Hosts: arm64 Darwin (Mach-O, libSystem) and x86_64 Linux (static ELF, raw
system calls). `--target wasm64-unknown-unknown` links for WebAssembly on any
host. cli_core imports this module on use; native pcc1 contains it.
"""
import os

from pcc.backend.self_backend_target_match import is_wasm64_triple
from pcc.driver.cli_go_program import DARWIN, LINUX, host_go_target, program_target, write_program

SIGPIPE, SIG_IGN = 13, 1


def _startup(target, symbol):
    if target == DARWIN:
        from pcc.backend import macho_obj
        from pcc.backend.arm64_asm_driver import assemble_file
        sections, undefined = assemble_file(
            ".section __TEXT,__text,regular,pure_instructions\n.globl _main\n.p2align 2\n_main:\n"
            "  stp x29, x30, [sp, #-16]!\n  mov x29, sp\n"
            f"  mov w0, #{SIGPIPE}\n  mov x1, #{SIG_IGN}\n  bl _signal\n"
            "  bl _" + symbol + "\n"
            "  mov w0, #0\n  ldp x29, x30, [sp], #16\n  ret\n")
        return macho_obj.emit_object(sections, undefined=undefined)
    from pcc.backend.x86_64_asm_driver import assemble_file
    # rt_sigaction(SIGPIPE, {SIG_IGN, flags 0, no restorer, empty mask}, NULL, 8):
    # a 32-byte kernel sigaction on the 16-aligned initial stack.
    return assemble_file(
        ".intel_syntax noprefix\n.text\n.globl _start\n_start:\n  sub rsp, 32\n"
        f"  mov qword ptr [rsp], {SIG_IGN}\n  mov qword ptr [rsp+8], 0\n"
        "  mov qword ptr [rsp+16], 0\n  mov qword ptr [rsp+24], 0\n"
        f"  mov rax, 13\n  mov rdi, {SIGPIPE}\n  mov rsi, rsp\n  xor edx, edx\n  mov r10, 8\n  syscall\n"
        "  call " + symbol + "\n  mov rax, 60\n  mov rdi, 0\n  syscall\n")


def link_java_program(compilation, target):
    obj = compilation.emit_object()
    if target == DARWIN:
        from pcc.backend import macho_exec
        return macho_exec.link_executable([obj, _startup(target, compilation.entry_symbol)])
    if is_wasm64_triple(target):
        # Its host sends no signals, so there is no SIGPIPE to ignore.
        from pcc.backend.wasm64_program import link_wasm64_entry
        return link_wasm64_entry(obj, compilation.entry_symbol)
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    return link_static_executable([_startup(target, compilation.entry_symbol), parse_relocatable(obj)],
                                  entry="_start")


def _has_startup_main(source, filename):
    from pcc.frontends.java.source_syntax import SourceParser
    programs = SourceParser(source, filename).parse_unit()
    if not programs:
        return False
    return any(method.token.text == "main" and method.startup_arguments is not None
               for method in programs[0].methods)


def compile_scala_program(path, output, write_error, *, emit_ir=False, target="", dependencies=()):
    """Compile the primary Scala unit and its explicit source dependencies."""
    from pcc.driver.cli_language_entry import is_scala_program
    from pcc.driver.project import parse_dependency_specs
    from pcc.frontends.scala.source import compile_program

    host = host_go_target()
    target = target or host
    try:
        wasm = is_wasm64_triple(target)
        if not emit_ir and not wasm and (target != host or target not in (DARWIN, LINUX)):
            raise ValueError("Scala programs require macOS arm64, Linux x86_64 or a wasm64 target")
        destination = output or os.path.splitext(path)[0] + (".ll" if emit_ir else ".wasm" if wasm else "")
        inputs = [path]
        seen = {os.path.realpath(path)}
        for item in parse_dependency_specs(dependencies):
            if item.sources_from_make or not is_scala_program(item.path) or not os.path.isfile(item.path):
                raise ValueError("Scala dependencies require individual Scala source files")
            canonical = os.path.realpath(item.path)
            if canonical in seen:
                raise ValueError("duplicate Scala input file: " + item.path)
            seen.add(canonical)
            inputs.append(item.path)
        if os.path.realpath(destination) in seen:
            raise ValueError("output would overwrite the source file: " + destination)
        sources = {}
        for name in inputs:
            with open(name, encoding="utf-8") as stream:
                sources[name] = stream.read()
        compilation = compile_program(sources, entry_file=path, target=target)
        if emit_ir:
            image = str(compilation.module).encode("utf-8")
        else:
            if compilation.managed_runtime:
                raise ValueError("Scala program requires a managed startup")
            image = link_java_program(compilation, target)
            if wasm:
                from pcc.backend.wasm64_program import package_wasm64_program
                image = package_wasm64_program(image, destination)
        from pcc.driver.cli_shared_paths import publish_program_output
        publish_program_output(destination, image, executable=not emit_ir and not wasm)
    except (OSError, ValueError, RuntimeError) as error:
        write_error("Error: " + str(error))
        return 1
    return 0


def compile_java_program(path, output, write_error, target=""):
    """Compile PATH to OUTPUT; report through write_error; return the exit status."""
    from pcc.frontends.java import source as java_source
    from pcc.frontends.java.diagnostics import JavaError
    target = program_target(target)
    if not target:
        write_error("Error: Java programs need an arm64 Darwin or x86_64 Linux host for owned linking")
        return 1
    if not os.path.isfile(path):
        write_error("Error: input file not found: " + path)
        return 1
    with open(path, encoding="utf-8") as stream:
        source = stream.read()
    filename = os.path.basename(path)
    try:
        if not _has_startup_main(source, filename):
            write_error("Error: " + filename + ": the first top-level class declares no "
                        "public static void main(String[] args)")
            return 1
        compilation = java_source.compile_source(source, filename=filename, entry="main",
                                                 descriptor="()V", target=target)
        image = link_java_program(compilation, target)
    except JavaError as error:
        write_error("Error: " + str(error))
        return 1
    write_program(path, output, image, target)
    return 0
