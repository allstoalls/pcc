"""``lazy import`` and ``lazy from`` (PEP 810), compiled and under CPython.

A lazily imported module runs when a statement first uses its name, not at
the import statement, and a missing one is reported there.
"""
from __future__ import annotations

import subprocess
import sys

import pytest

_ONE_FILE = {
    "names": r'''
import sys
lazy import json
lazy import os.path as p, colorsys
lazy from fractions import Fraction as F, gcd_missing
lazy from collections import OrderedDict
print("json" in sys.modules, "colorsys" in sys.modules, "fractions" in sys.modules)
def f(x):
    if x:
        return json.dumps([x])
    return "none"
class A:
    def m(self): return F(1, 2) + F(1, 3)
    def n(self, json): return json
print(f(0), "colorsys" in sys.modules)
print(f(2), "json" in sys.modules, "colorsys" in sys.modules)
print(colorsys.rgb_to_hsv(1, 0, 0), "colorsys" in sys.modules)
print(A().m(), A().n(3), p.join("a", "b"))
def g():
    def h(): return [OrderedDict(a=i) for i in range(2)]
    yield h()
    yield (lambda: json.loads("[1]"))()
print(list(g()))
try: gcd_missing
except ImportError as e: print(type(e).__name__, str(e).split(" (")[0])
lazy import nothing_here
def t():
    try: nothing_here.x
    except ModuleNotFoundError as e: print(e)
t()
''',
    "module_scope": r'''
lazy import json
json = 5
print(json)
lazy from math import pi, tau
def k(pi=3): return pi, tau
print(k())
@staticmethod
def z(a=pi): return a
print(z())
with open("q.txt", "w") as h: h.write(str(tau))
for _ in range(2):
    try: print(open("q.txt").read()[:4], tau)
    finally: print(pi)
''',
}

_PROGRAM = {
    "prog.py": r'''
print("start")
lazy import helper
print("after lazy")
def go():
    print("in go")
    print(helper.use())
    print(helper.value)
go()
go()
try: helper.nope
except AttributeError as e: print(e)
from helper import value, colorsys
print(value, colorsys.__name__)
''',
    "helper.py": r'''
print("helper runs")
lazy import colorsys
lazy from other import value
def use(): return colorsys.hls_to_rgb(0, 1, 0)
''',
    "other.py": r'''
print("other runs")
value = 42
''',
}


_PACKAGE = {
    "prog.py": r'''
import outer.inner as inner
import outer
print("start")
print(inner.shared, inner.value, inner.sibling.name)
print(outer.inner.above, inner.read())
from outer.inner import value, nested
print(value, nested.name)
try: inner.missing
except AttributeError as e: print(e)
''',
    "outer/__init__.py": "",
    "outer/up.py": "print('up runs')\nabove = 'above'\n",
    "outer/shared.py": "shared = 'from outer.shared'\n",
    # A module of the outer package with the same name as one of the inner.
    "outer/own.py": "value = 'wrong package'\n",
    "outer/inner/__init__.py": r'''
lazy from .own import value
lazy from ..shared import shared
lazy from ..up import above
lazy from . import sibling
lazy from .deep import nested
def read(): return value, sibling.name
''',
    "outer/inner/own.py": "print('own runs')\nvalue = 'from outer.inner.own'\n",
    "outer/inner/sibling.py": "name = __name__\n",
    "outer/inner/deep/__init__.py": "",
    "outer/inner/deep/nested.py": "name = __name__\n",
}

_PACKAGE_NAMES = {
    "prog.py": '''
from pack import second, First, up, deep
print(First().name, second.name, up())
from pack.inner import thing, outer
print(thing, outer.name)
''',
    "pack/__init__.py": '''
print("pack runs")
lazy from .one import First
lazy from . import second
lazy from .inner.leaf import deep
def up():
    return First.name, deep
''',
    "pack/one.py": "print('one runs')\nclass First: name = 'first'\n",
    "pack/second.py": "print('second runs')\nname = 'second'\n",
    "pack/inner/__init__.py": "lazy from .leaf import deep as thing\nlazy from .. import second as outer\n",
    "pack/inner/leaf.py": "deep = 5\n",
}

# ``__lazy_modules__`` names the modules; the statements are ordinary ones.
_LISTED = {
    "prog.py": '''
import sys
__lazy_modules__ = ["pack", "one", "two"]
import one
import two as second, three
from pack import leaf, value
from pack.sub import name
import pack.sub as whole
print("start")
if one.value:
    import two
    from one import value as first
print("under if")
def read(): return two.value, second.value
print(read(), first)
print(leaf.value, value, name, whole.name)
try:
    import four
finally:
    print("tried")
__lazy_modules__ = {"pack.sub": 1, "six": 2}
import five
import six
with open("prog.py") as stream:
    import six as again
print("end")
print(again.value, "six" in sys.modules, five.value, three.value, four.value)
import relative
print(relative.read())
''',
    "pack/__init__.py": "print('pack runs')\nvalue = 'pack'\n",
    "pack/leaf.py": "print('leaf runs')\nvalue = 'leaf'\n",
    "pack/sub.py": "print('sub runs')\nname = 'sub'\n",
    "relative/__init__.py": '''
__lazy_modules__ = ("relative", "relative.near")
from . import far
from .near import value
from .other import value as eager
print("relative runs")
def read(): return value, far.value, eager
''',
    "relative/near.py": "print('near runs')\nvalue = 'near'\n",
    "relative/far.py": "print('far runs')\nvalue = 'far'\n",
    "relative/other.py": "print('other runs')\nvalue = 'other'\n",
}
for _name in ("one", "two", "three", "four", "five", "six"):
    _LISTED[_name + ".py"] = "print('" + _name + " runs')\nvalue = '" + _name + "'\n"

