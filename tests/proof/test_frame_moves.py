"""A generator body that moves its locals itself: the theorems, and the runtime and the compiled code against their model."""

from __future__ import annotations

import ast
from itertools import product
from types import SimpleNamespace

import pytest

from pcc.frontends.python.codegen import generator_frame_moves
from pcc.frontends.python.codegen.ownership_lowering import ALWAYS_OWNED
from pcc.ir.compat import ir
from pcc.proof.frame_moves import Place, by_calls, may_move, moved, taken
from pcc.proof.session import Session
from pcc.proof.ways import RUNTIME, functions_of, statements

CLAIMS = '''
from pcc.proof.frame_moves import (
    Pair, by_calls, empty, in_one_go, may_move, owners_stay, references, same_cells, same_slots, taken_by_calls)
from pcc.proof.prelude import Both, Eq
from pcc.proof.runtime import Nat


def the_frame_gets_the_same(places: list[Pair], asked: Eq[may_move(places), True]) -> Eq[by_calls(places), Both(in_one_go(places), [])]:
    return same_cells(places, asked)


def the_body_gets_the_same(cells: list[Nat]) -> Eq[taken_by_calls(cells), Both(empty(cells), cells)]:
    return same_slots(cells)


def each_object_keeps_its_references(places: list[Pair], thing: Nat, real: Eq[thing == 0, False], asked: Eq[may_move(places), True]) -> Eq[
        references(in_one_go(places), thing), references(places, thing)]:
    return owners_stay(places, thing, real, asked)
'''
INLINE = "load_i32(frame, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME"


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_calls():
    functions = functions_of(RUNTIME, "py_gen.py")
    move = [ast.unparse(node) for node in statements(functions["py_gen_frame_move"])]
    assert move[0] == "value = load_ptr(slot, 0)"
    owns, *body = move[1].split("\n")
    assert owns == (f"if owned != 0 and ptr_is_null(frame) == 0 and (load_i32(global_addr('pcc_gc_refcount_atomic'), 0) != 0) and "
                    f"(load_i32(frame, 8) == PY_TYPE_GEN) and ({INLINE} != 0) and (index >= 0) and "
                    "(index < load_i64(frame, PYINLINEGENOBJECT_LENGTH_OFFSET)):")
    assert [line[4:] for line in body] == [
        "cell = ptr_add(frame, PYINLINEGENOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)",
        "old = load_ptr(cell, 0)",
        "store_ptr(cell, 0, value)",
        "store_ptr(slot, 0, null())",
        "if ptr_is_null(old) != 0:",
        "    return",
        "if ptr_eq(old, value) == 0:",
        "    pcc_gc_release_known(old)",
        "else:",
        "    pcc_gc_release_known(value)",
        "return",
    ]
    assert move[2] == (f"if owned == 0 and ptr_is_null(value) != 0 and (ptr_is_null(frame) == 0) and (load_i32(frame, 8) == PY_TYPE_GEN) and "
                       f"({INLINE} != 0) and (index >= 0) and (index < load_i64(frame, PYINLINEGENOBJECT_LENGTH_OFFSET)) and "
                       "(ptr_is_null(load_ptr(frame, PYINLINEGENOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)) != 0):\n    return")
    assert move[3] == "py_gen_frame_set(frame, index, value)"
    take = [ast.unparse(node) for node in statements(functions["py_gen_frame_take"])]
    assert take[1] == (
        f"if load_i32(frame, 8) == PY_TYPE_GEN and {INLINE} != 0:\n"
        "    if index < 0 or index >= load_i64(frame, PYINLINEGENOBJECT_LENGTH_OFFSET):\n"
        "        return null()\n"
        "    slot = ptr_add(frame, PYINLINEGENOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)\n"
        "    value = load_ptr(slot, 0)\n"
        "    store_ptr(slot, 0, null())\n"
        "    return value")
    cells = [ast.unparse(node) for node in statements(functions["py_gen_frame_cells"])]
    assert cells == [
        f"if ptr_is_null(frame) != 0 or load_i32(global_addr('pcc_gc_refcount_atomic'), 0) == 0 or load_i32(frame, 8) != PY_TYPE_GEN or "
        f"({INLINE} == 0) or (count > load_i64(frame, PYINLINEGENOBJECT_LENGTH_OFFSET)):\n    return null()",
        "return ptr_add(frame, PYINLINEGENOBJECT_ITEMS_OFFSET)",
    ]


class Block:
    def __init__(self):
        self.steps = []


