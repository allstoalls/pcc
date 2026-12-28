"""Scala 2.13 source -> shared source analysis -> public PCC IR."""
from collections.abc import Mapping

from pcc.frontends.java.diagnostics import JavaError
from pcc.frontends.java.source import _admit_target
from pcc.frontends.java.source_lowering import SourceLowerer
from pcc.frontends.java.source_object_lowering import ObjectLowerer
from pcc.frontends.java.source_object_project import ObjectProject
from pcc.frontends.java.source_object_sema import ProjectAnalysis
from pcc.frontends.java.source_project import SourceProject

from .lexer import ScalaError, fail
from .model import check_managed_project, needs_managed_model, template_model
from .syntax import parse_source


def _units(sources):
    if not isinstance(sources, Mapping) or not 1 <= len(sources) <= 256:
        raise ScalaError("Scala source project requires between 1 and 256 supplied units")
    if any(not isinstance(name, str) or not isinstance(text, str) for name, text in sources.items()):
        raise ScalaError("Scala source names and contents must be text")
    if sum(len(text) for text in sources.values()) > 8_388_608:
        raise ScalaError("Scala project exceeds the 8 MiB input limit", code="scala.unsupported.project-size")
    return [template for name in sorted(sources)
            for template in parse_source(sources[name], filename=name)]


def _entry(templates, entry_class, entry):
    candidates = [t for t in templates if t.kind == "object" and (entry_class is None or t.name == entry_class)
                  and any(method.token.text == entry for method in t.methods)]
    if not candidates:
        if entry == "main":
            raise ScalaError("Scala source declares no object with def main(args: Array[String]): Unit")
        raise ScalaError("Scala entry method not found: " + entry)
    if len(candidates) > 1:
        raise ScalaError("ambiguous Scala entry object for " + entry)
    return candidates[0].name.replace(".", "/")


class _ScopedAccess:
    """SLS 5.2 qualified private includes nested packages, unlike Java package access."""

    def __init__(self, programs, scopes):
        self.scopes = scopes
        super().__init__(programs)

    def require_class_access(self, caller, target, token, *, import_context=False):
        scope = self.scopes.get(target.name)
        if scope is not None and caller.package != scope and not caller.package.startswith(scope + "/"):
            fail(token, target.name.replace("/", ".") + " is private to package " + scope.replace("/", "."))
        super().require_class_access(caller, target, token, import_context=import_context)


class _ScalaObjects(_ScopedAccess, ObjectProject):
    def analyze(self):
        self.analysis = ProjectAnalysis(self)
        for program in self.user_programs:
            self.analysis.check_program(program)
        check_managed_project(self)
        return self


class _ScalaStatics(_ScopedAccess, SourceProject):
    pass


def _analyze(templates):
    declarations = {template.name: template for template in templates}
    managed = any(needs_managed_model(t) for t in templates)
    programs = [template_model(t, declarations, managed) for t in templates]
    scopes = {t.name.replace(".", "/"): t.visibility.replace(".", "/")
              for t in templates if t.visibility is not None}
    project = _ScalaObjects if managed else _ScalaStatics
    return project(programs, scopes).analyze(), managed


def _diagnostic(error):
    code = error.code.replace("java.unsupported.", "scala.unsupported.") if error.code else None
    return ScalaError(str(error), code=code)


def analyze_sources(sources):
    """Type-check a closed set of library units without inventing an entry point."""
    try:
        return _analyze(_units(sources))[0]
    except JavaError as error:
        raise _diagnostic(error) from error
    except RecursionError as error:
        raise ScalaError("Scala analysis nesting limit exceeded", code="scala.unsupported.nesting-limit") from error


def _compile(sources, entry_class, entry, descriptor, target, entry_file=None):
    try:
        _admit_target(target)
        templates = _units(sources)
        entries = templates
        if entry_file is not None:
            entries = [t for t in templates if t.token.filename == entry_file]
        owner = _entry(entries, entry_class, entry)
        project, managed = _analyze(templates)
        program = project.canonical_classes[owner]
        if not any(method.token.text == entry and method.descriptor == descriptor
                   and "public" in method.modifiers for method in program.methods):
            raise ScalaError(f"public Scala entry method not found: {entry}{descriptor}")
        if managed:
            return ObjectLowerer(program, project, target, False).lower((entry, descriptor))
        return SourceLowerer(program, target, project.programs).lower((entry, descriptor))
    except JavaError as error:
        raise _diagnostic(error) from error
    except RecursionError as error:
        raise ScalaError("Scala analysis nesting limit exceeded", code="scala.unsupported.nesting-limit") from error


def compile_source(source, *, filename="<scala>", entry="main", descriptor="()V",
                   target="x86_64-unknown-linux-gnu"):
    """Compile the unique entry object and all sibling declarations in a Scala source unit."""
    return _compile({filename: source}, None, entry, descriptor, target)


def compile_program(sources, *, entry_file, target):
    """Check every provided unit and select the program's main in the primary file."""
    if not isinstance(entry_file, str) or entry_file not in sources:
        raise ScalaError("Scala program requires a supplied entry file")
    return _compile(sources, None, "main", "()V", target, entry_file)


def compile_sources(sources, *, entry_class, entry="main", descriptor="()V",
                    target="x86_64-unknown-linux-gnu"):
    """Compile a closed source set with an explicitly selected qualified object name."""
    if not isinstance(entry_class, str):
        raise ScalaError("Scala entry class must be a qualified name")
    return _compile(sources, entry_class, entry, descriptor, target)
