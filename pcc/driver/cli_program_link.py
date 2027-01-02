"""The targets of source-language programs, and the links that start them.

Go, Rust, Java, Scala and the functional languages compile for the same five
targets and share these links. A program that needs no runtime gets a small
startup on Linux, macOS and wasm64. Windows has no stable system-call ABI, so
such a program links the owned runtime there, whose start calls `main`.
"""
import os

from pcc.backend.self_backend_target_match import (
    is_aarch64_darwin_triple, is_aarch64_linux_triple, is_wasm64_triple, is_x86_64_linux_triple,
    is_x86_64_windows_triple,
)

DARWIN = "arm64-apple-darwin"
LINUX = "x86_64-unknown-linux-gnu"
LINUX_ARM64 = "aarch64-unknown-linux-gnu"
WINDOWS = "x86_64-pc-windows-msvc"
WASM64 = "wasm64-unknown-unknown"
PROGRAM_TARGETS = (DARWIN, LINUX, LINUX_ARM64, WINDOWS, WASM64)
SIGPIPE, SIG_IGN = 13, 1


def is_program_target(target):
    """Whether pcc can link a program for this triple."""
    return (is_aarch64_darwin_triple(target) or is_x86_64_linux_triple(target) or is_aarch64_linux_triple(target)
            or is_x86_64_windows_triple(target) or is_wasm64_triple(target))


def program_target(requested, host):
    """The requested target, else HOST; an error for a target without programs."""
    target = requested or host
    if not target or not is_program_target(target):
        raise ValueError("no program target " + (target or "for this host") + "; choose one of "
                         + ", ".join(PROGRAM_TARGETS))
    return target


def program_path(source, output, target):
    """OUTPUT, or the default name of the program of a source file."""
    if output:
        return output
    suffix = ".wasm" if is_wasm64_triple(target) else ".exe" if is_x86_64_windows_triple(target) else ""
    return os.path.splitext(source)[0] + suffix


def publish_program(source, output, image, target):
    """Write the executable of SOURCE to OUTPUT or its default name."""
    from pcc.driver.cli_shared_paths import publish_program_output

    destination = program_path(source, output, target)
    if os.path.realpath(destination) == os.path.realpath(source):
        raise ValueError("output would overwrite the source file: " + source)
    wasm = is_wasm64_triple(target)
    if wasm:
        from pcc.backend.wasm64_program import package_wasm64_program

        image = package_wasm64_program(image, destination)
    publish_program_output(destination, image, executable=not wasm)


def runtime_archive(target):
    """The owned runtime of a target, built on first use."""
    from pcc.driver.paths import resolve_pcc_dir_from_environment
    from pcc.frontends.python.owned_runtime_build import ensure_target_runtime
    from pcc.frontends.python.pipeline import _runtime_archive_wheel_stamp_matches
    from pcc.frontends.python.pipeline_runtime_archive import runtime_build_mode
    from pcc.frontends.python.pipeline_targets import host_target_triple

    if runtime_build_mode() != "owned":
        raise ValueError("programs of this language require the owned runtime")
    directory = os.path.join(resolve_pcc_dir_from_environment(__file__), "runtime")
    return ensure_target_runtime(
        directory, target, packaged_archive=os.path.join(directory, "libpy_runtime_pcc_py.a"),
        wheel_matches=_runtime_archive_wheel_stamp_matches if target == host_target_triple() else None,
    )


def managed_objects(archive, target):
    """The objects of the shared managed runtime: storage of Java and Scala objects, arrays and Go slices."""
    from pcc.driver.paths import resolve_pcc_dir_from_environment
    from pcc.runtime.shared_managed_build import managed_runtime_inputs

    directory = os.path.join(resolve_pcc_dir_from_environment(__file__), "runtime")
    _archive, _digest, companion = managed_runtime_inputs(directory, archive, target)
    return [companion]


def main_object(symbol, target, *, ignore_broken_pipe=False):
    """An object whose C `main` calls the program's `void SYMBOL()` and returns 0."""
    from pcc.backend.owned_object_emit import emit_owned_object

    ignore = ""
    if ignore_broken_pipe and not is_x86_64_windows_triple(target) and not is_wasm64_triple(target):
        ignore = f"  %previous = call ptr @signal(i32 {SIGPIPE}, ptr inttoptr (i64 {SIG_IGN} to ptr))\n"
    return emit_owned_object(
        'target triple = "' + target + '"\ndeclare ptr @signal(i32, ptr)\ndeclare void @' + symbol + "()\n"
        "define i32 @main(i32 %argc, ptr %argv, ptr %envp) {\n" + ignore + "  call void @" + symbol
        + "()\n  ret i32 0\n}\n", target)