# A program whose modules import two heavy ones, and one that is not there.
_SETTING = {
    "prog.py": '''
import user
import heavy.part
import light
from absent.part import thing
print("start", light.value)
print(user.optional)
print(user.read())
print(heavy.part.value)
try: thing
except ImportError as error: print(type(error).__name__, error)
''',
    "user.py": '''
import heavy, heavy_too
from heavy.part import value
try:
    import absent
    optional = "there"
except ImportError:
    optional = "absent"
def read(): return value, heavy.value
''',
    "heavy/__init__.py": "print('heavy runs')\nvalue = 'heavy'\n",
    "heavy/part.py": "print('part runs')\nvalue = 'part'\n",
    "heavy_too.py": "print('heavy_too runs')\n",
    "light.py": "print('light runs')\nvalue = 'light'\n",
}
# The same choice under CPython: every import lazy, and a filter on top.
_FILTERED = '''
import runpy, sys
def lazily(importer, name, names):
    return name in ("heavy", "absent") or name.startswith(("heavy.", "absent."))
sys.path.insert(0, "")
sys.set_lazy_imports("all")
sys.set_lazy_imports_filter(lazily)
runpy.run_path("prog.py", run_name="__main__")
'''


def _same_as_cpython(folder, pcc_runtime_archive, compile_program, command=("prog.py",)):
    expected = subprocess.run(
        [sys.executable, *command], cwd=folder, capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    compile_program(str(folder / "prog.py"), str(folder / "prog"), backend="self",
                    runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(folder / "prog")], cwd=folder, capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, expected.stderr)


@pytest.mark.parametrize("name", list(_ONE_FILE))
def test_lazy_names_bind_on_first_use(name, tmp_path, pcc_runtime_archive, python_program_compiler):
    (tmp_path / "prog.py").write_text(_ONE_FILE[name], encoding="utf-8")
    _same_as_cpython(tmp_path, pcc_runtime_archive, python_program_compiler)


def test_a_module_runs_at_the_first_use_of_its_name(tmp_path, pcc_runtime_archive, python_program_compiler):
    for file, source in _PROGRAM.items():
        (tmp_path / file).write_text(source, encoding="utf-8")
    _same_as_cpython(tmp_path, pcc_runtime_archive, python_program_compiler)


def test_a_package_answers_its_relative_lazy_names(tmp_path, pcc_runtime_archive, python_program_compiler):
    for file, source in _PACKAGE.items():
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).write_text(source, encoding="utf-8")
    _same_as_cpython(tmp_path, pcc_runtime_archive, python_program_compiler)


def test_lazy_relative_imports_of_a_package(tmp_path, pcc_runtime_archive, python_program_compiler):
    for file, source in _PACKAGE_NAMES.items():
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).write_text(source, encoding="utf-8")
    _same_as_cpython(tmp_path, pcc_runtime_archive, python_program_compiler)


def _write(folder, files):
    for file, source in files.items():
        (folder / file).parent.mkdir(parents=True, exist_ok=True)
        (folder / file).write_text(source, encoding="utf-8")


def test_lazy_modules_names_the_modules_of_ordinary_imports(tmp_path, pcc_runtime_archive, python_program_compiler):
    _write(tmp_path, _LISTED)
    _same_as_cpython(tmp_path, pcc_runtime_archive, python_program_compiler)


def test_a_setting_makes_the_imports_of_a_package_lazy(
        tmp_path, pcc_runtime_archive, python_program_compiler, monkeypatch):
    monkeypatch.setenv("PCC_LAZY_MODULES", "heavy, absent")
    _write(tmp_path, _SETTING)
    _same_as_cpython(tmp_path, pcc_runtime_archive, python_program_compiler, ("-c", _FILTERED))


@pytest.mark.parametrize("source", [
    "__lazy_modules__ = names()\nimport json\n",
    "__lazy_modules__ = ['json', name]\nimport json\n",
    "__lazy_modules__ = ['json']\n__lazy_modules__ += ['re']\nimport re\n",
    "if ready:\n    __lazy_modules__ = ['json']\nimport json\n",
])
def test_lazy_modules_that_only_a_run_could_tell_are_refused(source):
    from pcc.frontends.python import py_parse
    from pcc.frontends.python.py_lift import lift_module

    with pytest.raises(Exception, match="__lazy_modules__ has to be a display of string literals"):
        lift_module(py_parse.parse(source), "prog.py", "prog")


@pytest.mark.parametrize("source, message", [
    ("def f():\n    lazy import json\n", "lazy import not allowed inside functions"),
    ("class A:\n    lazy import json\n", "lazy import not allowed inside classes"),
    ("try:\n    lazy import json\nexcept ImportError:\n    pass\n", "lazy import not allowed inside try/except blocks"),
])
def test_refused_places_have_cpythons_message(source, message):
    from pcc.frontends.python import py_parse
    from pcc.frontends.python.py_lift import lift_module

    with pytest.raises(SyntaxError):
        compile(source, "prog.py", "exec")
    with pytest.raises(Exception, match=message):
        lift_module(py_parse.parse(source), "prog.py", "prog")
