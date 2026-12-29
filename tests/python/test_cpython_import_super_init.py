"""super().__init__ in a class whose base an import binds without a provider.

A one-module compile provides no sibling module, so ``from .base import Base``
raises ModuleNotFoundError where it runs and ``Base`` is an ordinary module
global (cpy_import_state._plan_unprovided_import_global). Only the executing
program can bind it, so a class naming it as a base builds its class when the
class statement runs, as a base bound by assignment does
(test_module_class_runtime_bases). ``super()`` then follows that run-time MRO
(https://docs.python.org/3/library/functions.html#super), and the explicit
``Base.__init__(receiver, ...)`` looks ``__init__`` up on Base's value. Both
used to take a CPython call path that strict no-libpython compilation turned
into a fail-closed stub. A base naming a compiler-owned value such as
typing.get_origin is rejected when the class is declared
(test_owned_module_class_bases).

A standalone ``pcc --python-library --emit-llvm`` compile of a package module
binds a sibling-module import to the linking image's module, so the base is a
run-time base too; the closed-world build binds the sibling's native class.
"""
import os
import re
import subprocess
import sys

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen.class_gen import ClassLoweringError
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.py_lift import parse_and_lift


BASE = '''class Base:
    def __init__(self, x, *rest, k=0):
        self.x = x + sum(rest) + k

    def double(self):
        return self.x * 2
'''
DERIVED = '''from .base import Base


class Derived(Base):
    def __init__(self, x, y):
        super().__init__(x, *[y])
        self.y = y

    def total(self):
        return self.double() + self.y


def run():
    d = Derived(3, 4)
    print(d.x, d.y, d.total(), isinstance(d, Base), [c.__name__ for c in type(d).__mro__])
'''
MAIN = 'from pkg.derived import run\n\nrun()\n'
OUTPUT = "7 4 18 True ['Derived', 'Base', 'object']\n"

SHAPES = {
    "zero-argument": ("class Derived(Base):\n    def __init__(self, x, y):\n"
                      "        super().__init__(x, *y)\n",
                      "class Derived(Base):\n    def __init__(self, x, y):\n"
                      "        Base.__init__(self, x, *y)\n"),
    "keywords": ("class Derived(Base):\n    def __init__(self, x, y):\n"
                 "        super().__init__(x, k=y)\n",
                 "class Derived(Base):\n    def __init__(self, x, y):\n"
                 "        Base.__init__(self, x, k=y)\n"),
    "two-argument": ("class Derived(Base):\n    def __init__(this, x, y):\n"
                     "        super(Derived, this).__init__(x)\n",
                     "class Derived(Base):\n    def __init__(this, x, y):\n"
                     "        Base.__init__(this, x)\n"),
    "inherited-chain": ("class Mid(Base):\n    pass\nclass Derived(Mid):\n    def __init__(self, x, y):\n"
                        "        super().__init__(x)\n",
                        "class Mid(Base):\n    pass\nclass Derived(Mid):\n    def __init__(self, x, y):\n"
                        "        Base.__init__(self, x)\n"),
}


def _emit(source):
    module = type_infer.infer_module(parse_and_lift(source, "derived.py", "pkg.derived"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    return str(codegen.generate(module))


def _init_body(text):
    match = re.search(r"define [^\n]*@\w*Derived___init__\(.*?\n}\n", text, re.S)
    assert match is not None
    return match.group(0)


def _callees(body):
    return re.findall(r"call [^@\n]*@([\w.]+)\(", body)


def _assert_native_body(body):
    assert "strict.nolib.stub:" not in body
    assert not any(callee.startswith("py_cpy_") for callee in _callees(body))


@pytest.mark.parametrize("name", list(SHAPES))
def test_unprovided_base_takes_the_run_time_super(name):
    implicit, explicit = SHAPES[name]
    header = "from .base import Base\n"
    body = _init_body(_emit(header + implicit))
    _assert_native_body(body)
    assert "py_super_method" in _callees(body)
    body = _init_body(_emit(header + explicit))
    _assert_native_body(body)
    # Base.__init__ is looked up on Base's value, then called.
    assert {"py_obj_getattr", "py_obj_load_method"} & set(_callees(body))


def test_two_unprovided_bases_take_the_run_time_super():
    source = ("from .base import Base, Other\nclass Derived(Base, Other):\n"
              "    def __init__(self, x):\n        super().__init__(x)\n")
    body = _init_body(_emit(source))
    _assert_native_body(body)
    assert "py_super_method" in _callees(body)


@pytest.mark.parametrize("name", ["SupportsInt", "IO", "BinaryIO", "TextIO", "Literal"])
def test_imported_typing_base_uses_native_super(name):
    source = (f"from typing import {name} as Base\nclass Derived(Base):\n"
              "    def __init__(self, x):\n        super().__init__(x)\n")
    body = _init_body(_emit(source))
    _assert_native_body(body)
    assert "py_super_method" in _callees(body)


def test_owned_module_base_stays_an_explicit_error():
    source = ("from typing import get_origin as Base\nclass Derived(Base):\n"
              "    def __init__(self, x):\n        super().__init__(x)\n")
    with pytest.raises(ClassLoweringError, match="PCC-PY-OWNED-MODULE-BASE-UNIMPLEMENTED"):
        _emit(source)


def test_assignment_bound_base_takes_the_run_time_super():
    source = ("import mod\nBase = mod.Base\n\n\nclass Derived(Base):\n    def __init__(self, x):\n"
              "        super().__init__(x)\n")
    callees = _callees(_init_body(_emit(source)))
    assert "py_super_method" in callees
    assert not any(callee.startswith("py_cpy_") for callee in callees)


def _package(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "base.py").write_text(BASE)
    (tmp_path / "pkg" / "derived.py").write_text(DERIVED)
    (tmp_path / "main.py").write_text(MAIN)


def test_reference_output(tmp_path):
    _package(tmp_path)
    result = subprocess.run([sys.executable, "main.py"], cwd=tmp_path, capture_output=True, text=True,
                            timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, OUTPUT, "")


@pytest.mark.integration
def test_standalone_library_compile_of_the_package_module(tmp_path):
    _package(tmp_path)
    output = tmp_path / "derived.ll"
    result = subprocess.run([sys.executable, "-m", "pcc", "--python-library", "--emit-llvm=" + str(output),
                             str(tmp_path / "pkg" / "derived.py")],
                            capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, result.stderr
    callees = _callees(_init_body(output.read_text()))
    assert "py_super_method" in callees
    assert not any(callee.startswith("py_cpy_") for callee in callees)
    assert "no-libpython function unavailable" not in output.read_text()


@pytest.mark.integration
def test_closed_world_build_runs_the_native_base_initializer(tmp_path, pcc_runtime_archive):
    _package(tmp_path)
    binary = tmp_path / "main"
    compile_python(str(tmp_path / "main.py"), str(binary), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/usr/bin/false", PCC_HOST_PCC="/usr/bin/false")
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(binary)], env=environment, capture_output=True, text=True, timeout=20)
    assert (result.returncode, result.stdout, result.stderr) == (0, OUTPUT, "")
