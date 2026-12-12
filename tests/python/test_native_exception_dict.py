"""Builtin exception objects keep an instance dict, notes print under the
traceback heading, failed deletes raise CPython's AttributeError, and a
traceback holds the frames CPython's does, no-libpython.

CPython's PyBaseExceptionObject has a ``__dict__``: ``vars(ValueError())``
is ``{}``, ``e.x = 1`` stores there, ``e.__dict__ = d`` replaces it, and
add_note keeps ``__notes__`` in it; copies carry it over. The traceback
printer appends ``__notes__`` (str of each item of a list or tuple, else
repr of the value) after the heading line. ``delattr`` of a missing name,
an unset ``__slots__`` slot, a function attribute or a builtin type's own
name raises the AttributeError CPython words for it, and a dynamic name's
failure is no longer dropped. A bare ``raise`` adds no traceback entry,
and an exception raised by a dynamically called function records the
caller's line where it is caught.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

PROGRAM = textwrap.dedent(
    """
    import copy
    import traceback


    class Mine(Exception):
        pass


    class C:
        pass


    class S:
        __slots__ = ("a",)


    def attempt(label, action):
        try:
            action()
            print(label, "ok")
        except Exception as exc:
            print(label, "->", type(exc).__name__, exc)


    def drop(obj, name):
        delattr(obj, name)


    def put(obj, name):
        setattr(obj, name, 1)


    def f():
        pass


    def dict_and_notes():
        e = ValueError(1)
        print(hasattr(e, "__dict__"), vars(e), e.__dict__)
        e.x = 5
        print(e.x, vars(e), getattr(e, "x"), getattr(e, "nope", "dflt"))
        setattr(e, "y", [1])
        print(sorted(vars(e)))
        del e.x
        print(vars(e), hasattr(e, "x"))
        attempt("del missing", lambda: delattr(e, "x"))
        attempt("set dict int", lambda: setattr(e, "__dict__", 5))
        attempt("del dict", lambda: delattr(e, "__dict__"))
        attempt("set class", lambda: setattr(e, "__class__", KeyError))
        e.__dict__ = {"a": 1}
        print(e.a, vars(e))
        e.add_note("first")
        e.add_note("second\\nline")
        print(e.__notes__, sorted(vars(e)))
        attempt("bad note", lambda: e.add_note(5))
        k = KeyError("k")
        k.__notes__ = 5
        attempt("notes not list", lambda: k.add_note("x"))
        m = Mine("m")
        m.add_note("user note")
        print(m.__notes__, vars(m))
        try:
            raise e
        except ValueError:
            print(traceback.format_exc().splitlines()[-4:])
        try:
            raise m
        except Mine:
            print(traceback.format_exc().splitlines()[-2:])
        t = TypeError("t")
        t.__notes__ = ("a", 2)
        try:
            raise t
        except TypeError:
            print(traceback.format_exc().splitlines()[-3:])
        r = RuntimeError("r")
        r.__notes__ = 7
        try:
            raise r
        except RuntimeError:
            print(traceback.format_exc().splitlines()[-2:])
        c = copy.copy(e)
        print(c is e, vars(c), c.__notes__ is e.__notes__)
        d = copy.deepcopy(e)
        print(vars(d), d.__notes__ is e.__notes__, d.__notes__ == e.__notes__)
        o = OSError(2, "nf")
        o.extra = 1
        print(vars(o), o.errno)
        u = UnicodeDecodeError("utf-8", b"\\xff", 0, 1, "bad")
        u.z = 3
        print(vars(u))
        s = StopIteration(3)
        s.w = 4
        print(vars(s), s.value)


    def deletes():
        c = C()
        c.x = 1
        name = "x"
        drop(c, name)
        print(hasattr(c, "x"))
        attempt("instance missing", lambda: drop(c, name))
        attempt("instance literal", lambda: delattr(c, "y"))
        attempt("class missing", lambda: drop(C, "zz"))
        s = S()
        attempt("slot unset", lambda: drop(s, "a"))
        s.a = 2
        drop(s, "a")
        print(hasattr(s, "a"))
        attempt("exc missing", lambda: drop(ValueError(), "x"))
        try:
            del c.q
        except AttributeError as exc:
            print("del stmt ->", exc)
        for obj, attr in (([], "append"), ([], "x"), (1, "real"), (1, "x"), ("s", "upper"),
                          ({}, "keys"), (1.5, "imag"), (b"", "x"), (range(3), "start"),
                          ((1,), "count"), (1j, "real"), (None, "x"), (True, "real"),
                          (frozenset(), "x"), (set(), "add")):
            label = type(obj).__name__ + "." + attr
            attempt("set " + label, lambda: put(obj, attr))
            attempt("del " + label, lambda: drop(obj, attr))
        f.x = 1
        drop(f, "x")
        print(hasattr(f, "x"))
        attempt("func missing", lambda: drop(f, "x"))
        attempt("func dict", lambda: drop(f, "__dict__"))


    def inner():
        raise KeyError("k")


    def helper():
        raise


    def middle():
        try:
            inner()
        except KeyError:
            raise


    def via_helper():
        try:
            inner()
        except KeyError:
            helper()


    def again():
        try:
            inner()
        except KeyError as exc:
            raise exc


    def show(fn):
        try:
            fn()
        except KeyError:
            for line in traceback.format_exc().splitlines():
                if line.startswith("  File"):
                    print(line.split(", ", 1)[1])
            print("--")


    def main():
        dict_and_notes()
        deletes()
        show(inner)
        show(middle)
        show(via_helper)
        show(again)
        raise ValueError("last")


    if __name__ == "__main__":
        try:
            main()
        except ValueError as final:
            final.add_note("from main")
            raise
    """
)


@pytest.mark.integration
def test_exception_dict_notes_and_deletes_match_cpython_natively(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "exc_dict.py"
    binary = tmp_path / "exc_dict.out"
    source.write_text(PROGRAM)
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 1, expected.stderr
    assert "True {} {}" in expected.stdout
    assert "line 162, in show" in expected.stdout
    assert expected.stderr.splitlines()[-2:] == ["ValueError: last", "from main"]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert native.stdout == expected.stdout
    assert native.returncode == 1
    assert native.stderr.splitlines()[-2:] == expected.stderr.splitlines()[-2:]
