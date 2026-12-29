"""`pcc FILE.go -o OUT`: one Go package main source file to an executable.

Step 3 of "Command-line entry" in docs/multilanguage-roadmap.md. The program
is compiled by the owned Go frontend, emitted by the self backend and linked
by pcc's own linker; no Go toolchain, C compiler or external linker runs.
The startup has no Go semantics: it calls `main.main` and exits 0 (a terminal
panic exits 2 from inside the program, as Go does). Output is Go's
print/println builtins, written to standard error as in Go.

Hosts: arm64 Darwin (Mach-O, libSystem) and x86_64 Linux (static ELF, raw
system calls). `--target wasm64-unknown-unknown` links for WebAssembly on any
host. cli_core imports this module on use; native pcc1 contains it.
"""
import os

from pcc.backend.self_backend_target_match import (
    is_aarch64_darwin_triple, is_wasm64_triple, is_x86_64_linux_triple,
)

DARWIN = "arm64-apple-darwin"
LINUX = "x86_64-unknown-linux-gnu"


def host_go_target():
    """The owned Go program target for this host, or "" when none exists."""
    import platform
    import sys
    machine = platform.machine().lower()
    if sys.platform == "darwin" and machine in ("arm64", "aarch64"):
        return DARWIN
    if sys.platform.startswith("linux") and machine in ("x86_64", "amd64"):
        return LINUX
    return ""


def program_target(requested):
    """The requested wasm64 target, else this host's own."""
    return requested if requested and is_wasm64_triple(requested) else host_go_target()


def write_program(path, output, image, target):
    """Write the executable of the source PATH under OUTPUT or its default name."""
    if is_wasm64_triple(target):
        from pcc.backend.wasm64_program import package_wasm64_program
        output = output or os.path.splitext(path)[0] + ".wasm"
        image = package_wasm64_program(image, output)
    destination = output or os.path.splitext(path)[0]
    with open(destination, "wb") as stream:
        stream.write(image)
    if not is_wasm64_triple(target):
        os.chmod(destination, 0o755)


def _startup(target, symbol):
    if is_aarch64_darwin_triple(target):
        from pcc.backend import macho_obj
        from pcc.backend.arm64_asm_driver import assemble_file
        sections, undefined = assemble_file(
            ".section __TEXT,__text,regular,pure_instructions\n.globl _main\n.p2align 2\n_main:\n"
            "  stp x29, x30, [sp, #-16]!\n  mov x29, sp\n  bl _" + symbol + "\n"
            "  mov w0, #0\n  ldp x29, x30, [sp], #16\n  ret\n")
        return macho_obj.emit_object(sections, undefined=undefined)
    from pcc.backend.x86_64_asm_driver import assemble_file
    # _start has no return address: rsp is 16-aligned, so keep it aligned.
    return assemble_file(".intel_syntax noprefix\n.text\n.globl _start\n_start:\n  sub rsp, 16\n"
                         "  call " + symbol + "\n  mov rax, 60\n  mov rdi, 0\n  syscall\n")


def link_go_program(module, target):
    """Link a compiled package main module into executable bytes."""
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.go import GO_MAIN_SYMBOL
    if module.globals.get(GO_MAIN_SYMBOL) is None:
        raise ValueError("package main declares no func main")
    if any(name.startswith("pcc_rt_managed_") for name in module.globals):
        raise ValueError("managed Go program requires the owned runtime startup and companion")
    obj = emit_owned_object(str(module), target)
    if is_aarch64_darwin_triple(target):
        from pcc.backend import macho_exec
        return macho_exec.link_executable([obj, _startup(target, GO_MAIN_SYMBOL)])
    if is_x86_64_linux_triple(target):
        from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
        return link_static_executable([_startup(target, GO_MAIN_SYMBOL), parse_relocatable(obj)], entry="_start")
    if is_wasm64_triple(target):
        from pcc.backend.wasm64_program import link_wasm64_entry
        return link_wasm64_entry(obj, GO_MAIN_SYMBOL)
    raise ValueError("no owned Go program link for " + target)


