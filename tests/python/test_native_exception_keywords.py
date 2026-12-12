"""Builtin exception constructors check keywords as CPython's do, and
ImportError, AttributeError and NameError keep their keyword members
outside the instance dict, no-libpython.

Every builtin exception but those three takes no keyword argument: a call
with one is a TypeError naming the type called, and ``**`` unpacking goes
the same way. ImportError takes name, path and name_from, AttributeError
name and obj, NameError name; any other keyword is a TypeError naming the
family. The members read None until set, can be set and deleted, and stay
out of ``vars()``. ImportError's repr shows name and path once set, its
str is a msg set to a str, and a delete leaves msg None. Copies carry
ImportError's name, path and name_from and AttributeError's name, as
CPython's __reduce__ state does. User subclasses get the same members,
through a class call with no __init__ or through super().__init__.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

PROGRAM = textwrap.dedent(
    """
    import copy


    def attempt(label, action):
        try:
            e = action()
            print(label, repr(e), getattr(e, "name", "-"), getattr(e, "path", "-"),
                  getattr(e, "obj", "-"), getattr(e, "name_from", "-"))
        except Exception as exc:
            print(label, "->", type(exc).__name__, exc)


    def splat(**kw):
        return ValueError(**kw)


    class Plain:
        def __init__(self, a=0, b=0):
            self.a = a


    class MyImport(ImportError):
        pass


    class MyAttr(AttributeError):
        def __init__(self, msg, *, name=None, obj=None):
            super().__init__(msg, name=name, obj=obj)
            self.extra = 1


    class OwnName(NameError):
        name = "class-level"


    class SupE(ValueError):
        def __init__(self, m, **kw):
            super().__init__(m, **kw)


    class SupI(ImportError):
        def __init__(self, m, **kw):
            super().__init__(m, **kw)


    def constructors():
        attempt("kw", lambda: ValueError(x=1))
        attempt("kw msg", lambda: ValueError(msg="m"))
        attempt("kw two", lambda: KeyError("a", b=2))
        attempt("kw os", lambda: OSError(errno=2))
        attempt("kw os remap", lambda: OSError(2, "x", foo=1))
        attempt("kw stop", lambda: StopIteration(value=1))
        attempt("splat empty", lambda: splat())
        attempt("splat full", lambda: splat(a=1))
        attempt("import", lambda: ImportError("m", name="x", path="p"))
        attempt("import bad", lambda: ImportError(foo=1))
        attempt("module", lambda: ModuleNotFoundError(name="q"))
        attempt("module bad", lambda: ModuleNotFoundError(foo=1))
        attempt("attr", lambda: AttributeError("a", name="n", obj=3))
        attempt("attr bad", lambda: AttributeError(foo=1))
        attempt("name", lambda: NameError("z", name="n"))
        attempt("name bad", lambda: NameError(obj=1))
        attempt("unbound", lambda: UnboundLocalError("u", name="v"))
        attempt("unbound bad", lambda: UnboundLocalError(foo=1))
        attempt("default", lambda: ImportError())
        attempt("default attr", lambda: AttributeError("q"))
        try:
            raise ValueError(code=3)
        except TypeError as exc:
            print("raise kw ->", exc)
        try:
            raise ImportError("boom", name="mod")
        except ImportError as exc:
            print("raise import ->", exc, exc.name, exc.path, exc.args)
        try:
            raise Plain(a=1, b=2)
        except TypeError as exc:
            print("plain ->", exc)
        print(hasattr(ValueError("v"), "name"), hasattr(ImportError(), "obj"))


    def members():
        print(repr(ImportError("a", name=None)))
        e = ImportError(path="p")
        print(repr(e), repr(str(e)))
        e = ImportError("a", "b", name="n")
        print(repr(e), str(e), e.msg)
        e = ImportError("a")
        e.msg = "z"
        print(repr(e), str(e), e.args, vars(e))
        e = ImportError("a", name="n")
        e.name = "y"
        print(e.name, vars(e))
        del e.name
        print(e.name, repr(e))
        del e.name
        a = AttributeError("q", obj=1)
        del a.obj
        print(a.obj)
        e = ImportError()
        e.foo = 1
        print(vars(e))
        e = ImportError("m", name="x")
        del e.msg
        print(e.msg, str(e))
        e = ImportError("m")
        e.msg = 5
        print(str(e))
        print(repr(ImportError("m", name_from="f")))
        m = ModuleNotFoundError("nope", name="nope")
        print(repr(m), m.name, m.msg)
        v = ValueError("v")
        v.name = "free"
        print(vars(v), v.name)
        u = UnboundLocalError("u", name="w")
        print(u.name, repr(u))


    def copies():
        n = NameError("z", name="n")
        print(copy.copy(n).name, copy.deepcopy(n).name)
        e = ImportError("m", name="x", path="p", name_from="f")
        c = copy.copy(e)
        print(c.name, c.path, c.name_from, repr(c))
        d = copy.deepcopy(e)
        print(d.name, d.path, d.name_from, repr(d))
        e.msg = "q"
        print(copy.copy(e).msg)
        a = AttributeError("q", name="n", obj=3)
        c = copy.copy(a)
        print(c.name, c.obj)


    def subclasses():
        sub = MyImport("s")
        print(repr(sub), sub.name, sub.path, sub.msg)
        sub = MyImport("s", name="m", path="p")
        print(repr(sub), sub.name, sub.path, vars(sub))
        sub.name = "n2"
        del sub.path
        print(sub.name, sub.path, repr(sub))
        a = MyAttr("boom", name="nm", obj=[1])
        print(repr(a), a.name, a.obj, vars(a))
        print(OwnName("z").name)
        c = copy.copy(MyImport("s", name="m"))
        print(c.name, repr(c))
        for label, act in (("my bad", lambda: MyImport(foo=1)),
                           ("sup value", lambda: SupE("m", x=1)),
                           ("sup import", lambda: SupI("m", x=1)),
                           ("base init", lambda: BaseException.__init__(ValueError(), x=1))):
            try:
                act()
                print(label, "ok")
            except TypeError as exc:
                print(label, "->", exc)
        print(SupI("m", name="n").name)
        i = ImportError("m")
        ImportError.__init__(i, "n", name="q")
        print(i.args, i.name, repr(i))

    constructors()
    members()
    copies()
    subclasses()
    """
)


@pytest.mark.integration
def test_exception_keywords_and_members_match_cpython_natively(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "exc_keywords.py"
    binary = tmp_path / "exc_keywords.out"
    source.write_text(PROGRAM)
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    assert "kw -> TypeError ValueError() takes no keyword arguments" in expected.stdout
    assert "ImportError('m', name='x', path='p')" in expected.stdout
    assert "my bad -> ImportError() got an unexpected keyword argument 'foo'" in expected.stdout
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert native.returncode == 0, native.stderr
    assert native.stdout == expected.stdout
