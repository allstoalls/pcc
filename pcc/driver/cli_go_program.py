"""Compile an explicit Go file or a package directory to an executable.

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
    is_program_target, link_source_program, link_with_runtime, main_object, managed_objects, program_target,
    publish_program, runtime_archive,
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
    if getattr(module, "requires_go_text_owners", False):
        archive = runtime_archive(target)
        return link_with_runtime([emit_owned_object(str(module), target), main_object(GO_MAIN_SYMBOL, target),
                                  *managed_objects(archive, target)], archive, target)
    if any(name.startswith("pcc_rt_managed_") for name in module.globals):
        raise ValueError("managed Go program requires the owned runtime startup and companion")
    return link_source_program(module, emit_owned_object(str(module), target), GO_MAIN_SYMBOL, target)


def link_managed_go_program(compilation, target, *, archive="", companion=""):
    """Link a program with managed slices, whose storage the owned runtime keeps.

    ARCHIVE and COMPANION name a runtime and its managed object that the
    caller chose; without them the installed or built ones serve.
    """
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.driver.paths import resolve_pcc_dir_from_environment
    from pcc.frontends.go import GO_MAIN_SYMBOL
    from pcc.frontends.go.scalar_slice_group import ManagedGoProgram
    from pcc.runtime.shared_managed_build import admit_managed_runtime_artifacts

    if (type(compilation) is not ManagedGoProgram or compilation.target != target
            or compilation.module.globals.get(GO_MAIN_SYMBOL) is None):
        raise ValueError("no qualified managed Go program for this target")
    archive = archive or runtime_archive(target)
    if companion:
        runtime_dir = os.path.join(resolve_pcc_dir_from_environment(__file__), "runtime")
        archive, _digest, payload = admit_managed_runtime_artifacts(runtime_dir, archive, companion, target)
        storage = [payload]
    else:
        storage = managed_objects(archive, target)
    program = emit_owned_object(str(compilation.module), target)
    return link_with_runtime([program, main_object(GO_MAIN_SYMBOL, target), *storage], archive, target)


def compile_go_program(path, output, write_error, target=""):
    """Compile PATH to OUTPUT; report through write_error; return the exit status."""
    from pcc.frontends.go import GoDiagnostic, UnsupportedGo
    from pcc.frontends.go.module_sources import module_loader, package_sources
    from pcc.frontends.go.packages import compile_packages
    try:
        target = program_target(target, host_go_target())
        if os.path.isdir(path):
            if not output:
                raise ValueError("Go package directory requires -o OUT")
            units = package_sources(path, target)
            destination = os.path.realpath(output)
            if any(destination == os.path.realpath(name) for name, _ in units):
                raise ValueError("output would overwrite a Go source file: " + output)
        else:
            if not os.path.isfile(path):
                raise ValueError("input file not found: " + path)
            with open(path, encoding="utf-8") as stream:
                units = ((os.path.basename(path), stream.read()),)
        try:
            module = compile_packages({"main": units}, main_package="main", target_triple=target,
                                      source_loader=module_loader(path, target))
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
