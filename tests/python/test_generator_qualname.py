"""A generator carries its function's name, as in CPython 3.15.

gen.__qualname__ is the generator function's qualified name (a method's
Class.method, a nested def's outer.<locals>.inner), gen.__name__ is its
last dotted part, and repr(gen) shows the qualified name. pcc's generator
object once kept no name, so both attributes were missing and the repr read
"<generator object at 0x...>". The program must print CPython 3.15's
output.
"""

import os
import subprocess

import pytest

from pcc.frontends.python.pipeline import compile_python


_PROGRAM = '''def top():
    yield 1


def outer():
    def inner():
        yield 2
    return inner()


class Box:
    def items(self):
        yield 3

    @staticmethod
    def fixed():
        yield 4

    def nested(self):
        def walk():
            yield 7
        return walk()


def factory():
    class Local:
        def run(self):
            yield 5
    return Local().run()


for g in (top(), outer(), Box().items(), Box.fixed(), Box().nested(), factory()):
    print(g.__name__, g.__qualname__, repr(g).split(" at 0x")[0], repr(g).endswith(">"), next(g))
'''

_EXPECTED = """top top <generator object top True 1
inner outer.<locals>.inner <generator object outer.<locals>.inner True 2
items Box.items <generator object Box.items True 3
fixed Box.fixed <generator object Box.fixed True 4
walk Box.nested.<locals>.walk <generator object Box.nested.<locals>.walk True 7
run factory.<locals>.Local.run <generator object factory.<locals>.Local.run True 5
"""


@pytest.fixture(scope="module")
def generator_names_program(tmp_path_factory):
    work = tmp_path_factory.mktemp("generator_names")
    path = work / "generator_names.py"
    path.write_text(_PROGRAM, encoding="utf-8")
    executable = work / "generator_names.out"
    compile_python(str(path), str(executable), backend="self",
                   ir_scaffold_mode="on")
    return executable


def test_generator_name_qualname_and_repr_match_cpython(generator_names_program):
    run = subprocess.run(
        [str(generator_names_program)], capture_output=True, text=True, timeout=60,
        env=dict(os.environ, PATH="/nonexistent"),
    )
    assert (run.returncode, run.stderr) == (0, "")
    assert run.stdout == _EXPECTED
