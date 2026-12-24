"""Owned Java source entrypoints: parse -> source sema -> direct public IR.

This is the Java production direction. The separate class-file frontend is a
compatibility experiment, never an intermediate format or fallback here.
"""
from collections.abc import Mapping

from .artifact import JavaCompilation
from .diagnostics import JavaError, UnsupportedJava
from .source_lowering import SourceLowerer
from .source_native_arrays import MANAGED_TARGET
from .source_object_lowering import ObjectLowerer
from .source_object_project import parse_object_units
from .source_object_sema import analyze_object_project
from .source_project import SourceProject
from .source_syntax import SourceParser


def _admit_target(target):
    from pcc.backend.self_backend_target_match import (
        is_aarch64_darwin_triple,
        is_aarch64_linux_triple,
        is_x86_64_linux_triple,
    )
    if type(target) is str:
        parts = target.lower().split("-")
        if is_aarch64_darwin_triple(target) and len(parts) == 3:
            return
        if (is_x86_64_linux_triple(target) or is_aarch64_linux_triple(target)) and (
                len(parts) != 4 or parts[3] in ("gnu", "musl")):
            return
    raise UnsupportedJava(f"unsupported Java source target/ABI {target!r}; require an owned LP64 Linux or arm64 Darwin target", code="java.unsupported.target-abi")


def _find_entry(program, entry, descriptor):
    return any(method.token.text == entry and method.descriptor == descriptor and "static" in method.modifiers
               for method in program.methods)


def _compile_static(units, entry_class, entry, descriptor, target, parsed):
    """The runtime-free static domain, which proves that nothing can throw."""
    # A unit contributes each of its top-level classes, possibly none.
    programs = [program for name, text in units for program in SourceParser(text, name).parse_unit()]
    if not programs and entry_class is None:
        raise JavaError("source unit declares no class")
    parsed.append("static")
    project = SourceProject(programs).analyze()
    entry_class = entry_class or programs[0].name
    program = project.canonical_classes.get(entry_class)
    if program is None:
        raise JavaError("source entry class not found: " + entry_class.replace("/", "."))
    if not _find_entry(program, entry, descriptor):
        raise JavaError(f"source entry method not found: {entry}{descriptor}")
    return SourceLowerer(program, target, project.programs).lower((entry, descriptor))


def _compile_objects(units, entry_class, entry, descriptor, target, parsed, assertions):
    """The managed object domain: classes, references, dispatch, exceptions.

    None when the entry is absent: the static domain exports a startup main
    under a descriptor of its own, which this domain does not have.
    """
    programs = parse_object_units(units)
    parsed.append("object")
    project = analyze_object_project(programs)
    program = project.canonical_classes.get(entry_class or (programs[0].name if programs else ""))
    if program is None or not _find_entry(program, entry, descriptor):
        return None
    return ObjectLowerer(program, project, target, assertions).lower((entry, descriptor))


def _position(error, units):
    """(unit, line, column) of a diagnostic in the supplied sources."""
    for index, (name, _) in enumerate(units):
        if str(error).startswith(name + ":"):
            line, column = str(error)[len(name) + 1:].split(":", 2)[:2]
            if line.isdigit() and column.isdigit():
                return index, int(line), int(column)
    return -1, 0, 0


def _compile_units(units, entry_class, entry, descriptor, target, assertions):
    """Try the static domain, then the object domain for the static one's gaps.

    An invalid program is never retried. The object domain reports a program
    that neither accepts once it has parsed every unit; before that, the
    parser that read further reports it.
    """
    parsed = []
    try:
        return _compile_static(units, entry_class, entry, descriptor, target, parsed)
    except UnsupportedJava as error:
        gap = error
    if target != MANAGED_TARGET:
        raise gap
    try:
        compilation = _compile_objects(units, entry_class, entry, descriptor, target, parsed, assertions)
    except JavaError as error:
        if "object" in parsed or "static" not in parsed and _position(error, units) > _position(gap, units):
            raise
        raise gap
    if compilation is None:
        raise gap
    return compilation


def compile_source(source: str, *, filename: str = "<java>", entry: str = "run",
                   descriptor: str = "()I", target: str = "x86_64-unknown-linux-gnu",
                   assertions: bool = False) -> JavaCompilation:
    """Compile one original Java unit, without javac or bytecode.

    Its first top-level class owns the entry.

    All source methods are checked and emitted, including uncalled methods.
    The selected export is not Java main(String[]) startup. Objects, arrays
    and exceptions need the shared managed runtime at link time. ASSERTIONS
    enables every assert statement, as `java -ea` does; the default matches
    `java`, which evaluates none.
    """
    try:
        _admit_target(target)
        return _compile_units([(filename, source)], None, entry, descriptor, target, assertions)
    except RecursionError as error:
        raise UnsupportedJava("Java source exceeds the bounded parser/analysis nesting limit", code="java.unsupported.nesting-limit") from error


def compile_sources(sources: Mapping[str, str], *, entry_class: str, entry: str = "run",
                    descriptor: str = "()I", target: str = "x86_64-unknown-linux-gnu",
                    assertions: bool = False) -> JavaCompilation:
    """Compile a closed source project, retaining every supplied class/method.

    Keys are diagnostic source names, never filesystem paths to open. Values
    are original source text. The entry class uses its Java qualified name.
    Imports resolve to supplied classes or to the owned java.* definitions;
    no other dependency is synthesized, downloaded, ignored or read from JARs.
    ASSERTIONS is as for compile_source.
    Limits: 256 source units, 1 MiB each and 8 MiB aggregate source text.
    """
    try:
        _admit_target(target)
        if not isinstance(sources, Mapping) or not sources or len(sources) > 256:
            raise JavaError("source project requires between 1 and 256 supplied units")
        if not isinstance(entry_class, str):
            raise JavaError("source entry class must be a qualified name")
        if any(not isinstance(name, str) or not isinstance(text, str) for name, text in sources.items()):
            raise JavaError("source project names and contents must be text")
        if sum(len(text) for text in sources.values()) > 8_388_608:
            raise UnsupportedJava("source project exceeds the 8 MiB aggregate input limit", code="java.unsupported.project-size-limit")
        units = [(name, sources[name]) for name in sorted(sources)]
        return _compile_units(units, entry_class.replace(".", "/"), entry, descriptor, target, assertions)
    except RecursionError as error:
        raise UnsupportedJava("Java source exceeds the bounded parser/analysis nesting limit", code="java.unsupported.nesting-limit") from error
