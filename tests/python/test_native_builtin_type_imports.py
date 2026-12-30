"""Builtin types as native values: imports, identity and metadata.

A builtin type reads ``__module__`` and ``__qualname__`` from its name, as
CPython reads a static type's from tp_name: the part before the last dot is
the module ("re.Match" is Match in re) and a name without one is in builtins;
``__name__`` is the part after the dot. Natively only slice, range and the
lazy iterator types answered; int, str, ValueError, NoneType and every other
builtin type raised AttributeError, and re.Match's ``__name__`` was "re.Match".
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

from tests.python import owned_regression_support

explicit_owned_runtime = owned_regression_support.explicit_owned_runtime


TYPES = """kinds: tuple[type, ...] = (str, bytes)

def choices() -> tuple[type, type]:
    return int, float

def as_type() -> type:
    return bool

def as_text(value) -> str:
    return str(value)

def accepted(value) -> bytes:
    if isinstance(value, bytes):
        return value
    return b""
"""


def test_builtin_classes_in_annotated_tuples_are_values():
    """https://docs.python.org/3.15/library/typing.html#the-type-of-class-objects"""
    from pcc.frontends.python import py_ast as ast
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(TYPES, "kinds.py", "kinds"))
    kinds = next(s for s in module.body if isinstance(s, ast.Assign) and s.targets[0].ident == "kinds")
    assert [t.name for t in kinds.value.ty.elems] == ["type", "type"]
    functions = {s.name: s for s in module.body if isinstance(s, ast.FuncDef)}
    assert isinstance(functions["as_text"].body[-1].value.ty, ast.StrType)
    assert isinstance(functions["as_type"].body[-1].value.ty, ast.ClassType)
    value = functions["accepted"].body[0].body[0].value
    assert value.ty.name != "type"


@pytest.mark.parametrize("prefix, value", [
    ("", "len"),
    ("def str(x): return x\n", "str"),
    ("", "str(1)"),
    ("", "lambda x: x"),
])
def test_functions_and_instances_are_not_class_values(prefix, value):
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module
    from pcc.frontends.python.types import PyFrontendError

    source = prefix + f"items: tuple[type, ...] = ({value},)\n"
    with pytest.raises(PyFrontendError, match="cannot assign"):
        infer_module(parse_and_lift(source, "items.py", "items"))


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_stored_class_objects_match_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    (tmp_path / "forms.py").write_text("""from typing import Callable, Literal, Union
Action = Union[Callable[[str], str], Callable[[], str]]
Mode = Literal["on", "off"]
__all__ = ["Action", "Mode"]
""")
    program = "from forms import *\n" + TYPES + """
def pick() -> Action:
    def label(name):
        return name + "!"
    return label

modes: set[Mode] = {"on"}
print(pick()("ok"), "on" in modes)
print(kinds[0] is str, kinds[1] is bytes, isinstance(b"text", kinds))
print(choices()[0]("17") + 1, choices()[1]("2.5"), as_type() is bool)
print(as_text(8) + "0", kinds[0](9) + "1")
print(accepted(b"ok"), accepted("other"))
"""
    mode = request.node.callspec.params["python_program_compiler"]
    owned_regression_support.assert_owned_program(
        program, "ok! True\nTrue True True\n18 2.5 True\n80 91\nb'ok' b''\n", tmp_path,
        python_program_compiler, mode, explicit_owned_runtime, capfd, provenance_probe="2",
    )


