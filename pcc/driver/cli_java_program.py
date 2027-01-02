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

`--target` selects one of the five program targets of cli_program_link.py on any
host. cli_core imports this module on use; native pcc1 contains it.
"""
import os

from pcc.driver.cli_go_program import host_go_target
from pcc.driver.cli_program_link import (
    DARWIN, LINUX, link_started_program, link_with_runtime, main_object, managed_objects, program_path,
    program_target, publish_program, runtime_archive,
)


def link_java_program(compilation, target):
    if compilation.managed_runtime:
        archive = runtime_archive(target)
        start = main_object(compilation.entry_symbol, target, ignore_broken_pipe=True)
        return link_with_runtime([compilation.emit_object(), start, *managed_objects(archive, target)],
                                 archive, target)
    return link_started_program(compilation.emit_object(), compilation.entry_symbol, target,
                                ignore_broken_pipe=True)


def _has_startup_main(source, filename):
    from pcc.frontends.java.diagnostics import UnsupportedJava
    from pcc.frontends.java.source_syntax import SourceParser
    try:
        programs = SourceParser(source, filename).parse_unit()
    except UnsupportedJava:
        # The grammar of programs with objects; compile_source reports what neither accepts.
        from pcc.frontends.java.source_object_project import parse_object_units
        programs = parse_object_units([(filename, source)])
    if not programs:
        return False
    return any(method.token.text == "main" and method.startup_arguments is not None
               for method in programs[0].methods)


def compile_scala_program(path, output, write_error, *, emit_ir=False, target="", dependencies=()):
    """Compile the primary Scala unit and its explicit source dependencies."""
    from pcc.driver.cli_language_entry import is_scala_program
    from pcc.driver.project import parse_dependency_specs
    from pcc.frontends.scala.source import compile_program

    try:
        target = program_target(target, host_go_target())
        destination = output or (os.path.splitext(path)[0] + ".ll" if emit_ir else program_path(path, "", target))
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
            if not os.path.isfile(name):
                raise ValueError("input file not found: " + name)
            with open(name, encoding="utf-8") as stream:
                sources[name] = stream.read()
        compilation = compile_program(sources, entry_file=path, target=target)
        if emit_ir:
            from pcc.driver.cli_shared_paths import publish_program_output
            publish_program_output(destination, str(compilation.module).encode("utf-8"), executable=False)
        else:
            publish_program(path, destination, link_java_program(compilation, target), target)
    except (OSError, ValueError, RuntimeError) as error:
        write_error("Error: " + str(error))
        return 1
    return 0


def compile_java_program(path, output, write_error, target=""):
    """Compile PATH to OUTPUT; report through write_error; return the exit status."""
    from pcc.frontends.java import source as java_source
    from pcc.frontends.java.diagnostics import JavaError
    if not os.path.isfile(path):
        write_error("Error: input file not found: " + path)
        return 1
    with open(path, encoding="utf-8") as stream:
        source = stream.read()
    filename = os.path.basename(path)
    try:
        target = program_target(target, host_go_target())
        if not _has_startup_main(source, filename):
            write_error("Error: " + filename + ": the first top-level class declares no "
                        "public static void main(String[] args)")
            return 1
        compilation = java_source.compile_source(source, filename=filename, entry="main",
                                                 descriptor="()V", target=target)
        publish_program(path, output, link_java_program(compilation, target), target)
    except (JavaError, OSError, RuntimeError, ValueError) as error:
        write_error("Error: " + str(error))
        return 1
    return 0
