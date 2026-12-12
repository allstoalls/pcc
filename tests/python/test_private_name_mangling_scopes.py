"""Private names are mangled in every scope of a class body.

Language Reference 6.2.1: an identifier of the form ``__spam`` written in a
class body is transformed to ``_ClassName__spam`` before code is generated,
wherever it is bound or read -- names, parameters, ``global`` and
``nonlocal``, ``except ... as``, walrus targets, nested ``def`` and
``class`` bindings, attributes and imports -- but not keyword names in calls,
strings, the ``__name__`` of a def or class, or a class whose name is only
underscores. pcc mangled attributes only: inside a method ``__helper()``
read the module's ``__helper`` where CPython reads ``_A__helper``, and
``import __spam`` imported the wrong module. The program below covers each
of those forms; CPython is the oracle.
"""

from __future__ import annotations

import os
import subprocess
import sys

PROGRAM = """\
from dataclasses import dataclass

import m

__helper = lambda: "module __helper"
_A__helper = lambda: "module _A__helper"
_A__g = "module _A__g"
__plain = "module __plain"


def check(label, fn):
    try:
        print(label, repr(fn()))
    except Exception as exc:
        print(label, type(exc).__name__, exc)


class A:
    __x = 1
    y = __x + 1

    def __init__(self):
        self.__attr = "attr"

    def read_global(self):
        return __helper()

    def param(self, __p=7):
        return __p

    def kw_call(self):
        return self.param(__p=5)

    def kw_call_mangled(self):
        return self.param(_A__p=5)

    def star(self, *__a, **__k):
        return (__a, __k)

    def import_plain(self):
        import __spam
        return __spam.tag, _A__spam.tag

    def import_from(self):
        from m import __f
        return __f, _A__f

    def import_alias(self):
        from m import plain as __pl
        return __pl, _A__pl

    def global_decl(self):
        global __g
        return __g

    def global_write(self):
        global __w
        __w = "written"
        return globals().get("_A__w"), "__w" in globals()

    def nested_def(self):
        def __inner():
            return 1
        return __inner.__name__, __inner.__qualname__, _A__inner is __inner

    def nested_class_local(self):
        class __L:
            def m(self):
                return 1
        return __L.__name__, __L.__qualname__, __L.m.__qualname__, _A__L is __L

    def except_name(self):
        try:
            raise ValueError("v")
        except ValueError as __e:
            return str(_A__e)

    def comp(self):
        return [__i for __i in range(2)]

    def lam(self):
        return (lambda __q: __q)(3)

    def walrus(self):
        (__w := 4)
        return _A__w

    def fstr(self):
        __v = 6
        return f"{__v}{_A__v}"

    def dele(self):
        __d = 1
        del __d
        try:
            return _A__d
        except NameError as exc:
            return type(exc).__name__

    def attr(self):
        return A.__x, A.__dict__.get("_A__x"), "__x" in A.__dict__

    def closure_attr(self):
        def inner():
            return self.__attr
        return inner(), self._A__attr

    def getattr_str(self):
        return getattr(A, "__x", "missing")

    def __priv(self):
        return "priv"

    def call_priv(self):
        return self.__priv(), A.__priv.__name__, A.__priv.__qualname__, self._A__priv()

    @staticmethod
    def __s():
        return "static"

    def call_static(self):
        return A.__s(), A.__s.__name__, A.__s.__qualname__

    @property
    def __pp(self):
        return 3

    def call_property(self):
        return self.__pp, A.__dict__["_A__pp"].fget.__name__

    class __B:
        __z = 2

        def z(self):
            return self.__z, sorted(k for k in type(self).__dict__ if "z" in k)

    def nested_class(self):
        return A.__B.__name__, A.__B.__qualname__, A.__B.z.__qualname__, A.__B().z()


@dataclass
class P:
    __f: int = 1


class _:
    def f(self):
        return __plain


class __C:
    def f(self):
        __u = 1
        return _C__u


def __mod_func():
    return "mod"


class D:
    def f(self):
        return __mod_func()


a = A()
for name in ["read_global", "kw_call", "kw_call_mangled", "import_plain", "import_from",
             "import_alias", "global_decl", "global_write", "nested_def",
             "nested_class_local", "except_name", "comp", "lam", "walrus", "fstr",
             "dele", "attr", "closure_attr", "getattr_str", "call_priv", "call_static",
             "call_property", "nested_class"]:
    check(name, getattr(a, name))
check("param default", lambda: a.param())
check("star", lambda: a.star(1, __k=2))
check("class body", lambda: (A.y, sorted(k for k in A.__dict__ if "x" in k or k == "y")))
check("dataclass", lambda: (repr(P()), repr(P(_P__f=2))))
check("underscore class", lambda: _().f())
check("__C class", lambda: __C().f())
check("D module func", lambda: D().f())
check("A dict", lambda: sorted(k for k in A.__dict__ if k.startswith("_A")))
"""

MODULES = {
    "m.py": """\
plain = "m.plain"
__f = "m.__f"
_A__f = "m._A__f"
""",
    "__spam.py": """\
tag = "__spam"
""",
    "_A__spam.py": """\
tag = "_A__spam"
""",
}


def _write(tmp_path):
    source = tmp_path / "private_scopes.py"
    source.write_text(PROGRAM, encoding="utf-8")
    for name, text in MODULES.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    return source


def _reference(source):
    reference = subprocess.run(
        [sys.executable, "-E", "-s", "-B", str(source)],
        capture_output=True, text=True, timeout=60, cwd=source.parent,
    )
    assert reference.returncode == 0, reference.stderr
    lines = reference.stdout.splitlines()
    # Forms pcc got wrong before it mangled more than attributes.
    assert "read_global 'module _A__helper'" in lines
    assert "import_plain ('_A__spam', '_A__spam')" in lines
    assert "D module func NameError name '_D__mod_func' is not defined" in lines
    return reference.stdout


def test_private_names_are_mangled_in_every_class_scope(
    tmp_path, python_program_compiler, pcc_runtime_archive,
):
    source = _write(tmp_path)
    expected = _reference(source)
    binary = tmp_path / "private_scopes"
    python_program_compiler(
        str(source), str(binary), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    result = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=60,
        cwd=tmp_path, env=dict(os.environ),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == expected
