"""A run of roots cleared by one call: the theorems, and the runtime and the backend against their model."""

from __future__ import annotations

import ast
import random

import pytest

from pcc.backend.self_backend_x86_mir_clears import roots_cleared_at_once
from pcc.proof.session import Session
from pcc.proof.ways import RUNTIME, functions_of, statements

CLAIMS = '''
from pcc.proof.cleared_roots import Word, bits_of, in_the_loop, named, one_by_one, places_of, same_steps, same_words
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat


def the_same_is_let_go(words: list[Word]) -> Eq[in_the_loop(words), one_by_one(words)]:
    return same_steps(words)


def the_same_words_are_cleared(place: Nat, gaps: list[Nat]) -> Eq[named(place, bits_of(gaps)), places_of(place, gaps)]:
    return same_words(place, gaps)
'''
CALL = "  call pcc_gc_clear_root"


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_loop():
    functions = functions_of(RUNTIME, "py_obj.py")
    assert [ast.unparse(node) for node in statements(functions["pcc_gc_clear_roots"])] == [
        "while which != 0:\n"
        "    if which & 1 != 0:\n"
        "        old = load_ptr(first, 0)\n"
        "        if ptr_is_null(old) == 0:\n"
        "            if is_tagged_int(old) != 0:\n"
        "                store_ptr(first, 0, null())\n"
        "            else:\n"
        "                pcc_gc_clear_root(first)\n"
        "    first = ptr_add(first, C_POINTER_SIZE)\n"
        "    which = which >> 1",
    ]
    alone = ast.unparse(statements(functions["pcc_gc_clear_root"])[1])
    assert "store_ptr(slot, 0, null())\n    _let_go_alone(old)\n" in alone
    assert ast.unparse(statements(functions["_let_go_alone"])[0]) == (
        "if is_tagged_int(old) != 0 or ptr_is_null(old) != 0:\n    return")


def _cleared(lines, first, second):
    """The words that are cleared and the other lines, in their order."""
    found = []
    index = 0
    before = f"  lea {first}, [rbp - "
    while index < len(lines):
        line = lines[index]
        if line.startswith(before) and lines[index + 1:index + 2] == [CALL]:
            found.append(int(line[len(before):-1]))
            index += 2
        elif line.startswith(before) and lines[index + 2:index + 3] == ["  call pcc_gc_clear_roots"]:
            lowest = int(line[len(before):-1])
            mask = int(lines[index + 1].removeprefix(f"  mov {second}, "))
            assert mask & 1 and 1 < mask < 1 << 31
            while mask:
                if mask & 1:
                    found.append(lowest)
                lowest, mask = lowest - 8, mask >> 1
            index += 3
        else:
            found.append(line)
            index += 1
    return found


@pytest.mark.parametrize("first, second", [("rdi", "esi"), ("rcx", "edx")])
def test_the_same_words_are_cleared_in_the_same_order(first, second):
    choose = random.Random(20261230)
    fewer = 0
    for _ in range(600):
        lines = []
        place = 400
        for _ in range(choose.randint(0, 14)):
            if choose.random() < 0.2:
                lines.append(choose.choice([".L1:", "  call f", "  mov rax, 1", f"  lea {first}, [rbp - 64]",
                                            f"  lea {first}, [rax - 64]", "  call pcc_gc_clear_rooted"]))
            place = choose.choice([place - 8, place - 8, place - 24, place + 8, place, place - 4, 400])
            if place < 8:
                place = 400
            lines += [f"  lea {first}, [rbp - {place}]", CALL]
        found = roots_cleared_at_once(lines, first, second)
        assert _cleared(found, first, second) == _cleared(lines, first, second)
        fewer += len(found) < len(lines)
    assert fewer > 300


@pytest.mark.parametrize("triple", ["x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc"])
def test_a_function_lets_go_of_its_names_with_one_call(tmp_path, monkeypatch, triple):
    from pcc.backend import self_backend_x86_64_linux as x86
    from tests.python.test_x86_inline_error_edges import _direct_module, _function_body

    module = _direct_module(tmp_path, monkeypatch, triple, """
def names(read):
    first = read(1)
    second = read(2)
    third = read(3)
    read(first, second, third)
    return third
""")
    body = _function_body(x86._emit_x86_64_module("", windows="windows" in triple, module=module), "user_edges_names")
    assert "  call pcc_gc_clear_roots" in body
    assert body.count(CALL) < 3
