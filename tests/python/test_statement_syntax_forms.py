"""Statement forms CPython accepts, read by the compiler's parser and by exec's.

Both run here without a build and are compared with CPython's exec.
"""
from __future__ import annotations

import pytest

from tests.python import parser_tree_as_ast
from tests.python.host_evaluator import run_exec

_FORMS = {
    "comments between decorators": """
def add(n):
    def wrap(f):
        return lambda: f() + n
    return wrap

@add(1)
# A comment, and a blank line.

@add(20)
    # An indented comment.
@add(300)
def result(): return 4000
r = result()
""",
    "except without parentheses": """
r = []
for value in ("x", None, "3"):
    try:
        r.append(int(value))
    except ValueError, TypeError:
        r.append("bad")
    except KeyError,:
        r.append("unreachable")
""",
    "del with a trailing comma": """
a = b = c = 1
del a,
del b, c,
r = sorted(name for name in ("a", "b", "c") if name in globals())
""",
}


@pytest.mark.parametrize("name", sorted(_FORMS))
def test_form_matches_cpython(name):
    expected, found, compiled = {}, {}, {}
    exec(_FORMS[name], expected)
    run_exec((_FORMS[name], found), {})
    parser_tree_as_ast.run(_FORMS[name], compiled)
    assert found["r"] == compiled["r"] == expected["r"]
