"""The runtime-free static domain of the Java frontend, observed on its own.

``compile_source`` and ``compile_sources`` hand a program that the static
domain cannot compile to the managed object domain. These two forms withhold
the object domain, so a test sees the static domain's own diagnostic. They
also check the other half: when the object domain accepts the same program,
it must be one that test_source_object_domain.py or
test_source_object_projects.py runs against recorded JVM behaviour. A program
that a test feeds here therefore never compiles without being executed.
"""
from contextlib import contextmanager
import functools
import hashlib
import json
from pathlib import Path

import pytest

from pcc.frontends.java import JavaError, UnsupportedJava, compile_source, compile_sources, source
from pcc.frontends.java.source_lowering import SourceLowerer
from pcc.frontends.java.source_object_lowering import ObjectLowerer

PROGRAMS = Path(__file__).with_name("object_domain_programs.json")
LOWERER = {name: getattr(SourceLowerer, name) for name in ("__init__", "lower")}


def origin(texts):
    """Identity of a program: its unmodified source texts, in any order."""
    return hashlib.sha256("\0".join(sorted(texts)).encode("utf-8")).hexdigest()[:16]


@functools.lru_cache(maxsize=None)
def executed_origins():
    from tests.java.project_programs import PROJECTS
    rows = json.loads(PROGRAMS.read_text(encoding="utf-8"))
    return {row["origin"] for row in rows} | {origin(project().values()) for project in PROJECTS}


@contextmanager
def object_domain(replacement):
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(source, "_compile_objects", replacement)
        yield


def withheld(*arguments):
    raise JavaError("the object domain is withheld")


def observe(compile_program, texts):
    accepted, compile_objects = [], source._compile_objects

    def record(*arguments):
        with pytest.MonkeyPatch.context() as patch:
            # A test may forbid the static lowering, which this one inherits.
            for name, member in LOWERER.items():
                patch.setattr(SourceLowerer, name, member)
            patch.setattr(ObjectLowerer, "lower", lambda *_: accepted.append(True))
            compile_objects(*arguments)

    with object_domain(withheld):
        try:
            return compile_program()
        except UnsupportedJava as error:
            gap = error
    with object_domain(record):
        try:
            compile_program()
        except JavaError:
            pass
    assert not accepted or origin(texts) in executed_origins(), "accepted program is not executed by any test"
    raise gap


def static_source(text, **options):
    return observe(lambda: compile_source(text, **options), [text])


def static_sources(units, **options):
    return observe(lambda: compile_sources(units, **options), units.values())
