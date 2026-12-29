"""`pcc FILE.go -o OUT`: one Go package main source file to an executable.

Step 3 of "Command-line entry" in docs/multilanguage-roadmap.md. The program
is compiled by the owned Go frontend, emitted by the self backend and linked
by pcc's own linker; no Go toolchain, C compiler or external linker runs.
The startup has no Go semantics: it calls `main.main` and exits 0 (a terminal
panic exits 2 from inside the program, as Go does). Output is Go's
print/println builtins, written to standard error as in Go.

`--target` selects one of the five program targets of cli_program_link.py on any
host. cli_core imports this module on use; native pcc1 contains it.
"""
import os

from pcc.driver.cli_program_link import (
    LINUX, is_program_target, link_started_program, program_target, publish_program,
)


def host_go_target():
    """The owned Go program target for this host, or "" when none exists."""
    from pcc.frontends.python.pipeline_targets import host_target_triple

    host = host_target_triple()
    return host if is_program_target(host) else ""


def link_go_program(module, target):
    """Link a compiled package main module into executable bytes."""
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.go import GO_MAIN_SYMBOL
    if module.globals.get(GO_MAIN_SYMBOL) is None:
        raise ValueError("package main declares no func main")
    if any(name.startswith("pcc_rt_managed_") for name in module.globals):
        raise ValueError("managed Go program requires the owned runtime startup and companion")
    return link_started_program(emit_owned_object(str(module), target), GO_MAIN_SYMBOL, target)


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
    if not os.path.isfile(path):
        write_error("Error: input file not found: " + path)
        return 1
    with open(path, encoding="utf-8") as stream:
        source = stream.read()
    try:
        target = program_target(target, host_go_target())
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
        publish_program(path, output, image, target)
    except (GoDiagnostic, UnsupportedGo, OSError, RuntimeError, ValueError) as error:
        write_error("Error: " + str(error))
        return 1
    return 0
