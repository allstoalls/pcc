"""dataclass eq, repr and unsafe_hash options in native classes.

Library Reference, ``dataclasses.dataclass``: ``eq=False`` adds no
``__eq__``, so instances keep object identity equality and hashing (and a
subclass stays hashable); ``repr=False`` adds no ``__repr__``; ``__hash__``
is added for ``unsafe_hash=True`` or for ``eq`` together with ``frozen``,
set to None for ``eq`` without ``frozen``, and a ``__hash__`` the class body
defines itself is kept. Native codegen synthesizes these methods
(class_gen.ClassLowering); it added ``__eq__`` regardless of ``eq=False``,
which made the Go frontend's PredeclaredError (a subclass of the
``eq=False`` DefinedType) unhashable inside native pcc1.
"""
from __future__ import annotations

import os
import subprocess
import sys

PROGRAM = r'''from dataclasses import dataclass, field


@dataclass(eq=False)
class Declared:
    name: str
    methods: dict = field(default_factory=dict)


class Predeclared(Declared):
    def __deepcopy__(self, memo):
        return self


@dataclass(frozen=True)
class Frozen:
    x: int


@dataclass
class Plain:
    x: int


@dataclass(unsafe_hash=True)
class Hashed:
    x: int


@dataclass(repr=False)
class Quiet:
    x: int


@dataclass(frozen=True)
class Custom:
    x: int

    def __hash__(self):
        return 7


error = Predeclared("error")
names = {"int": "int", "error": error, "any": Declared("any")}
print(len(frozenset(names.values())), error in {error}, Declared("a") == Declared("a"))
print(Frozen(1) == Frozen(1), hash(Frozen(2)) == hash(Frozen(2)), Hashed(3) == Hashed(3),
      hash(Hashed(4)) == hash(Hashed(4)), hash(Custom(1)))
try:
    hash(Plain(1))
except TypeError as exception:
    print("TypeError", exception)
print(repr(Plain(5)), repr(Quiet(6)).startswith("<"), "Quiet object at" in repr(Quiet(6)))
'''


def test_dataclass_options_program_matches_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "dataclass_options.py"
    source.write_text(PROGRAM, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=60)
    assert reference.returncode == 0, reference.stderr
    assert reference.stdout.splitlines()[0] == "3 True False"
    executable = tmp_path / "dataclass_options"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(executable)], capture_output=True, text=True,
                            timeout=60, env=environment)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines() == reference.stdout.splitlines()
