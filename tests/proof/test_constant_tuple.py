"""A tuple of constants: the theorems, and the objects that the code generator puts into the image."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from pcc.frontends.python.codegen.constant_tuples import constant_key, constant_tuple
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.codegen.marshal import float_literal_pool
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.proof.session import Session
from pcc.proof.ways import RUNTIME, functions_of

CLAIMS = '''
from pcc.proof.callable_birth import immortal
from pcc.proof.constant_tuple import Display, Literal, Move, all_last, count, made, one_key, one_object, one_value, same_display, stays
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat


def one_key_one_literal(a: Literal, b: Literal, alike: Eq[one_key(a, b), True]) -> Eq[a, b]:
    return one_value(a, b, alike)


def one_object_one_display(a: Display, b: Display, alike: Eq[one_object(a, b), True]) -> Eq[a, b]:
    return same_display(a, b, alike)


def nothing_to_free(items: Display) -> Eq[immortal(made(items)), True]:
    return all_last(items)


def no_release_is_the_last(now: Nat, moves: list[Move]) -> Eq[count(True, now, moves), now]:
    return stays(now, moves)
'''

LITERALS = (
    "1", "2", "-1", "0", "True", "False", "None", "1.0", "0.0", "-0.0", "-1.0", "1e999", "'1'", "'True'", "'None'", "''", "b'1'", "b''",
    "'py_none_storage'", "99999999999999999999", "-99999999999999999999", "(1,)", "(True,)", "()", "((),)", "((1,), 2)", "(1, (2,))",
)


def lifted(text):
    return parse_and_lift("table = " + text + "\n", "table.py", "table")


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_a_key_tells_values_and_types_apart():
    host = L1CodeGen(lifted("()"), ir_scaffold_mode="on")
    keys = [constant_key(host, lifted(text).body[0].value) for text in LITERALS]
    assert None not in keys and len(set(keys)) == len(LITERALS)
    assert keys == [constant_key(host, lifted(text).body[0].value) for text in LITERALS]


@pytest.mark.parametrize("text", ("(name,)", "(1, [2])", "(1, {2: 3})", "(1, f())", "(*(1, 2),)", "(1, 'a' 'b', name)", "(1, (2, name))", "(lambda: 1,)"))
def test_what_is_no_constant_has_no_object(text):
    module = lifted(text)
    host = L1CodeGen(module, ir_scaffold_mode="on")
    assert constant_tuple(host, module.body[0].value) is None
    assert not host._tuple_obj_pool and not host._str_obj_pool


def test_every_object_that_a_tuple_reaches_is_immortal():
    module = lifted("(" + ", ".join(LITERALS) + ")")
    host = L1CodeGen(module, ir_scaffold_mode="on")
    found = constant_tuple(host, module.body[0].value)
    assert found is constant_tuple(host, module.body[0].value)
    objects = {str(value.name): value for pool in (
        host._tuple_obj_pool, host._str_obj_pool, host._bytes_obj_pool, host._int_obj_pool, float_literal_pool(host.module),
    ) for value in pool.values()}
    seen, waiting = set(), [str(found.name)]
    while waiting:
        name = waiting.pop()
        if name in seen:
            continue
        seen.add(name)
        if name not in objects:
            assert name in ("py_none_storage", "py_true_storage", "py_false_storage", "pcc_empty_tuple_storage"), name
            continue
        header = objects[name].initializer.value
        # The word of the flags is PY_FLAG_IMMORTAL.
        assert header[2].value == 1, name
        if header[1].value == 7:
            items = header[4].value
            assert header[3].value == len(items) and header[0].value > 1 << 40
            for item in items:
                text = str(item)
                if "inttoptr" in text:
                    assert int(text.split("i64 ")[1].split(" ")[0]) & 1
                else:
                    waiting.append(text.split("@")[1].split(" ")[0].strip('"'))
    assert seen >= set(objects), "an object of the image that no tuple has"


def test_the_objects_of_the_substrate_are_immortal():
    substrate = (Path(RUNTIME) / "py_substrate.py").read_text("utf-8")
    calls = {
        node.args[0].value: ast.unparse(node) for node in ast.walk(ast.parse(substrate))
        if isinstance(node, ast.Call) and ast.unparse(node.func).startswith("define_global") and isinstance(node.args[0], ast.Constant)
    }
    for name in ("py_none_storage", "py_true_storage", "py_false_storage"):
        assert "IMMORTAL" in calls[name], calls[name]
    assert "PY_FLAG_IMMORTAL << 32" in (Path(RUNTIME) / "py_tuple.py").read_text("utf-8").split('"pcc_empty_tuple_storage"')[1][:80]


def test_the_flag_comes_before_the_count():
    """``count`` for many threads; pcc/proof/lone_death.py and lone_reader.py have the functions for one."""
    functions = functions_of(RUNTIME, "py_obj.py")
    for name, change in (("py_incref", "atomic_rmw_i64('add'"), ("py_decref", "atomic_cas_i64(")):
        text = ast.unparse(functions[name])
        assert text.count("if load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL != 0:") == 1
        assert text.index("PY_FLAG_IMMORTAL") < text.index(change)
