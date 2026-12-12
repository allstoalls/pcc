"""The traceback module, sys.exc_info and sys.exception work on pcc's
traceback objects as on CPython's, no-libpython.

Reading ``__traceback__`` twice gives the same object, and the handled
exception's traceback is the one sys.exc_info returns. Assigning a
traceback object, directly or with ``with_traceback``, makes it the
exception's traceback: it reads back, formats, and frames recorded later
are prepended to it, so ``raise X.with_traceback(tb)`` keeps ``tb`` as the
next entry. ``with_traceback(None)`` clears it. extract_tb, walk_tb,
format_tb, format_exception (chains, limits, chain=False, notes),
format_exception_only, print_exception, format_exc and print_exc with
arguments, StackSummary, FrameSummary and TracebackException give
CPython's text, caret lines included.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

PROGRAM = textwrap.dedent(
    """
    import io
    import os
    import sys
    import traceback


    def clean(text):
        return text.replace(os.path.abspath(__file__), "FILE").replace(__file__, "FILE")


    def inner(x):
        return 1 // x


    def middle(x):
        return inner(x) + 1


    def outer(x):
        try:
            return middle(x)
        except ZeroDivisionError as exc:
            raise ValueError("wrapped") from exc


    def catch(fn, *args):
        try:
            fn(*args)
        except Exception as exc:
            return exc
        return None


    def section(name):
        print("==", name)


    def info():
        section("exc_info")
        try:
            inner(0)
        except ZeroDivisionError:
            t, v, tb = sys.exc_info()
            print(t.__name__, v, type(tb).__name__, tb is v.__traceback__, sys.exception() is v)
            print(v.__traceback__ is v.__traceback__)
        print(sys.exc_info())


    def attributes():
        section("attributes")
        e = catch(middle, 0)
        tb = e.__traceback__
        seen = []
        while tb is not None:
            seen.append((tb.tb_frame.f_code.co_name, tb.tb_lineno))
            tb = tb.tb_next
        print(seen)
        print([(f.name, f.lineno, f.line) for f in traceback.extract_tb(e.__traceback__)])
        print([(f.f_code.co_name, lineno) for f, lineno in traceback.walk_tb(e.__traceback__)])


    def assign():
        section("assign")
        e = catch(middle, 0)
        other = catch(inner, 0)
        tb = other.__traceback__
        e.__traceback__ = tb
        print(e.__traceback__ is tb)
        print([clean(line) for line in traceback.format_tb(e.__traceback__)])
        e2 = e.with_traceback(None)
        print(e2 is e, e.__traceback__)
        print(traceback.format_exception(e))
        try:
            raise e
        except ZeroDivisionError as again:
            print([clean(line) for line in traceback.format_tb(again.__traceback__)])
        other2 = catch(inner, 0)
        keep = other2.__traceback__
        try:
            raise ValueError("re").with_traceback(keep)
        except ValueError as v:
            print(v.__traceback__.tb_next is keep)
            print([f.name for f in traceback.extract_tb(v.__traceback__)])


    def formats():
        section("formats")
        e = catch(outer, 0)
        print(clean("".join(traceback.format_exception(e))))
        print(clean("".join(traceback.format_exception(type(e), e, e.__traceback__))))
        print(clean("".join(traceback.format_exception(e, chain=False))))
        print(clean("".join(traceback.format_exception(e, limit=1))))
        print(traceback.format_exception_only(e))
        print(traceback.format_exception_only(type(e), e))
        buf = io.StringIO()
        traceback.print_exception(e, file=buf)
        print(clean(buf.getvalue()) == clean("".join(traceback.format_exception(e))))
        try:
            outer(0)
        except ValueError:
            print(clean(traceback.format_exc(limit=1)))
            print(clean(traceback.format_exc(chain=False)))
            buf = io.StringIO()
            traceback.print_exc(file=buf)
            print(clean(buf.getvalue()) == clean(traceback.format_exc()))
        n = catch(inner, 0)
        n.add_note("a note")
        print(clean("".join(traceback.format_exception(n))))
        print(traceback.format_exception_only(n))
        print(traceback.format_exception(None, None, None) if False else traceback.format_exception_only(None))


    def summaries():
        section("summaries")
        e = catch(middle, 0)
        stack = traceback.extract_tb(e.__traceback__)
        print(type(stack).__name__, len(stack))
        print([clean(s) for s in stack.format()])
        print([clean(s) for s in traceback.format_list(stack)])
        fs = stack[-1]
        print(fs.name, fs.lineno, fs.line, clean(fs.filename), list(fs)[1:], repr(fs).replace(fs.filename, "FILE"))
        te = traceback.TracebackException.from_exception(e)
        print(te.exc_type_str, str(te), te.stack[0].name)
        print(clean("".join(te.format())))
        print(list(te.format_exception_only()))
        print(traceback.FrameSummary("f.py", 3, "fn", line="x = 1").line)


    info()
    attributes()
    assign()
    formats()
    summaries()
    """
)


@pytest.mark.integration
def test_traceback_module_matches_cpython_natively(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "tb_module.py"
    binary = tmp_path / "tb_module.out"
    source.write_text(PROGRAM)
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    assert "ZeroDivisionError division by zero traceback True True" in expected.stdout
    assert "['assign', 'catch', 'inner']" in expected.stdout
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert native.returncode == 0, native.stderr
    assert native.stdout == expected.stdout