class Run:
    """Records what the compiled code would do, then does it on a memory of words by address."""

    CELLS = 1000

    def __init__(self):
        self.block = self.entry = Block()
        self.builder = self
        self.current_function = self
        self.runtime = {"py_gen_frame_cells": "cells", "py_gen_frame_move": "move"}

    def _fresh(self, name):
        return name

    def append_basic_block(self, name):
        return Block()

    _append_unlikely_block = append_basic_block

    def position_at_end(self, block):
        self.block = block

    def _does(self, step):
        """A value that ``step`` gives when the block runs."""
        value = SimpleNamespace(now=None, type=None)

        def run():
            value.now = step()

        self.block.steps.append(run)
        return value

    def _word(self, value):
        if isinstance(value, ir.Constant):
            return value.value or 0
        return value.now if isinstance(value, SimpleNamespace) else value

    def call(self, function, args, name=""):
        return self._does(lambda: getattr(self, "run_" + function)(*[self._word(arg) for arg in args]))

    def gep(self, base, indices, name=""):
        return self._does(lambda: self._word(base) + self._word(indices[0]))

    def bitcast(self, value, kind, name=""):
        return value

    def zext(self, value, kind, name=""):
        return self._does(lambda: int(self._word(value)))

    ptrtoint = zext

    def or_(self, one, other, name=""):
        return self._does(lambda: self._word(one) | self._word(other))

    def icmp_unsigned(self, sign, one, other, name=""):
        same = {"==": True, "!=": False}[sign]
        return self._does(lambda: (self._word(one) == self._word(other)) is same)

    def load(self, place, name=""):
        return self._does(lambda: self.memory[self._word(place)])

    def store(self, value, place):
        self._does(lambda: self.memory.__setitem__(self._word(place), self._word(value)))

    def branch(self, block):
        self.block.steps.append(block)

    def cbranch(self, asked, yes, no):
        self.block.steps.append((asked, yes, no))

    def _as_gc_ptr(self, slot):
        return slot

    def _generator_frame_take(self, frame, index, name):
        return self._does(lambda: self.run_take(self._word(frame), index))

    def run_cells(self, frame, count):
        assert count == self.count
        return self.CELLS if self.inline else 0

    def run_move(self, frame, index, slot, owned):
        self.calls += 1
        both = moved(Place(self.memory[self.CELLS + index * 8], self.memory[slot], bool(owned)))
        self.memory[self.CELLS + index * 8], self.memory[slot] = both.left.cell, both.left.slot
        self.gone += both.right

    def run_take(self, frame, index):
        self.calls += 1
        both = taken(self.memory[self.CELLS + index * 8])
        self.memory[self.CELLS + index * 8] = both.left
        return both.right

    def run(self, memory, count, inline):
        self.memory, self.count, self.inline, self.calls, self.gone = dict(memory), count, inline, 0, []
        block = self.entry
        while block is not None:
            here, block = block, None
            for step in here.steps:
                if isinstance(step, tuple):
                    block = step[1] if self._word(step[0]) else step[2]
                elif isinstance(step, Block):
                    block = step
                else:
                    step()
        return self.memory


SLOTS = (100, 200, 300)
FLAGS = (101, 201, 301)


@pytest.mark.parametrize("always", [(False, False, False), (True, False, True), (True, True, True)])
def test_the_code_moves_them_as_the_calls_do(always):
    run = Run()
    plan = [(index, slot, ALWAYS_OWNED if fixed else flag) for index, (slot, flag, fixed) in enumerate(zip(SLOTS, FLAGS, always))]
    generator_frame_moves.emit_frame_moves(run, 1, plan)
    states = [(cell, slot, owns) for cell in (0, 7) for slot in (0, 5) for owns in (True, False)]
    moved_itself = 0
    for state in product(states, repeat=3):
        if any(fixed and not owns for fixed, (_cell, _slot, owns) in zip(always, state)):
            continue
        for inline in (True, False):
            memory = {}
            for index, (cell, slot, owns) in enumerate(state):
                memory.update({run.CELLS + index * 8: cell, SLOTS[index]: slot, FLAGS[index]: int(owns)})
            after = run.run(memory, 3, inline)
            places = [Place(*entry) for entry in state]
            both = by_calls(places)
            assert [(after[run.CELLS + index * 8], after[SLOTS[index]]) for index in range(3)] == [
                (place.cell, place.slot) for place in both.left]
            assert run.gone == both.right
            assert not any(after[flag] for flag, fixed in zip(FLAGS, always) if not fixed)
            assert run.calls == (0 if inline and may_move(places) else 3)
            moved_itself += run.calls == 0
    assert moved_itself == (3 ** always.count(False)) * (2 ** always.count(True))


def test_the_code_takes_them_as_the_calls_do():
    run = Run()
    cells = generator_frame_moves.emit_frame_cells(run, 1, 3)
    generator_frame_moves.emit_frame_takes(run, 1, cells, list(enumerate(SLOTS)))
    for state in product((0, 7), repeat=3):
        for inline in (True, False):
            memory = {run.CELLS + index * 8: cell for index, cell in enumerate(state)}
            after = run.run(memory | dict.fromkeys(SLOTS, 3), 3, inline)
            assert tuple(after[slot] for slot in SLOTS) == state
            assert not any(after[run.CELLS + index * 8] for index in range(3))
            assert run.calls == (0 if inline else 3)
