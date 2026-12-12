"""BaseException.args on builtin and user exceptions, compared with CPython.

CPython keeps ``args`` in the exception itself and exposes it through a
getset descriptor on BaseException: assigning stores ``tuple(value)``,
deleting it is a TypeError, and it takes precedence over the instance
dict, which therefore never holds it. str() shows one argument as its own
str and several as the tuple's; repr() lists every argument. copy.copy and
copy.deepcopy rebuild an exception as ``type(e)(*e.args)`` and then copy its
dict, so __init__ runs again and the copy is a new object.

Natively a builtin exception kept only its first argument, whatever the
call passed, ``ValueError(*args)`` did not compile, and ``e.args = ...``
was an AttributeError. A user exception kept args in its instance dict or
in a fixed field, so vars(e) showed it and a self.args write bypassed the
exception. A copy of a builtin exception was the same object, and a copy
of a user one skipped __init__.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest


PROGRAM = textwrap.dedent(
    """\
    import copy


    class MyError(ValueError):
        pass


    class Swapped(Exception):
        def __init__(self, a, b):
            super().__init__(b, a)
            self.extra = a


    class Assigned(Exception):
        def __init__(self, a, b):
            self.args = (b, a)
            self.extra = a


    class Silent(Exception):
        def __init__(self, a):
            self.a = a


    def show(label, e):
        print(label, type(e).__name__, e.args, repr(str(e)), repr(e))


    def attempt(label, action):
        try:
            print(label, action())
        except Exception as error:
            print(label, type(error).__name__, error)


    for e in (MyError(1, 2), MyError(), Assigned(1, 2), Silent(5)):
        show("user", e)
        print("vars", vars(e))
    show("key2", KeyError(1, "a"))
    show("key1", KeyError("a"))
    show("tuple-arg", ValueError((1, 2)))
    show("three", RuntimeError(1, "x", None))
    numbers = (3, 4)
    show("star", ValueError(*numbers))
    make = ValueError
    show("alias", make(5, 6))
    show("lambda", (lambda c, a: c(*a))(KeyError, (1, 2)))
    print("exit", SystemExit(1, 2).code, SystemExit(3).code, SystemExit().code)
    print("stop", StopIteration(1, 2).value, StopIteration().value)
    print("import", repr(ImportError("a", "b").msg), repr(ImportError("a").msg))


    def reinit():
        e = ValueError(1)
        e.__init__(2, 3)
        return e.args


    def assign_list():
        e = MyError("m")
        e.args = [1, 2]
        return e.args, str(e), vars(e)


    def assign_str():
        e = ValueError("m")
        e.args = "ab"
        return e.args, str(e)


    def assign_empty():
        e = ValueError("m")
        e.args = ()
        return e.args, repr(str(e)), repr(e)


    def assign_int():
        e = MyError("m")
        e.args = 5


    def delete_user():
        e = MyError("m")
        del e.args


    def delete_builtin():
        e = ValueError("m")
        del e.args


    def other_attribute():
        e = MyError("m")
        e.note = 1
        return vars(e), e.__dict__


    for label, action in (("reinit", reinit), ("list", assign_list), ("str", assign_str),
                          ("empty", assign_empty), ("int", assign_int),
                          ("del-user", delete_user), ("del-builtin", delete_builtin),
                          ("other", other_attribute)):
        attempt(label, action)

    try:
        raise MyError(1, 2) from KeyError(3, 4)
    except MyError as error:
        show("chained", error)
        show("cause", error.__cause__)

    w = Swapped(1, 2)
    for label, made in (("copy", copy.copy(w)), ("deepcopy", copy.deepcopy(w))):
        show(label, made)
        print(label, made.extra, made.__cause__, made.__context__)
    b = ValueError(1, [2])
    bc = copy.copy(b)
    bd = copy.deepcopy(b)
    print("builtin-copy", bc is b, bc.args, bc.args[1] is b.args[1])
    print("builtin-deepcopy", bd is b, bd.args, bd.args[1] is b.args[1])
    """
)


@pytest.mark.integration
def test_exception_args_match_cpython_natively(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "args_storage.py"
    binary = tmp_path / "args_storage.out"
    source.write_text(PROGRAM)
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    assert "vars {}" in expected.stdout
    assert "star ValueError (3, 4) '(3, 4)' ValueError(3, 4)" in expected.stdout
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert native.returncode == 0, native.stderr
    assert native.stdout == expected.stdout
