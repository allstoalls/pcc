"""The owned java.* library is Java source of the object domain itself.

A program pulls in only the bodies it can reach, so these tests check and
compile all of them: a user program never meets a defect of a library body.
"""
import pytest

from pcc.frontends.java.object_library import INTRINSICS, LIBRARY
from pcc.frontends.java.source_object_lowering import ObjectLowerer
from pcc.frontends.java.source_object_project import method_key, parse_object_units
from pcc.frontends.java.source_object_sema import analyze_object_project
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner

LINUX = "x86_64-unknown-linux-gnu"


def nested(program):
    yield program
    for member in program.member_classes:
        yield from nested(member)


@pytest.fixture(scope="module")
def library():
    project = analyze_object_project(parse_object_units([("T.java", "class T{static int run(){return 42;}}")]))
    programs = [program for name in sorted(LIBRARY) for program in nested(project.program_of(name))]
    for program in programs:
        project.analysis.check_program(program)
    return project, programs


def test_every_owned_library_body_is_valid_java_of_the_domain(library):
    project, programs = library
    natives = {method_key(method) for program in programs for method in program.methods if "native" in method.modifiers}
    assert INTRINSICS <= natives
    # Other natives only declare a member, so that a call resolves to it as in
    # Java (JLS 15.12) and is reported as a gap. No checked body calls one.
    assert ("java/lang/Object", "getClass", "()Ljava/lang/Class;") in natives - INTRINSICS


def test_every_owned_library_body_compiles(library, monkeypatch):
    project, programs = library
    forbid_bytecode_or_external_owner(monkeypatch)
    entry = project.canonical_classes["T"]
    monkeypatch.setattr(project, "user_programs", [entry, *programs])
    compilation = ObjectLowerer(entry, project, LINUX).lower(("run", "()I"))
    bodies = {method_key(method) for program in programs for method in (*program.methods, *program.constructors)
              if method.body is not None}
    assert len(bodies) > 500 and bodies <= set(compilation.emitted_class_methods)
    assert compilation.managed_runtime and compilation.emit_object().startswith(b"\x7fELF")