def test_builtin_type_attribute_identity(tmp_path, monkeypatch, python_program_compiler,
                                         pcc_runtime_archive):
    from pcc.frontends.python.pipeline_import_policy import NATIVE_IMPORT_FROMS
    from scripts.verify_nolibpython import check_native_linkage

    names = sorted(NATIVE_IMPORT_FROMS["builtins"])
    lines = ["import builtins"]
    for name in names:
        lines.append(f"from builtins import {name} as imported_{name}")
    lines.append("def check():")
    for name in names:
        lines.append(f"    cls = builtins.{name}")
        lines.append(f"    print(cls is imported_{name}, cls is {name})")
    lines.append("check()")
    source = tmp_path / "types_probe.py"
    source.write_text("\n".join(lines) + "\n", encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               check=True, timeout=15)
    assert reference.stdout.splitlines() == [b"True True"] * len(names)
    assert reference.stderr == b""
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    binary = tmp_path / ("types_probe.exe" if os.name == "nt" else "types_probe")
    python_program_compiler(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                            runtime_archive=str(pcc_runtime_archive))
    check_native_linkage(binary)
    native = subprocess.run([str(binary)], capture_output=True, timeout=15)
    assert (native.returncode, native.stdout, native.stderr) == (0, reference.stdout, reference.stderr)


@pytest.mark.integration
def test_builtin_type_imports_are_native_without_libpython(tmp_path):
    source = tmp_path / "main.py"
    source.write_text(
        "from builtins import (\n"
        "    bool as Bool,\n"
        "    bytes as Bytes,\n"
        "    complex as Complex,\n"
        "    float as Float,\n"
        "    int as Int,\n"
        "    object as Object,\n"
        "    str as Str,\n"
        ")\n"
        "print(Bool is bool)\n"
        "print(Bytes is bytes)\n"
        "print(Complex is complex)\n"
        "print(Float is float)\n"
        "print(Int is int)\n"
        "print(Object is object)\n"
        "print(Str is str)\n"
        "view = memoryview(b'abc')\n"
        "print(memoryview is type(view))\n",
        encoding="utf-8",
    )
    executable = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    compile_result = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(source),
            "-o",
            str(executable),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert compile_result.returncode == 0, compile_result.stderr
    run_result = subprocess.run(
        [str(executable)],
        text=True,
        capture_output=True,
        timeout=30,
        env=env,
    )
    assert run_result.returncode == 0, run_result.stderr
    assert run_result.stdout.splitlines() == ["True"] * 8


@pytest.mark.integration
def test_super_type_value_is_stable_and_hashable_without_libpython(tmp_path):
    source = tmp_path / "super_type_value.py"
    source.write_text(
        "registry = {}\n"
        "registry[super] = 'registered'\n"
        "def pickle_super(obj):\n"
        "    return super, ()\n"
        "token, args = pickle_super(None)\n"
        "print(super in registry)\n"
        "print(registry[super])\n"
        "print(token is super)\n"
        "print(len(args))\n",
        encoding="utf-8",
    )
    executable = tmp_path / "super_type_value_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    compile_result = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(source),
            "-o",
            str(executable),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert compile_result.returncode == 0, compile_result.stderr
    run_result = subprocess.run(
        [str(executable)],
        text=True,
        capture_output=True,
        timeout=30,
        env=env,
    )
    assert run_result.returncode == 0, run_result.stderr
    assert run_result.stdout.splitlines() == ["True", "registered", "True", "0"]


METADATA_PROGRAM = """
import sys
import re
from abc import ABC


def check(label, fn):
    try:
        print(label, fn())
    except Exception as error:
        print(label, "EXC", type(error).__name__, error)


TYPES = (int, str, bytes, bytearray, float, complex, bool, list, tuple, dict, set,
         object, type, range, slice, map, filter, zip, enumerate, reversed, memoryview,
         property, staticmethod, classmethod, super, BaseException, Exception, ValueError,
         KeyError, StopIteration, type(None), type(len), type(lambda: 0), type(iter([])))
for t in TYPES:
    check(t.__name__, lambda t=t: (t.__module__, t.__qualname__))


class User:
    class Inner:
        pass


def f():
    class Local:
        pass
    return Local


check("user", lambda: (User.__module__, User.__qualname__, User.Inner.__qualname__, f().__qualname__))
check("instance", lambda: ((5).__class__.__module__, "x".__class__.__qualname__))
check("repr", lambda: (repr(int), repr(ValueError), repr(type(None)), repr(User)))
check("abc", lambda: (ABC.__module__, ABC.__qualname__, ABC.__name__, repr(ABC)))
check("stdout", lambda: (type(sys.stdout).__module__, type(sys.stdout).__qualname__, type(sys.stdout).__name__))
check("pattern", lambda: (type(re.compile("a")).__module__, type(re.compile("a")).__qualname__, repr(type(re.compile("a")))))
MATCH = re.match("a", "a")
check("match", lambda: (type(MATCH).__module__, type(MATCH).__name__))
check("method", lambda: (type([].append).__module__, type([].append).__name__))
check("nonetype", lambda: (type(None).__module__, repr(type(None)), repr(type(NotImplemented)), type(...).__name__))
check("exc-instance", lambda: (ValueError("x").__class__.__module__, OSError.__qualname__, StopAsyncIteration.__module__))
"""