def link_with_runtime(objects, archive, target):
    """An executable of objects, one of which defines `main`, and the runtime, which starts it."""
    if is_wasm64_triple(target):
        from pcc.backend.wasm64_program import link_wasm64_program

        return link_wasm64_program([("program" + str(index), data) for index, data in enumerate(objects)], archive)
    if is_aarch64_darwin_triple(target):
        from pcc.backend.macho_exec import link_executable

        with open(archive, "rb") as stream:
            runtime = stream.read()
        return link_executable(objects, archives=[runtime], entry="_main")
    from pcc.tools.work_directory import work_directory

    with work_directory("pcc-program-") as directory:
        sources = [os.path.join(directory, "program" + str(index) + ".o") for index in range(len(objects))]
        output = os.path.join(directory, "program")
        for path, data in zip(sources, objects):
            with open(path, "wb") as stream:
                stream.write(data)
        if is_x86_64_windows_triple(target):
            from pcc.backend.owned_pe_link import link_inputs as link_pe

            link_pe(output=output, objects=sources, archives=[archive])
        else:
            from pcc.backend.owned_elf_link import link_inputs as link_elf

            link_elf(target=target, output=output, objects=sources, archives=[archive], entry="_start")
        with open(output, "rb") as stream:
            return stream.read()


def _darwin_start(symbol, ignore_broken_pipe):
    ignore = f"  mov w0, #{SIGPIPE}\n  mov x1, #{SIG_IGN}\n  bl _signal\n" if ignore_broken_pipe else ""
    return (".section __TEXT,__text,regular,pure_instructions\n.globl _main\n.p2align 2\n_main:\n"
            "  stp x29, x30, [sp, #-16]!\n  mov x29, sp\n" + ignore + "  bl _" + symbol + "\n"
            "  mov w0, #0\n  ldp x29, x30, [sp], #16\n  ret\n")


def _linux_start(symbol, ignore_broken_pipe, arm64):
    """Call SYMBOL on the kernel's 16-aligned initial stack, then exit 0.

    rt_sigaction(SIGPIPE, {SIG_IGN, flags 0, no restorer, empty mask}, NULL, 8)
    takes a 32-byte kernel sigaction on either machine.
    """
    if arm64:
        ignore = ("  sub sp, sp, #32\n" f"  mov x9, #{SIG_IGN}\n" "  str x9, [sp]\n  str xzr, [sp, #8]\n"
                  "  str xzr, [sp, #16]\n  str xzr, [sp, #24]\n" f"  mov x0, #{SIGPIPE}\n"
                  "  mov x1, sp\n  mov x2, #0\n  mov x3, #8\n  mov x8, #134\n  svc #0\n") if ignore_broken_pipe else ""
        return (".text\n.globl _start\n_start:\n" + ignore + "  bl " + symbol
                + "\n  mov x0, #0\n  mov x8, #94\n  svc #0\n")
    ignore = (f"  mov qword ptr [rsp], {SIG_IGN}\n" "  mov qword ptr [rsp+8], 0\n"
              "  mov qword ptr [rsp+16], 0\n  mov qword ptr [rsp+24], 0\n"
              f"  mov rax, 13\n  mov rdi, {SIGPIPE}\n"
              "  mov rsi, rsp\n  mov rdx, 0\n  mov r10, 8\n  syscall\n") if ignore_broken_pipe else ""
    return (".intel_syntax noprefix\n.text\n.globl _start\n_start:\n  sub rsp, 32\n" + ignore
            + "  call " + symbol + "\n  mov rax, 60\n  mov rdi, 0\n  syscall\n")


def link_source_program(module, program, symbol, target):
    """Use the archive only for a source program with bound runtime calls."""
    if getattr(module, "requires_stdlib_runtime", False):
        return link_with_runtime([program, main_object(symbol, target)], runtime_archive(target), target)
    return link_started_program(program, symbol, target)


def link_started_program(program, symbol, target, *, ignore_broken_pipe=False):
    """An executable that calls the object's `void SYMBOL()` and exits 0.

    `ignore_broken_pipe` makes a write to a closed pipe fail instead of ending
    the process. Windows and wasm64 have no such signal.
    """
    if is_wasm64_triple(target):
        from pcc.backend.wasm64_program import link_wasm64_entry

        return link_wasm64_entry(program, symbol)
    if is_aarch64_darwin_triple(target):
        from pcc.backend import macho_exec, macho_obj
        from pcc.backend.arm64_asm_driver import assemble_file

        sections, undefined = assemble_file(_darwin_start(symbol, ignore_broken_pipe))
        return macho_exec.link_executable([program, macho_obj.emit_object(sections, undefined=undefined)])
    if is_x86_64_windows_triple(target):
        return link_with_runtime([program, main_object(symbol, target)], runtime_archive(target), target)
    from pcc.tools.work_directory import work_directory

    from pcc.backend.owned_elf_link import link_inputs as link_elf

    with work_directory("pcc-program-") as directory:
        source = os.path.join(directory, "program.o")
        start = os.path.join(directory, "start.s")
        output = os.path.join(directory, "program")
        with open(source, "wb") as stream:
            stream.write(program)
        with open(start, "w", encoding="utf-8") as stream:
            stream.write(_linux_start(symbol, ignore_broken_pipe, is_aarch64_linux_triple(target)))
        link_elf(target=target, output=output, objects=[source], assembly=[start], entry="_start")
        with open(output, "rb") as stream:
            return stream.read()
