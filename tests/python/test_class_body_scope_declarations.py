"""A class body's ``global`` and ``nonlocal`` declarations.

Python resolves a name the class body declares ``global`` or ``nonlocal`` in
the class scope to its owner: the class body binds and reads the module
global or the enclosing function's cell, and the class namespace never holds
it. Methods, lambda bodies and comprehension bodies skip the class scope, so
the declaration does not reach them. class_body_statements rejected every
declaration. It now runs a statement that binds such a name -- or, when a
function encloses the class, reads a ``global`` one -- as a hidden function
that repeats the declaration and binds the name plainly.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.class_body_statements import run_call_parts
from pcc.frontends.python.codegen.hoist_boxing import GLOBAL_READ


PROGRAM = r'''
counter = 0
label = "module label"
temp = "temp"


def f(value):
    return "module f " + str(value)


class Counted:
    global counter
    counter += 1
    for step in range(3):
        counter += step
    seen = counter
    if counter > 2:
        global label
        label = "set by class"


class Deleter:
    global temp
    del temp


class Pair:
    global left
    left, right = 1, 2


class Importer:
    global math_alias
    import math as math_alias


def outer():
    def f(value):
        return "outer f " + str(value)

    hits = 0

    class Inner:
        global f
        first = f(1)

        def method(self):
            return f(2)

    class Tally:
        nonlocal hits
        hits += 1
        if hits:
            hits += 10
        total = hits
        doubled = [hits * 2 for _ in range(2)]

    return Inner, Tally, hits, f


def readers(f):
    class Reader:
        global f
        both = [f(5), [f for _ in range(1)]]

        def default(self, call=f):
            return call(6)

    return Reader.both, Reader().default()


def make_global():
    class Maker:
        global made

        def made(self):
            return "made"
        made_alias = made
    return Maker


def main():
    print(counter, label, Counted.seen, Counted.step, hasattr(Counted, "counter"), hasattr(Counted, "label"))
    print("temp" in globals(), hasattr(Deleter, "temp"), left, Pair.right, hasattr(Pair, "left"))
    print(math_alias.floor(2.5), hasattr(Importer, "math_alias"))
    inner, tally, hits, local_f = outer()
    print(inner.first, inner().method(), local_f(3))
    print(tally.total, tally.doubled, hits, hasattr(tally, "hits"))
    print(readers("argument"))
    maker = make_global()
    print(made(None), maker.made_alias(None), hasattr(maker, "made"))


main()
'''

EXPECTED = (
    "4 set by class 4 2 False False\n"
    "False False 1 2 False\n"
    "2 False\n"
    "module f 1 outer f 2 outer f 3\n"
    "11 [22, 22] 11 False\n"
    "(['module f 5', ['argument']], 'module f 6')\n"
    "made made False\n"
)


def _lift(source):
    from pcc.frontends.python.py_lift import parse_and_lift
    return parse_and_lift(source, "declared.py", "declared")


def _class(node_body, name):
    for stmt in node_body:
        if isinstance(stmt, pa.ClassDef) and stmt.name == name:
            return stmt
        if isinstance(stmt, pa.FuncDef):
            found = _class(stmt.body, name)
            if found is not None:
                return found
    return None


def _runs(body):
    functions = {stmt.name: stmt for stmt in body if isinstance(stmt, pa.FuncDef)}
    out = []
    for stmt in body:
        parts = run_call_parts(stmt)
        if parts is not None:
            out.append((functions[parts[0]], parts[1]))
    return out


def test_program_matches_cpython():
    ran = subprocess.run([sys.executable, "-c", PROGRAM], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout == EXPECTED


def test_module_level_binding_runs_with_the_declaration():
    body = _class(_lift(PROGRAM).body, "Counted").body
    assert not any(isinstance(stmt, (pa.Global, pa.Nonlocal)) for stmt in body)
    runs = _runs(body)
    # ``counter += 1``, the ``for`` and the ``if`` run as functions; the
    # declared names are not class names, ``step`` is.
    assert [names for _function, names in runs] == [(), ("step",), ()]
    heads = [function.body[0] for function, _names in runs]
    assert [type(head).__name__ for head in heads] == ["Global", "Global", "Global"]
    assert heads[0].names == ("counter",)
    assert heads[1].names == ("counter",)
    assert heads[2].names == ("label",)
    # ``seen = counter`` stays a class_gen event at module level: its lookup
    # already reaches the module global.
    assert any(isinstance(stmt, pa.Assign) and stmt.targets[0].ident == "seen" for stmt in body)


def test_function_level_global_read_skips_the_enclosing_function():
    body = _class(_lift(PROGRAM).body, "Inner").body
    assert _runs(body) == []
    first = next(stmt for stmt in body if isinstance(stmt, pa.Assign) and stmt.targets[0].ident == "first")
    callee = first.value.func
    assert callee.func.ident == GLOBAL_READ and callee.args[0].value == "f"
    # The method keeps its ordinary lookup of the enclosing ``f``.
    assert any(isinstance(stmt, pa.FuncDef) and stmt.name == "method" for stmt in body)


def test_nonlocal_is_declared_only_where_the_class_binds_it():
    body = _class(_lift(PROGRAM).body, "Tally").body
    runs = _runs(body)
    heads = [function.body[0] for function, _names in runs]
    assert [type(head).__name__ for head in heads] == ["Nonlocal", "Nonlocal"]
    assert [head.names for head in heads] == [("hits",), ("hits",)]
    # Reads alone resolve through the enclosing scopes to the same cell.
    assert any(isinstance(stmt, pa.Assign) and stmt.targets[0].ident == "total" for stmt in body)


@pytest.mark.parametrize("source,message", (
    ("def outer():\n    class C:\n        global f\n        f = 1; f = [f] + [f for _ in range(1)]\n",
     "nested scope"),
    ("def outer(f):\n    class C:\n        if f:\n            f = 1\n        class D(f):\n            pass\n",
     "may|only the running program knows"),
    ("class C:\n    global g\n    class g:\n        pass\n",
     "binds a name the class declares"),
))
def test_unmodelled_declaration_shapes_fail_closed(source, message):
    from pcc.frontends.python.py_lift import LiftError
    with pytest.raises(LiftError, match="NotImplementedError: class-body statement.*" + message):
        _lift(source)


def test_module_level_lambda_and_comprehension_reads_are_exact():
    # Without an enclosing function every lookup of ``f`` reaches the global.
    _lift("class C:\n    global f\n    x = [f] + [f for _ in range(1)]\n    y = lambda: f\n")


@pytest.mark.integration
def test_declarations_match_cpython_natively(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "declared.py"
    source.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / "declared"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, env=environment)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert ran.stdout == EXPECTED