def _managed_main_adapter(symbol):
    """Ordinary owned runtime calls this C ABI main after TLS/init setup."""
    return (".intel_syntax noprefix\n.text\n.globl main\n.type main, @function\n"
            "main:\n  push rbp\n  mov rbp, rsp\n  call " + symbol +
            "\n  xor eax, eax\n  pop rbp\n  ret\n.size main, .-main\n")


def link_managed_go_program(compilation, target, *, archive, companion):
    """Real Linux runtime _start -> C ABI main -> ordinary Go main."""
    import tempfile
    from pcc.frontends.go import GO_MAIN_SYMBOL
    from pcc.frontends.go.scalar_slice_group import ManagedGoProgram
    from pcc.runtime.shared_managed_build import admit_managed_runtime_artifacts
    from pcc.driver.paths import resolve_pcc_dir_from_environment
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.owned_elf_link import link_inputs

    if (type(compilation) is not ManagedGoProgram or target != LINUX
            or compilation.target != target
            or compilation.module.globals.get(GO_MAIN_SYMBOL) is None):
        raise ValueError("no qualified managed Go program for this target")
    if not archive or not companion:
        raise ValueError("managed Go requires explicit PCC_RUNTIME_ARCHIVE and PCC_GO_MANAGED_OBJECT")
    runtime_dir = os.path.join(resolve_pcc_dir_from_environment(__file__), "runtime")
    admitted, digest, payload = admit_managed_runtime_artifacts(
        runtime_dir, archive, companion, target)
    with tempfile.TemporaryDirectory(prefix="pcc-go-managed-") as working:
        program = os.path.join(working, "go-program.o")
        managed = os.path.join(working, "py_shared_managed.o")
        adapter = os.path.join(working, "main.s")
        output = os.path.join(working, "program")
        with open(program, "wb") as stream:
            stream.write(emit_owned_object(str(compilation.module), target))
        with open(managed, "wb") as stream:
            stream.write(payload)
        with open(adapter, "w", encoding="utf-8") as stream:
            stream.write(_managed_main_adapter(GO_MAIN_SYMBOL))
        # No generated _start and no host linker: the ordinary archive
        # provides its actual TLS/env/initializers/carrier/exit owner.
        link_inputs(target=target, output=output, entry="_start",
                    assembly=[adapter], objects=[program, managed], archives=[admitted],
                    expected_archive_identity=(admitted, digest))
        with open(output, "rb") as stream:
            return stream.read()


def compile_go_program(path, output, write_error, target=""):
    """Compile PATH to OUTPUT; report through write_error; return the exit status."""
    from pcc.frontends.go import GoDiagnostic, UnsupportedGo, compile_go_sources
    target = program_target(target)
    if not target:
        write_error("Error: Go programs need an arm64 Darwin or x86_64 Linux host for owned linking")
        return 1
    if not os.path.isfile(path):
        write_error("Error: input file not found: " + path)
        return 1
    with open(path, encoding="utf-8") as stream:
        source = stream.read()
    try:
        units = ((os.path.basename(path), source),)
        try:
            module = compile_go_sources(units, target_triple=target)
        except UnsupportedGo as ordinary_error:
            if ordinary_error.code != "go.unsupported.slice-storage":
                raise
            from pcc.frontends.go.scalar_slice_group import compile_ordinary_managed_go_program
            try:
                compilation = compile_ordinary_managed_go_program(units, target_triple=target)
            except UnsupportedGo:
                raise ordinary_error
            image = link_managed_go_program(compilation, target,
                    archive=os.environ.get("PCC_RUNTIME_ARCHIVE", ""),
                    companion=os.environ.get("PCC_GO_MANAGED_OBJECT", ""))
        else:
            image = link_go_program(module, target)
    except (GoDiagnostic, UnsupportedGo, ValueError) as error:
        write_error("Error: " + str(error))
        return 1
    write_program(path, output, image, target)
    return 0
