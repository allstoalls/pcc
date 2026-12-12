"""Every frame an exception passes through is in its traceback, with the
name CPython's code object reports, no-libpython.

An error raised by an operation with no span of its own (a zero divisor,
a failed conversion) records its frame at the innermost expression or
statement being lowered. Errors that leave a runtime call parked in a
slot (getattr, next, await, yield from) or that end a for loop record
the frame where they propagate. A hoisted nested def or lambda is named
``inner`` or ``<lambda>``, not its emitted symbol.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

PROGRAM = textwrap.dedent(
    """
    def frames(exc):
        out = []
        tb = exc.__traceback__
        while tb is not None:
            out.append((tb.tb_frame.f_code.co_name, tb.tb_lineno))
            tb = tb.tb_next
        return out


    def f_div(x):
        return 1 // x


    def f_mod(x):
        return 5 % x


    def f_tdiv(x):
        y = 1 / x
        return y


    def f_next(it):
        return next(it)


    def f_getattr(o):
        return getattr(o, "nope")


    class Ctx:
        def __enter__(self):
            raise KeyError("enter")

        def __exit__(self, *a):
            return False


    def f_with(_):
        with Ctx():
            pass


    def gen():
        yield 1
        raise IndexError("gen")


    def f_yield_from(_):
        def outer():
            yield from gen()
        return list(outer())


    def f_for(_):
        total = 0
        for v in gen():
            total += v
        return total


    class It:
        def __init__(self):
            self.n = 0

        def __iter__(self):
            return self

        def __next__(self):
            self.n += 1
            if self.n > 1:
                raise ValueError("it")
            return self.n


    def f_native_for(_):
        total = 0
        for v in It():
            total += v
        return total


    def f_lambda(x):
        g = lambda y: 1 // y
        return g(x)


    def f_nested(x):
        def inner(y):
            return [][y]
        return inner(x)


    async def aw_inner():
        raise OSError("aw")


    async def aw_outer():
        await aw_inner()


    def f_await(_):
        aw_outer().send(None)


    cases = [
        (f_div, 0), (f_mod, 0), (f_tdiv, 0), (f_next, iter([])), (f_getattr, 1),
        (f_with, 0), (f_yield_from, 0), (f_for, 0), (f_native_for, 0),
        (f_lambda, 0), (f_nested, 3), (f_await, 0),
    ]
    for fn, arg in cases:
        try:
            fn(arg)
        except BaseException as exc:
            print(fn.__name__, type(exc).__name__, frames(exc))
    try:
        1 / 0
    except ZeroDivisionError as exc:
        print("module", frames(exc))
    """
)


@pytest.mark.integration
def test_traceback_frames_match_cpython_natively(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "tb_frames.py"
    binary = tmp_path / "tb_frames.out"
    source.write_text(PROGRAM)
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    assert "f_div ZeroDivisionError [('<module>', 114), ('f_div', 12)]" in expected.stdout
    assert (
        "f_lambda ZeroDivisionError [('<module>', 114), ('f_lambda', 86), ('<lambda>', 85)]"
        in expected.stdout
    )
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert native.returncode == 0, native.stderr
    assert native.stdout == expected.stdout
