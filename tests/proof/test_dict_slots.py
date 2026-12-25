"""The clearing of a dict: its proof, and the runtime's source beside the translation that the proof is about."""
from __future__ import annotations

from pathlib import Path
import random

import pytest

from pcc.proof import dict_slots_source, extract, extract_dict_slots
from pcc.proof.dict_positions import half, odd
from pcc.proof.memory import At, Count, Done, Fault, Gone, Link, Mem, Null, Tables, Tagged
from pcc.proof.prelude import Nil
from pcc.proof.session import Session
from tests.proof.support import confirm_natively
from tests.proof.test_collector_counted_source import NONE, Runtime, clear, clear_model, subtract, subtract_model
from tests.proof.test_collector_source import MemoryFault, functions

SOURCE = Path(extract.RUNTIME) / extract_dict_slots.FILE
WALK = extract_dict_slots.FUNCTION
DICT, ENTRIES, STATE = 1, 2, 3
WORLD = Tables(lambda p: Null(), lambda p: Nil(), lambda n: True, Nil(), True, lambda n: lambda p: False)


def test_the_translation_is_current():
    assert Path(dict_slots_source.__file__).read_text("utf-8") == extract_dict_slots.translate()


def test_the_theorems_check():
    path = str(Path(extract.__file__).with_name("dict_slots.py"))
    Session().check_file(path)
    confirm_natively(path)


def test_the_bits_of_a_position():
    for n in range(-9, 40):
        assert (half(n), odd(n)) == (n >> 1, n & 1)


def random_dict(rng):
    """A dict of up to four entries, some of them deleted, and what their slots name."""
    used = rng.randrange(5)
    heap = {(DICT, 0): Count(1), (DICT, 8): Count(extract.ABI_CONSTANTS["object.type.dict"])}
    heap |= {(DICT, 40): Link(At(ENTRIES, 0)), (DICT, 48): Count(used)}
    heap |= {(STATE, 0): Count(7), (STATE, 8): Count(7)}
    children = range(4, 8)
    heap |= {(child, 0): Count(9) for child in children}
    for i in range(used):
        there = rng.random() < 0.7
        heap[ENTRIES, 24 * i] = Count(rng.randrange(99))
        for offset in (8, 16):
            named = Tagged(rng.randrange(9)) if rng.random() < 0.2 else At(rng.choice(children), 0)
            heap[ENTRIES, 24 * i + offset] = Link(named if there else Null())
    return heap, used


def run_source(heap, cursor, limit, visitor):
    machine = Runtime(heap, dict(zip((), NONE)), lambda n: True, 9, lambda names: names, None, lambda p: 1, lambda p: 1)
    exec(functions(extract_dict_slots.FILE, [WALK]), machine.names)
    try:
        assert machine.names[WALK](
            At(DICT, 0), cursor, limit, lambda p, role, _: visitor(machine, p, role), Null(), At(STATE, 0)
        ) == 1
    except MemoryFault:
        return None
    state = machine.heap[STATE, 0].count, machine.heap[STATE, 8].count
    return {key: cell for key, cell in machine.heap.items() if key[0] != STATE}, state


def run_model(module, heap, cursor, limit, visitor):
    memory = Mem(lambda b: lambda o: heap.get((b, o), Gone()), lambda x: Count(0), 9)
    out = module.visit_dict_slots(99, WORLD, memory, At(DICT, 0), cursor, limit, lambda m: lambda p: lambda role: visitor(m, p, role), Null())
    if isinstance(out, Fault):
        return None
    assert isinstance(out, Done)
    total = 2 * heap[DICT, 48].count
    state = (out.value.left if out.value.left < total else -1), out.value.right
    return {key: out.memory.heap(key[0])(key[1]) for key in heap if key[0] != STATE}, state


@pytest.mark.parametrize("visitor", [(subtract, subtract_model), (clear, clear_model)], ids=["subtract", "clear"])
def test_the_walks_agree(visitor):
    rng = random.Random(visitor[0].__name__)
    whole = 0
    for _ in range(300):
        heap, used = random_dict(rng)
        cursor, limit = rng.choice([(0, 99), (rng.randrange(2 * used + 2), rng.randrange(1, 9))])
        first = run_source(heap, cursor, limit, visitor[0])
        assert first == run_model(dict_slots_source, heap, cursor, limit, visitor[1])
        whole += first is not None and used > 1 and (cursor, limit) == (0, 99)
    assert whole >= 10, whole


def left(module):
    """What the clearing walk leaves in the slots of one entry, its key and its value."""
    heap = {
        (DICT, 40): Link(At(ENTRIES, 0)), (DICT, 48): Count(1), (ENTRIES, 8): Link(At(4, 0)), (ENTRIES, 16): Link(At(5, 0)),
    }
    after, _ = run_model(module, heap, 0, 99, clear_model)
    return after[ENTRIES, 8], after[ENTRIES, 16]


def test_a_walk_that_goes_to_the_key_first_leaves_the_value(tmp_path):
    text = SOURCE.read_text("utf-8")
    loop = text.index("elif family == 3:\n        # Two positions")
    value, key = (text.index(f'abi_constant("object.dict_entry.{name}_offset")', text.index("if (cursor & 1) == 0:", loop)) for name in ("value", "key"))
    assert value < key
    turned = text[:value] + text[value:key].replace("value_offset", "key_offset") + text[key:].replace("key_offset", "value_offset", 1)
    (tmp_path / SOURCE.name).write_text(turned, "utf-8")
    translated = extract_dict_slots.translate(str(tmp_path))
    assert translated != extract_dict_slots.translate()
    module = type(dict_slots_source)("turned")
    exec(compile(translated, "turned", "exec"), module.__dict__)
    assert left(dict_slots_source) == (Link(Null()), Link(Null()))
    assert left(module) == (Link(Null()), Link(At(5, 0)))
