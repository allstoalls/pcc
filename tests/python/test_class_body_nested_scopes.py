"""A scope nested in a class body does not see the class body's bindings.

"The scope of names defined in a class block is limited to the class
block; it does not extend to the code blocks of methods. This includes
comprehensions and generator expressions" (Language Reference 4.2.2,
"Resolution of names"). A lambda is a code block of its own as well. A
comprehension's outermost iterable and a lambda's defaults are evaluated
in the class block, so they do see its bindings.

pcc emits a class body with the body's bindings in the code generator's
environment, and a comprehension, generator expression or lambda written
there used to read them: ``[x for _ in range(2)]`` gave the class's x.
class_body_scope.py restores the enclosing scope's bindings while such a
scope is emitted.
"""
from __future__ import annotations

import re
import textwrap

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen import layer1
from pcc.frontends.python.py_lift import parse_and_lift
from tests.python.owned_regression_support import (
    assert_owned_program,
    assert_reference_program,
    explicit_owned_runtime,
)


PROGRAM = textwrap.dedent('''\
    x = "module"
    n = 5


    def size(value):
        return len(value)


    class C:
        x = "class"
        n = 2
        vals = [x for _ in range(2)]
        firsts = [y for y in [x]]
        squares = [i * i for i in range(n)]
        pairs = {k: x for k in (1, 2)}
        gen = tuple(x for _ in range(2))
        total = sum(1 for _ in range(n))
        f = lambda: x
        g = lambda value=x: value

        def len(value):
            return -1

        sizes = [len(v) for v in ("a", "bc")]
        outer_sizes = [size(v) for v in ("a", "bc")]


    def outer():
        y = "outer"

        class D:
            y = "class"
            vals = [y for _ in range(1)]
            f = lambda: y
            g = tuple(y for _ in range(1))

        return D


    print(C.vals, C.firsts, C.squares, C.pairs)
    print(C.gen, C.total, C.f(), C.g())
    print(C.sizes, C.outer_sizes)
    D = outer()
    print(D.vals, D.f(), D.g)
    print("CLASS_BODY_SCOPES_OK")
''')

EXPECTED = (
    "['module', 'module'] ['class'] [0, 1] {1: 'module', 2: 'module'}\n"
    "('module', 'module') 2 module class\n"
    "[1, 2] [1, 2]\n"
    "['outer'] outer ('outer',)\n"
    "CLASS_BODY_SCOPES_OK\n"
)


def test_class_body_nested_scopes_compile_natively():
    typed = type_infer.infer_module(
        parse_and_lift(PROGRAM, "class_body_scopes.py", "class_body_scopes"),
    )
    codegen = layer1.L1CodeGen(
        typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="off",
    )
    text = str(codegen.generate(typed))
    for match in re.finditer(r"^define [^\n]*@([\w.$]+)\([^\n]*\{\n(.*?)^\}", text, re.M | re.S):
        assert "strict.nolib.stub:" not in match.group(2), match.group(1)
        assert not re.search(r"\bcall [^\n]*@py_cpy_", match.group(2)), match.group(1)


def test_class_body_nested_scopes_reference_program(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_class_body_nested_scopes_native(python_program_compiler, request,
                                         explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime, capfd)
