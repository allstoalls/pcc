"""PEP 3134 implicit ``__context__`` chaining, no-libpython (both runtime tiers).

When a new exception is raised inside an ``except`` handler, CPython sets the
new exception's ``__context__`` to the exception being handled (implicit
chaining). Handler entry pushes the handled exception on the runtime's
handled-context stack (``py_handled_context_push``) and every handler exit
pops it (``py_handled_context_pop``); ``py_raise`` sets the implicit
``__context__`` from the top of that stack.

Cases covered:
  - new exception raised inside a handler -> __context__ is the handled exc
  - ``raise Y from Z`` still sets __context__ (CPython flips __suppress_context__
    only; __context__ is still populated)
  - ``raise e`` re-raising the SAME caught exception by name must NOT set
    __context__ to itself (self-cycle guard)
  - raising with no active handler leaves __context__ as None
"""
from __future__ import annotations

import inspect
import re
import subprocess
import sys
import textwrap

import pytest

PROGRAM = textwrap.dedent("""
    def main() -> None:
        # 1. implicit chaining: a new exception raised inside a handler.
        try:
            try:
                raise ValueError("v")
            except ValueError:
                raise KeyError("k")
        except KeyError as k:
            print(type(k.__context__).__name__)
        # 2. explicit `raise ... from ...` still sets __context__.
        try:
            try:
                raise ValueError("v2")
            except ValueError:
                raise KeyError("k2") from RuntimeError("r")
        except KeyError as k2:
            print(type(k2.__context__).__name__)
            print(type(k2.__cause__).__name__)
        # 3. re-raising the SAME caught exception by name: __context__ must
        #    stay None (no self-reference).
        try:
            try:
                raise TypeError("t")
            except TypeError as e:
                raise e
        except TypeError as e2:
            print(e2.__context__ is e2)
        # 4. raising outside any active handler: __context__ is None.
        try:
            raise IndexError("i")
        except IndexError as e3:
            print(e3.__context__)

    if __name__ == "__main__":
        main()
    """).lstrip()


def test_handler_codegen_scopes_active_context_to_function_boundary():
    """A handled exception must not leak into a later unrelated raise.

    The host compiler's ``list.pop`` masked this bootstrap-only failure.  pcc1
    could miss that mutation and retain an IR value from the completed handler,
    eventually emitting it as a bare cross-function value token.
    """
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python import type_infer
    from pcc.frontends.python.codegen.class_gen import ClassLowering
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.codegen.user_function_lowering import (
        UserFunctionLoweringMixin,
    )

    for lowering in (
        UserFunctionLoweringMixin._emit_user_function,
        ClassLowering._emit_method_body,
    ):
        lowering_source = inspect.getsource(lowering)
        assert "saved_active_handler_excs" in lowering_source
        assert "_active_handler_excs = []" in lowering_source
        assert "_active_handler_excs = saved_active_handler_excs" in lowering_source

    exception_source = inspect.getsource(
        __import__(
            "pcc.frontends.python.codegen.exception_lowering",
            fromlist=["ExceptionLoweringMixin"],
        ).ExceptionLoweringMixin
    )
    assert 'getattr(self, "_active_handler_excs"' not in exception_source
    # Each handler scope binds a new stack whose entry names its owner
    # function, and restores the saved stack on exit; the outer stack is
    # never mutated in place.
    assert "_active_handler_excs.append(" not in exception_source
    assert "self._active_handler_excs = list(saved_active) + [" in exception_source
    assert "(self.current_function, handler_exc, handler_slot)" in exception_source
    assert "self._active_handler_excs = saved_active\n" in exception_source

    source = textwrap.dedent(
        """
        def probe() -> None:
            try:
                raise ValueError("inner")
            except ValueError:
                raise KeyError("wrapped")
            raise RuntimeError("outside")
        """
    ).lstrip()
    ast_mod = parse_and_lift(source, "<handler-stack-probe>", "handler_stack_probe")
    typed = type_infer.infer_module(ast_mod)
    ir_text = str(L1CodeGen(typed, ir_scaffold_mode="on").generate(typed))
    # The except-clause match and the handler body each push a scope node,
    # and each node is popped on its exits. py_raise takes the context from
    # the runtime stack, so the raise outside the handler sees none and no
    # raise sets a context itself.
    nodes = re.findall(r"@py_handled_context_push\(ptr (%[-.\w]+),", ir_text)
    assert len(nodes) == 2, nodes
    for node in nodes:
        assert "@py_handled_context_pop(ptr " + node + ")" in ir_text, node
    assert not any("call " in line and "py_exc_set_context" in line
                   for line in ir_text.splitlines())


@pytest.mark.parametrize("runtime_cc", [None], ids=["port"])
def test_exception_context_chaining_matches_cpython(tmp_path, monkeypatch, runtime_cc):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "exc_ctx.py"
    exe = tmp_path / "exc_ctx.out"
    src.write_text(PROGRAM, encoding="utf-8")
    compile_python(
        str(src), str(exe),
        ir_scaffold_mode="on", backend="self",
    )
    cpython = subprocess.run(
        [sys.executable, str(src)], capture_output=True, text=True, timeout=30,
    ).stdout
    result = subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == cpython
