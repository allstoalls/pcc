"""A builtin's name is an ordinary name: any binding of it hides the builtin.

Python resolves a name in the innermost scope that binds it, then in the
module's globals, then in builtins (Language Reference 4.2.2, "Resolution of
names"). A def, class, import or walrus target at module level binds the
name for every later read; a parameter or assignment binds it for the whole
function. Names bound in a class block are not visible in its methods or
comprehensions. pcc recognizes calls such as ``range(n)`` in a for loop,
``enumerate(xs)``, ``print(...)``, ``type(x).__name__`` and
``isinstance(x, int)`` and lowers them natively; each recognizer must first
ask whether the name still means the builtin.

Calls that the language itself performs are not name lookups: an f-string
field formats through format() and a ``!r`` conversion through repr()
(Language Reference, "f-strings"), whatever the module binds to those
names. pcc writes such calls into the AST itself (``Call.builtin_callee``),
and so do its zip-loop normalization and the dataclass methods it generates;
none of them may resolve through the program's bindings.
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


MODULE_BINDINGS = textwrap.dedent('''\
    def early():
        return len([1, 2, 3])


    print(early())


    def len(value):
        return 42


    print(len([1]))
    print(early())

    from math import fabs as abs

    print(abs(-2))


    class list:
        def __init__(self, value):
            self.value = value


    print(list("ab").value)


    def range(n):
        return [n * 10]


    for i in range(2):
        print(i)
    print([x for x in range(3)])


    def enumerate(seq):
        return [(item, "e") for item in seq]


    for first, second in enumerate("ab"):
        print(first, second)
    if (pow := lambda a, b: "walrus " + str(a)):
        print(pow(2, 3))
    print("MODULE_BINDINGS_OK")
''')

MODULE_BINDINGS_EXPECTED = (
    "3\n42\n42\n2.0\nab\n20\n[30]\na e\nb e\nwalrus 2\nMODULE_BINDINGS_OK\n"
)

LOCAL_BINDINGS = textwrap.dedent('''\
    class Ctx:
        def __init__(self, name):
            self.name = name

        def __enter__(self):
            return "entered " + self.name

        def __exit__(self, *exc):
            return False


    def by_param(len):
        return len("abc")


    def by_local():
        range = lambda n: ["local", n]
        return [x for x in range(2)]


    def by_print(print):
        print("routed")


    def by_enumerate(enumerate):
        out = []
        for first, second in enumerate("xy"):
            out.append(first + second)
        return out


    def by_type(type, value):
        return type(value).__name__


    def by_isinstance(isinstance, value):
        if isinstance(value, int):
            return "narrowed " + str(value)
        return "plain"


    def by_pow(pow):
        n = 7
        return pow(n, 2)


    def by_set(set):
        return set([3, 3])


    def by_sum(rows, sum):
        rows.sort(key=lambda row: sum(row))
        return rows


    def by_super(super):
        return super()


    def by_open(open):
        with open("unused") as handle:
            return handle


    class Scope:
        def len(value):
            return -1

        sizes = [len(v) for v in ("a", "bc")]

        def size(self, value):
            return len(value)


    print(by_param(lambda value: "param " + value))
    print(by_local())
    seen = []
    by_print(seen.append)
    print(seen)
    print(by_enumerate(lambda text: [(c, c.upper()) for c in text]))
    print(by_type(lambda value: str, 3))
    print(by_isinstance(lambda value, kind: True, "s"))
    print(by_pow(lambda a, b: a - b))
    print(by_set(lambda items: len(items)))
    print(by_sum([[1, 1], [3, -5]], lambda row: row[0]))
    print(by_super(lambda: "custom super"))
    print(by_open(Ctx))
    print(Scope.sizes, Scope().size("abc"))
    print("LOCAL_BINDINGS_OK")
''')

LOCAL_BINDINGS_EXPECTED = (
    "param abc\n['local', 2]\n['routed']\n['xX', 'yY']\nstr\nnarrowed s\n5\n2\n"
    "[[1, 1], [3, -5]]\ncustom super\nentered unused\n[1, 2] 3\n"
    "LOCAL_BINDINGS_OK\n"
)

SYNTHESIZED_CALLS = textwrap.dedent('''\
    from dataclasses import dataclass


    def format(value, spec=""):
        return "module format"


    def repr(value):
        return "module repr"


    def len(value):
        return 0


    def min(*values):
        return -1


    def range(n):
        return []


    @dataclass
    class Point:
        x: int
        label: str


    def fmt(format):
        return f"{7:03d}|{format}|{'q'!r}"


    class Box:
        def max(self):
            return "method"

        def biggest(self, a, b):
            return max(a, b)


    for a, b in zip([1, 2], "xy"):
        print(a, b)
    print(Point(1, "p"))
    print(Point(1, "p") == Point(1, "p"))
    print(f"{3.5:>6}|{'s'!r}")
    print(fmt("param"))
    print(Box().biggest(3, 9))
    print("SYNTHESIZED_CALLS_OK")
''')

SYNTHESIZED_CALLS_EXPECTED = (
    "1 x\n2 y\nPoint(x=1, label='p')\nTrue\n   3.5|'s'\n007|param|'q'\n9\n"
    "SYNTHESIZED_CALLS_OK\n"
)

CASES = {
    "module": (MODULE_BINDINGS, MODULE_BINDINGS_EXPECTED),
    "local": (LOCAL_BINDINGS, LOCAL_BINDINGS_EXPECTED),
    "synthesized": (SYNTHESIZED_CALLS, SYNTHESIZED_CALLS_EXPECTED),
}


def _functions(text: str) -> dict[str, str]:
    return {
        match.group(1): match.group(2)
        for match in re.finditer(
            r"^define [^\n]*@([\w.$]+)\([^\n]*\{\n(.*?)^\}", text, re.M | re.S,
        )
    }


@pytest.mark.parametrize("case", sorted(CASES))
def test_rebound_builtin_names_compile_natively(case):
    source = CASES[case][0]
    module = "builtin_rebinding_" + case
    typed = type_infer.infer_module(parse_and_lift(source, module + ".py", module))
    codegen = layer1.L1CodeGen(
        typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="off",
    )
    functions = _functions(str(codegen.generate(typed)))
    assert functions
    for name, body in functions.items():
        assert "strict.nolib.stub:" not in body, name
        assert not re.search(r"\bcall [^\n]*@py_cpy_", body), name


@pytest.mark.parametrize("case", sorted(CASES))
def test_rebound_builtin_names_reference_program(case, tmp_path):
    program, expected = CASES[case]
    assert_reference_program(program, expected, tmp_path)


@pytest.mark.integration
@pytest.mark.parametrize("case", sorted(CASES))
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_rebound_builtin_names_native(case, python_program_compiler, request,
                                      explicit_owned_runtime, tmp_path, capfd):
    program, expected = CASES[case]
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(program, expected, tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime, capfd)
