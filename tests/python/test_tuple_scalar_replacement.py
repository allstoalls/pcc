"""Non-escaping local tuples and read-only list displays live in hidden locals.

Specification: the Python language reference, 6.2.3 (parenthesized forms /
tuple displays: elements are evaluated left to right before the tuple
exists), 6.3.2 (subscriptions), 7.2 (assignment: an unpacking binds its
targets left to right) and 4.2.2 (UnboundLocalError). pcc's
tuple_scalar_replacement rewrites a local bound only to tuple literals of one
arity and read only through constant indexes or unpacking: no tuple is
allocated, and nothing a program can observe changes. The transform tests
pin which locals qualify; the run test compares the result with CPython,
including the shapes that must stay tuples.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python.py_lift import parse_and_lift


def _hidden_names(source: str) -> set[str]:
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(source, "probe.py", "probe"))
    names: set[str] = set()
    pending = list(module.body)
    while pending:
        node = pending.pop()
        ident = getattr(node, "ident", None)
        if isinstance(ident, str) and ident.startswith("__pcc_tuple_"):
            names.add(ident)
        for value in getattr(node, "__dict__", {}).values():
            if isinstance(value, (list, tuple)):
                pending.extend(item for item in value if hasattr(item, "__dict__"))
            elif hasattr(value, "__dict__"):
                pending.append(value)
    return names


def test_a_local_read_only_by_constant_index_is_replaced():
    names = _hidden_names(
        "def f(n: int) -> int:\n"
        "    total = 0\n"
        "    i = 0\n"
        "    while i < n:\n"
        "        pair = (i, 1)\n"
        "        total += pair[1] + pair[-2]\n"
        "        i += 1\n"
        "    return total\n"
    )
    assert names == {"__pcc_tuple_pair_0", "__pcc_tuple_pair_1"}


def test_read_only_sequences_share_fields_through_private_aliases():
    # Python reference 6.2.5, 6.3.2, 7.2: aliases copy the container
    # reference, not the elements. Only element reads can be projected.
    for literal in ("[x, y]", "(x, y)"):
        names = _hidden_names(
            "def f(x, y):\n"
            f"    row = {literal}\n"
            "    copy = row\n"
            "    again = copy\n"
            "    a, b = again\n"
            "    return a, b, row[0], copy[-1]\n"
        )
        assert names == {"__pcc_tuple_row_0", "__pcc_tuple_row_1"}


def test_escape_or_mutation_through_any_alias_keeps_the_allocation():
    for use in (
        "return b", "return b is a", "return id(a)", "return consume(b)",
        "return lambda: b[0]", "def inner(arg=b): return arg[0]",
        "return [b[0] for _ in a]", "a[0] = x", "b[0] += 1", "del a[1]",
        "for a[0] in (1,): pass", "with x as b: pass", "b[1], y = a",
        "b.append(x)", "b = x", "a = [y, x]", "return b[x]", "return b[2]",
        "return locals()", "return sys._getframe().f_locals", "yield a[0]",
    ):
        assert not _hidden_names(
            "def f(x, y):\n    a = [x, y]\n    b = a\n    " + use + "\n"
        ), use
    for body in (
        "print(b[0])\n    a = [x, y]\n    b = a\n    return b[1]",
        "if x: a = [x, y]\n    return a[0]",
        "a = [x, y]\n    if x: b = a\n    return b[0]",
        "a = [x, y]\n    def inner(v=a): return v[0]\n    return inner()",
        "a = [make(), make()]\n    return a[0]",
        "a = [x, y]\n    return a[0], __pcc_tuple_a_1",
    ):
        assert not _hidden_names("def f(x, y):\n    " + body + "\n") - {"__pcc_tuple_a_1"}, body


@pytest.mark.parametrize('binding', [
    'import math as __pcc_tuple_row_0',
    'from math import ceil as __pcc_tuple_row_0',
    'global __pcc_tuple_row_0',
    'def __pcc_tuple_row_0(): pass',
    'try: pass\n    except Exception as __pcc_tuple_row_0: pass',
    'builtins.locals()',
    'get = builtins.vars',
])
def test_implicit_binding_or_frame_observation_preserves_local(binding):
    assert not _hidden_names(
        'def f(x, y):\n    row = [x, y]\n    copy = row\n    '
        + binding + '\n    return copy[0]\n'
    )


def test_with_item_store_is_not_a_read():
    # The source parser currently accepts a simple name after ``as``;
    # the IR also admits a subscript target and must preserve that store.
    from dataclasses import replace
    from pcc.frontends.python.tuple_scalar_replacement import _plan_function

    fd = parse_and_lift(
        "def f(x):\n    a = [1, 2]\n    with x as v: pass\n    return a[1]\n",
        "probe.py", "probe",
    ).body[0]
    assign, context, ret = fd.body
    context = replace(context, items=((context.items[0][0], ret.value),))
    assert not _plan_function(replace(fd, body=(assign, context, ret)))


def test_escaping_or_ambiguous_locals_stay_tuples():
    for body in (
        "    t = (1, 2)\n    return t\n",                       # escapes
        "    t = (1, 2)\n    g = lambda: t[0]\n    return g()\n",  # captured
        "    t = (1, 2)\n    return t[2]\n",                    # IndexError
        "    t = (1, 2)\n    t[0] = 3\n    return 0\n",          # TypeError
        "    t = (1, 2)\n    del t\n    return 0\n",             # deleted
        "    if n:\n        t = (1, 2)\n    return t[0]\n",       # maybe unbound
        "    t = (1, 2)\n    t = (1, 2, 3)\n    return t[0]\n",   # two arities
        "    t = (1, 2)\n    return len(t)\n",                  # other use
        "    t = (1, 2)\n    for t in [(3, 4)]:\n        pass\n    return t[0]\n",
        "    t = (1, 'a')\n    t = ('b', 2)\n    return 0\n",     # mixed types
        "    t = (1, 2)\n    x = locals()\n    return t[0]\n",    # frame view
        "    t = (1, 2)\n    yield t[0]\n",                      # generator
    ):
        assert _hidden_names("def f(n):\n" + body) == set(), body


def test_literal_assignment_discovery_scales_with_ast_not_local_names(monkeypatch):
    from pcc.frontends.python import tuple_scalar_replacement as rewrite

    original_children = rewrite._children
    visits = [0]

    def counted_children(node):
        visits[0] += 1
        return original_children(node)

    monkeypatch.setattr(rewrite, "_children", counted_children)

    def count(size):
        source = "def f():\n" + "".join(
            f"    scalar_{i} = {i}\n" for i in range(size)
        ) + "    return 0\n"
        function = parse_and_lift(source, "probe.py", "probe").body[0]
        visits[0] = 0
        assert rewrite._plan_function(function) == {}
        return visits[0]

    small, large = count(64), count(128)
    assert small > 0
    assert large <= small * 2 + 16, (small, large)


def test_many_candidates_share_one_use_scan(monkeypatch):
    from pcc.frontends.python import tuple_scalar_replacement as rewrite

    children = rewrite._children
    visits = []

    def count(node):
        visits.append(node)
        return children(node)

    monkeypatch.setattr(rewrite, '_children', count)
    previous = 0
    for size in (8, 32, 128):
        source = 'def f(x, y):\n' + ''.join(
            f'    r{i} = [x, y]\n    p{i} = r{i}[0]\n' for i in range(size)
        ) + '    return p0\n'
        fd = parse_and_lift(source, 'probe.py', 'probe').body[0]
        visits.clear()
        assert len(rewrite._plan_function(fd)) == size
        if previous:
            assert len(visits) <= previous * 4 + 16
        previous = len(visits)


def test_escape_in_a_rejected_display_still_invalidates_its_inputs():
    for use in ('b = [a, x]\n    return b', 'b = [x, y]\n    return b[a]',
                'b = a\n    b = [x, y]\n    return b[0], a[0]',
                'b = [x, y]\n    a[0], x = b\n    return b, a[0]'):
        assert not _hidden_names('def f(x, y):\n    a = [x, y]\n    ' + use + '\n'), use


PROGRAM = (
    "def fib(n):\n"
    "    p = (0, 1)\n"
    "    i = 0\n"
    "    while i < n:\n"
    "        p = (p[1], p[0] + p[1])\n"
    "        i += 1\n"
    "    a, b = p\n"
    "    return a, b\n"
    "\n"
    "def boom(x):\n"
    "    if x > 2:\n"
    "        raise ValueError(x)\n"
    "    return x\n"
    "\n"
    "def keeps_old_elements_when_an_element_raises():\n"
    "    seen = []\n"
    "    t = (10, 20)\n"
    "    i = 0\n"
    "    while i < 5:\n"
    "        try:\n"
    "            t = (i, boom(i))\n"
    "        except ValueError:\n"
    "            seen.append((t[0], t[1]))\n"
    "        i += 1\n"
    "    return seen, t[0], t[1]\n"
    "\n"
    "def strings_and_objects():\n"
    "    out = []\n"
    "    for word in ['ab', 'cd', 'ef']:\n"
    "        item = (word, [word, word.upper()])\n"
    "        out.append(item[0] + item[1][1] + str(len(item[-1])))\n"
    "    return out\n"
    "\n"
    "def unpack_into_targets():\n"
    "    store = {}\n"
    "    row = ('k', 7)\n"
    "    key, store['v'] = row\n"
    "    return key, store\n"
    "\n"
    "def maybe_unbound(flag):\n"
    "    if flag:\n"
    "        t = (1, 2)\n"
    "    try:\n"
    "        return t[0]\n"
    "    except UnboundLocalError:\n"
    "        return 'unbound'\n"
    "\n"
    "def item_assignment():\n"
    "    t = (1, 2)\n"
    "    try:\n"
    "        t[0] = 3\n"
    "    except TypeError:\n"
    "        return 'immutable', t[0]\n"
    "    return 'mutated', t[0]\n"
    "\n"
    "def big_ints():\n"
    "    t = (2 ** 70, -1)\n"
    "    total = 0\n"
    "    i = 0\n"
    "    while i < 3:\n"
    "        t = (t[0] + 1, t[1] - 1)\n"
    "        total += t[0] + t[1]\n"
    "        i += 1\n"
    "    return total\n"
    "\n"
    "print(fib(30))\n"
    "print(keeps_old_elements_when_an_element_raises())\n"
    "print(strings_and_objects())\n"
    "print(unpack_into_targets())\n"
    "print(maybe_unbound(True), maybe_unbound(False))\n"
    "print(item_assignment())\n"
    "print(big_ints())\n"
)


@pytest.mark.integration
def test_native_tuple_planner_and_rewrite_match_typed_host_ast(
    tmp_path, monkeypatch, pcc_runtime_archive, compiler_program_compiler,
):
    from pcc.frontends.python import tuple_scalar_replacement as rewrite
    from pcc.frontends.python.pipeline_ast_wire import (
        _read_py_ast_wire, _write_py_ast_wire_v2,
    )
    from pcc.frontends.python.type_infer import infer_module

    typed = tmp_path / "typed.json"
    output = tmp_path / "rewritten.json"
    original = rewrite.scalar_replace_local_tuples
    # Capture the exact inferred input before the pass instead of comparing
    # native and host after both optimizers have already run.
    probe = PROGRAM + '''
def private(x, y):
    row = [x, y]
    other = row
    again = other
    a, b = again
    return row[0], other[-1], a, b

def escapes(x, y):
    row = [x, y]
    other = row
    other[1] = x
    return row[0]
'''
    with monkeypatch.context() as patch:
        patch.setattr(rewrite, "scalar_replace_local_tuples", lambda body: body)
        module = infer_module(parse_and_lift(probe, "probe.py", "probe"))
    _write_py_ast_wire_v2(str(typed), module.body)
    expected = original(module.body)
    assert expected != module.body
    assert set(rewrite._plan_function(module.body[-2])) == {"row", "other", "again"}
    assert not rewrite._plan_function(module.body[-1])
    # An ordinary script does not inherit the compiler's own imports.
    # Supply the same real sources to both pcc0 and pcc1, including the
    # function-local import in pipeline_modes.
    root = Path(__file__).resolve().parents[2]
    for relative in (
        "pcc/driver/paths.py",
        "pcc/frontends/python/pipeline_ast_wire.py",
        "pcc/frontends/python/pipeline_modes.py",
        "pcc/frontends/python/pipeline_pass_config.py",
        "pcc/frontends/python/py_ast.py",
        "pcc/frontends/python/py_ast_contract.py",
        "pcc/frontends/python/tuple_scalar_replacement.py",
    ):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((root / relative).read_bytes())
    source = tmp_path / "native_tuple_rewrite.py"
    binary = tmp_path / "native_tuple_rewrite"
    source.write_text('''import sys
import pcc.frontends.python.pipeline_pass_config
from pcc.frontends.python.pipeline_ast_wire import _read_py_ast_wire, _write_py_ast_wire_v2
from pcc.frontends.python.py_ast import FuncDef
from pcc.frontends.python.tuple_scalar_replacement import _plan_function, scalar_replace_local_tuples

def main():
    body = _read_py_ast_wire(sys.argv[1])
    count = 0
    for fd in body:
        if isinstance(fd, FuncDef):
            count += len(_plan_function(fd))
    print(count)
    _write_py_ast_wire_v2(sys.argv[2], scalar_replace_local_tuples(body))

main()
''', encoding="utf-8")
    compiler_program_compiler(
        str(source), str(binary), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    run = subprocess.run(
        [str(binary), str(typed), str(output)], capture_output=True,
        text=True, timeout=30,
    )
    assert run.returncode == 0, run.stderr
    # The original three plans plus the private three-name alias group.
    assert run.stdout == "6\n"
    assert run.stderr == ""
    assert _read_py_ast_wire(str(output)) == expected


@pytest.mark.integration
def test_private_list_projection_preserves_identity_and_bigints(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "sequence.py"
    source.write_text('''import gc

def read(x, y):
    row = [x, y]
    other = row
    again = other
    x = None
    gc.collect()
    a, b = again
    print(a is row[0], b is other[-1])
    return a

def write(x, y):
    row = [x, y]
    other = row
    other[0] = y
    return row[0]

def count(n):
    i = 0
    total = 0
    while i < n:
        row = [i, 1, 2]
        total += row[0] + row[-2]
        i += 1
    return total

left = [1]
right = [2]
print(read(left, right) is left, write(left, right) is right)
print(read(2**100, 2**110), count(30))
''')
    ir = tmp_path / "sequence.ll"
    compile_python(str(source), str(ir), emit_llvm_only=True, ir_scaffold_mode="on")
    text = ir.read_text()
    for name in ("read", "write", "count"):
        body = re.search(r"^define [^\n]*@user_sequence_" + name + r"\([^\n]*\{\n(.*?)^}",
                         text, re.M | re.S)[1]
        assert ("@py_list_new(" in body) == (name == "write"), name
    binary = tmp_path / "sequence"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    expected = subprocess.run([sys.executable, str(source)], text=True, capture_output=True,
                              check=True, timeout=20)
    result = subprocess.run([str(binary)], text=True, capture_output=True, timeout=20,
                            env=dict(os.environ, PATH=""))
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.stdout, "")


def test_replaced_tuples_match_cpython_on_every_backend(tmp_path):
    src = tmp_path / "tuples.py"
    src.write_text(PROGRAM, encoding="utf-8")
    exe = tmp_path / "tuples.bin"
    ll = tmp_path / "tuples.ll"
    for args in ([f"--emit-llvm={ll}", str(src)], [str(src), "-o", str(exe)]):
        built = subprocess.run(
            ["uv", "run", "pcc", "--backend", "self", "--ir-scaffold=on", *args],
            text=True, capture_output=True, timeout=600,
        )
        assert built.returncode == 0, built.stderr
    fib = re.search(r"define [^\n]*@user_[a-z0-9_]*fib\([^\n]*\{\n(.*?)\n\}",
                    ll.read_text(encoding="utf-8"), re.S).group(1)
    # Only the returned ``a, b`` builds a tuple; the loop's ``p`` does not.
    assert fib.count("@py_tuple_new(") == 1
    expected = subprocess.run(
        [sys.executable, str(src)], text=True, capture_output=True, timeout=120
    )
    assert expected.returncode == 0, expected.stderr
    run = subprocess.run([str(exe)], text=True, capture_output=True, timeout=120,
                         env=dict(os.environ, PATH=""))
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, "")