METADATA_EXPECTED = (
    "int ('builtins', 'int')\n"
    "str ('builtins', 'str')\n"
    "bytes ('builtins', 'bytes')\n"
    "bytearray ('builtins', 'bytearray')\n"
    "float ('builtins', 'float')\n"
    "complex ('builtins', 'complex')\n"
    "bool ('builtins', 'bool')\n"
    "list ('builtins', 'list')\n"
    "tuple ('builtins', 'tuple')\n"
    "dict ('builtins', 'dict')\n"
    "set ('builtins', 'set')\n"
    "object ('builtins', 'object')\n"
    "type ('builtins', 'type')\n"
    "range ('builtins', 'range')\n"
    "slice ('builtins', 'slice')\n"
    "map ('builtins', 'map')\n"
    "filter ('builtins', 'filter')\n"
    "zip ('builtins', 'zip')\n"
    "enumerate ('builtins', 'enumerate')\n"
    "reversed ('builtins', 'reversed')\n"
    "memoryview ('builtins', 'memoryview')\n"
    "property ('builtins', 'property')\n"
    "staticmethod ('builtins', 'staticmethod')\n"
    "classmethod ('builtins', 'classmethod')\n"
    "super ('builtins', 'super')\n"
    "BaseException ('builtins', 'BaseException')\n"
    "Exception ('builtins', 'Exception')\n"
    "ValueError ('builtins', 'ValueError')\n"
    "KeyError ('builtins', 'KeyError')\n"
    "StopIteration ('builtins', 'StopIteration')\n"
    "NoneType ('builtins', 'NoneType')\n"
    "builtin_function_or_method ('builtins', 'builtin_function_or_method')\n"
    "function ('builtins', 'function')\n"
    "list_iterator ('builtins', 'list_iterator')\n"
    "user ('__main__', 'User', 'User.Inner', 'f.<locals>.Local')\n"
    "instance ('builtins', 'str')\n"
    "repr (\"<class 'int'>\", \"<class 'ValueError'>\", \"<class 'NoneType'>\", \"<class '__main__.User'>\")\n"
    "abc ('abc', 'ABC', 'ABC', \"<class 'abc.ABC'>\")\n"
    "stdout ('_io', 'TextIOWrapper', 'TextIOWrapper')\n"
    "pattern ('re', 'Pattern', \"<class 're.Pattern'>\")\n"
    "match ('re', 'Match')\n"
    "method ('builtins', 'builtin_function_or_method')\n"
    "nonetype ('builtins', \"<class 'NoneType'>\", \"<class 'NotImplementedType'>\", 'ellipsis')\n"
    "exc-instance ('builtins', 'OSError', 'builtins')\n"
)


def test_builtin_type_module_qualname_and_name_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "builtin_type_metadata.py"
    exe = tmp_path / "builtin_type_metadata.out"
    src.write_text(METADATA_PROGRAM)
    ref = subprocess.run([sys.executable, str(src)], capture_output=True, text=True, timeout=60)
    assert ref.returncode == 0, ref.stderr
    assert ref.stdout == METADATA_EXPECTED
    compile_python(str(src), str(exe), ir_scaffold_mode="on")
    native = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
    assert native.returncode == 0, native.stderr
    assert native.stdout == METADATA_EXPECTED
