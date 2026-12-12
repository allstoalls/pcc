"""BaseException's chaining state on builtin and user exceptions.

CPython keeps __cause__, __context__, __suppress_context__ and the
traceback in every exception, an instance of a user subclass included,
and exposes them through getset descriptors on BaseException: a cause or
context is None or an exception, setting the cause suppresses the
context, the flag takes a bool, a traceback is a traceback object or None,
and none of them can be deleted. ``with_traceback`` sets the traceback and
returns the exception.

Natively a user exception instance had nowhere to keep that state: reading
``error.__context__`` raised AttributeError, a raise inside a handler
recorded no context, its frames were dropped, and an uncaught one printed
only its last line. Builtin exceptions could not assign or delete these
members at all. The instance now holds a native exception object for that
state in the payload owner its class reserves, so, as in CPython, an
exception base conflicts with an int, float, str or tuple base.
"""
from __future__ import annotations

import re
import subprocess
import sys
import textwrap

import pytest


ATTRIBUTES = textwrap.dedent(
    """\
    class MyError(ValueError):
        pass


    class Plain(Exception):
        def __init__(self, a, b):
            super().__init__(a)
            self.b = b


    def show(label, error):
        print(label, type(error).__name__, repr(error.__context__), repr(error.__cause__),
              error.__suppress_context__, error.__traceback__ is not None, error.args)


    for make in (lambda: ValueError("v"), lambda: MyError("m"), lambda: Plain(1, 2)):
        try:
            raise make()
        except Exception as error:
            show("plain", error)
        try:
            try:
                raise KeyError("inner")
            except KeyError:
                raise make()
        except Exception as error:
            show("context", error)
        try:
            try:
                raise MyError("inner")
            except MyError as inner:
                raise make() from inner
        except Exception as error:
            show("cause", error)
        try:
            raise make() from None
        except Exception as error:
            show("from-none", error)


    def attempt(label, action):
        try:
            print(label, action())
        except Exception as error:
            print(label, type(error).__name__, error)


    for e in (ValueError("v"), MyError("m")):
        k = MyError("k")

        def set_context():
            e.__context__ = k
            return repr(e.__context__), e.__suppress_context__

        def set_cause():
            e.__cause__ = k
            return repr(e.__cause__), e.__suppress_context__

        def set_cause_none():
            e.__cause__ = None
            return repr(e.__cause__), e.__suppress_context__

        def set_suppress():
            e.__suppress_context__ = False
            return e.__suppress_context__

        def bad_suppress():
            e.__suppress_context__ = 1

        def bad_context():
            e.__context__ = 5

        def bad_cause():
            e.__cause__ = "x"

        def del_context():
            del e.__context__

        def del_cause():
            del e.__cause__

        def del_traceback():
            del e.__traceback__

        def del_suppress():
            del e.__suppress_context__

        def set_tb_none():
            e.__traceback__ = None
            return e.__traceback__

        def bad_tb():
            e.__traceback__ = 3

        def with_tb():
            return e.with_traceback(None) is e

        def bad_with_tb():
            return e.with_traceback("tb")

        for label, action in (("context", set_context), ("cause", set_cause),
                              ("cause-none", set_cause_none), ("suppress", set_suppress),
                              ("bad-suppress", bad_suppress), ("bad-context", bad_context),
                              ("bad-cause", bad_cause), ("del-context", del_context),
                              ("del-cause", del_cause), ("del-traceback", del_traceback),
                              ("del-suppress", del_suppress), ("tb-none", set_tb_none),
                              ("bad-tb", bad_tb), ("with-tb", with_tb),
                              ("bad-with-tb", bad_with_tb)):
            attempt(type(e).__name__ + "-" + label, action)


    # The state needs the instance's payload owner, as an int or str value
    # does: CPython's PyBaseExceptionObject layout conflicts with theirs.
    for base in (int, str):
        try:
            class Both(Exception, base):
                pass
        except TypeError as error:
            print(base.__name__, "TypeError", error)
    """
)

UNCAUGHT = textwrap.dedent(
    """\
    class MyError(ValueError):
        pass


    def inner():
        raise MyError("inner")


    def middle():
        try:
            inner()
        except MyError as error:
            raise KeyError("middle") from error


    def outer():
        try:
            middle()
        except KeyError:
            raise MyError("outer")


    outer()
    """
)

# CPython 3.15 underlines the failing expression of a call frame with a
# line of carets; the native traceback has no column positions to draw it.
_CARETS = re.compile(r"^ *[~^]+ *$")


def _run_both(tmp_path, name, program):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program)
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    return expected, native


@pytest.mark.integration
def test_exception_state_attributes_match_cpython_natively(tmp_path):
    expected, native = _run_both(tmp_path, "state", ATTRIBUTES)
    assert expected.returncode == 0, expected.stderr
    assert "context MyError KeyError('inner') None False True ('m',)" in expected.stdout
    assert native.returncode == 0, native.stderr
    assert native.stdout == expected.stdout


@pytest.mark.integration
def test_uncaught_user_exception_prints_its_chain(tmp_path):
    expected, native = _run_both(tmp_path, "uncaught", UNCAUGHT)
    assert expected.returncode == 1
    reference = "".join(line for line in expected.stderr.splitlines(keepends=True)
                        if not _CARETS.match(line))
    assert "The above exception was the direct cause" in reference
    assert "During handling of the above exception" in reference
    assert (native.returncode, native.stdout, native.stderr) == (1, "", reference)
