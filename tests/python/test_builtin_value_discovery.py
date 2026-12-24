"""Builtin wrapper discovery distinguishes assignment targets from reads.

A name read at value position requests its builtin wrapper; an assignment
target does not. A module-level binding of a builtin's name does request
it: while the binding is unbound, a read of the name falls back to the
builtin (Language Reference 4.2.2), so the module keeps the wrapper as that
fallback. Inside a function the same statements bind locals and request
only what they read.
"""

import pytest

from pcc.frontends.python import py_ast, py_lift, py_parse


_CASES = [
    # (source, names it reads at value position, builtin names a module-level
    #  copy binds: those are the fallback of a read while unbound)
    ("id = 0", (), ("id",)),
    ("class Compiler:\n    id = 'gcc'", (), ()),
    ("def function():\n    id = 0", (), ()),
    ("id: int = 0", (), ("id",)),
    ("id: int", (), ("id",)),
    ("id, len = values", (), ("id", "len")),
    ("(id, [len, *ord]) = values", (), ("id", "len", "ord")),
    ("builtins.id = value", (), ()),
    ("obj.id = value", (), ()),
    ("obj[id] = value", ("id",), ()),
    ("obj[id:len] = value", ("id", "len"), ()),
    ("id.member = value", ("id",), ()),
    ("builtins.id.member = value", ("id",), ()),
    ("obj[builtins.id] = value", ("id",), ()),
    ("id = id", ("id",), ("id",)),
    ("id: int = id", ("id",), ("id",)),
    ("first = id = 0", (), ("id",)),
    ("first = second = id = 0", (), ("id",)),
    ("first = id = len", ("len",), ("id",)),
    ("first = (id := len)", ("len",), ("id",)),
    ("obj[(id := len)] = value", ("len",), ("id",)),
    ("id += value", ("id",), ("id",)),
    ("builtins.id += value", ("id",), ()),
    ("def function(argument=id):\n    pass", ("id",), ()),
    ("function = lambda argument=id: argument", ("id",), ()),
    ("@id\ndef function():\n    pass", ("id",), ()),
    ("from builtins import id", ("id",), ("id",)),
    ("value = builtins.id", ("id",), ()),
    ("value = id()", (), ()),
    ("obj[id()] = value", (), ()),
    ("value = function(id)", ("id",), ()),
    # This pass distinguishes positions, not scopes; reads stay conservative.
    ("class Compiler:\n    id = 'gcc'\n    value = id", ("id",), ()),
]


def _requested(source):
    """The builtin wrappers lifting ``source`` injects, in order; the
    module's own statements must follow them unchanged."""
    source += "\n"
    filename = "<builtin-discovery>"
    raw = py_lift.lift_module(
        py_parse.parse(source, filename=filename), filename, "discovery",
    )
    finished = py_lift.parse_and_lift(source, filename, "discovery")
    injected = []
    for stmt in finished.body:
        if not (isinstance(stmt, py_ast.FuncDef) and stmt.span.file == "<pcc-builtins>"):
            break
        injected.append(stmt.name)
    assert finished.body[len(injected):] == raw.body
    return injected


def _expected(names):
    if not names:
        return []
    return (["__pcc_builtin_exactly_one"]
            + ["__pcc_builtin_value_" + name for name in sorted(names)])


@pytest.mark.parametrize("source, names, bound", _CASES)
def test_assignment_targets_do_not_request_builtin_values(source, names, bound):
    body = "".join("    " + line + "\n" for line in source.splitlines())
    assert _requested("def outer():\n" + body) == _expected(set(names))


@pytest.mark.parametrize("source, names, bound", _CASES)
def test_module_bindings_request_their_builtin_fallbacks(source, names, bound):
    assert _requested(source) == _expected(set(names) | set(bound))


@pytest.mark.parametrize("source,imported", [
    ("value = sentinel('A')", True),
    ("def function():\n    return sentinel", True),
    ("def function(argument=sentinel):\n    pass", True),
    ("sentinel = object()\nvalue = sentinel", False),
    ("def function():\n    sentinel = object()\n    return sentinel", False),
    ("def function(sentinel):\n    return lambda: sentinel", False),
    ("function = lambda sentinel: sentinel", False),
    ("function = lambda sentinel=sentinel: sentinel", True),
    ("def function(values):\n    for sentinel in values:\n        print(sentinel)", False),
    ("class Owner:\n    sentinel = object()\n    def method(self, value=sentinel):\n        return value", False),
    ("class Owner:\n    first = sentinel\n    sentinel = object()", True),
    ("class Owner:\n    sentinel = object()\n    def method(self):\n        return sentinel", True),
    ("class Owner:\n    sentinel = object()\n    function = lambda: sentinel", True),
    ("class Owner:\n    if flag:\n        sentinel = object()\n    value = sentinel", True),
    ("class Owner:\n    sentinel = object()\n    del sentinel\n    value = sentinel", True),
])
def test_builtin_classes_written_in_python_are_imported_for_global_reads(source, imported):
    module = py_lift.parse_and_lift(source + "\n", "<builtin-discovery>", "discovery")
    found = [statement for statement in module.body
             if isinstance(statement, py_ast.ImportFrom) and statement.module == "_pcc_sentinel"]
    assert bool(found) == imported
