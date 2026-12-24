"""References that move without a count: the runtime's source against the model."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract, transfer_source
from pcc.proof.session import CheckError, Session

PROOF = Path(transfer_source.__file__).parent
FILES = [name for name, _ in extract.TRANSFERS]


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "transfer_source.py").read_text("utf-8") == extract.translate_transfers(), (
        "run python -m pcc.proof.extract transfers > pcc/proof/transfer_source.py and repair the proofs"
    )


#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.collection import Member, Ref, into
from pcc.proof.heap_safety import Acquire, Give, Heap, Link as Store, Run, Sound, State, Take, lowered, perform, raised
from pcc.proof.memory import At, Count, Done, Global, Link, Memory, Null, Out, Ptr, World, same_kind
from pcc.proof.prelude import And, Cons, Eq, List
from pcc.proof.runtime import Bool, Fn, Int, Nat, nonneg
from pcc.proof.transfer_source import set_take_entry_locked, sorted_key_moved
from pcc.proof.transfers import (
    Gave, Giving, Once, Place, Spot, Taking, Took, absent, borrowed_is_live, edges_of, give_moves_the_reference, key_word, setdefault_finds,
    setdefault_inserts, setdefault_keeps, sole_reference, take_moves_the_reference,
)


def one_step_takes(h: Heap, s: Nat, v: Nat) -> Eq[perform(h, Take(s, v)).counts(v), h.counts(v)]:
    return Refl()


def one_step_gives(h: Heap, s: Nat, v: Nat) -> Eq[perform(h, Give(s, v)).counts(v), h.counts(v)]:
    return Refl()


def a_key_leaves_the_set(
    w: World, m: Memory, places: List[Place], s: Nat, e: Nat, c: Nat, i: Nat, k: Nat, dummy: Nat, size: Int, version: Int,
    live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    below: Eq[i < c, True], apart: Eq[s == e, False], apart2: Eq[e == s, False],
    key: Eq[m.heap(e)(i * 16 + 8), Link(At(k, 0))], sentinel: Eq[m.globals(0), Link(Global(dummy))],
    sizes: Eq[m.heap(s)(16), Count(size)], versions: Eq[m.heap(e)(c * 16), Count(version)], once: Once[places, s, e, i * 16 + 8],
    good: Sound[State(live, owners, counts, held, rooted, edges_of(m, places))],
) -> Taken[m, places, k, live, owners, counts, held, rooted, set_take_entry_locked(w, m, At(s, 0), At(e, 0), nonneg(c), nonneg(i))]:
    match take_moves_the_reference(
        w, m, places, s, e, c, i, k, dummy, size, version, live, owners, counts, held, rooted, below, apart, apart2, key, sentinel, sizes,
        versions, once, good,
    ):
        case Took(after, ends, _, sound):
            return TakenBy(after, ends, sound)


def a_key_enters_the_list(
    w: World, m: Memory, places: List[Place], l: Nat, t: Nat, r: Nat, q: Nat, i: Nat, c: Nat, v: Nat, live: Fn[Nat, Bool],
    owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], below: Eq[i < c, True],
    list_apart: Eq[l == t, False], slot_apart: Eq[r == l, False], slot_apart2: Eq[r == t, False], items_apart: Eq[t == l, False],
    items_apart2: Eq[t == r, False], value: Eq[m.heap(r)(q), Link(At(v, 0))], length: Eq[m.heap(l)(16), Count(nonneg(i))],
    capacity: Eq[m.heap(l)(24), Count(nonneg(c))], items: Eq[m.heap(l)(32), Link(At(t, 0))],
    room: Eq[same_kind(m.heap(t)(i * 8), Link(At(v, 0))), True], unused: Eq[absent(places, t, i * 8), True],
    no_field: Eq[absent(places, r, q), True], here: Eq[live(l), True], mine: Eq[1 <= owners(v), True],
    good: Sound[State(live, owners, counts, held, rooted, edges_of(m, places))],
) -> Given[m, places, l, t, r, q, i, v, live, owners, counts, held, rooted, sorted_key_moved(w, m, At(l, 0), At(r, q), nonneg(i))]:
    match give_moves_the_reference(
        w, m, places, l, t, r, q, i, c, v, live, owners, counts, held, rooted, below, list_apart, slot_apart, slot_apart2, items_apart,
        items_apart2, value, length, capacity, items, room, unused, no_field, here, mine, good,
    ):
        case Gave(after, ends, _, emptied, sound):
            return GivenBy(after, ends, emptied, sound)


def nobody_else_has_it(h: Heap, v: Nat, good: Sound[h], one: Eq[h.counts(v), 1], mine: Eq[1 <= h.owners(v), True]) -> And[
    Eq[h.held(v), False], And[Eq[h.owners(v), 1], Eq[into(h.edges, v), 0]]
]:
    return sole_reference(h, v, good, one, mine)


def found(h: Heap, d: Nat, v: Nat, good: Sound[h], edge: Member[Ref(d, v), h.edges]) -> Sound[perform(h, Acquire(v))]:
    return setdefault_finds(h, d, v, good, edge)


def inserted(
    h: Heap, d: Nat, k: Nat, v: Nat, good: Sound[h], here: Eq[h.live(d), True], key: Eq[1 <= h.owners(k), True],
    value: Eq[1 <= h.owners(v), True],
) -> And[Run[h, perform(perform(h, Store(d, k)), Store(d, v))], Sound[perform(perform(h, Store(d, k)), Store(d, v))]]:
    return setdefault_inserts(h, d, k, v, good, here, key, value)


def returned(h: Heap, v: Nat, good: Sound[h], value: Eq[1 <= h.owners(v), True]) -> Sound[perform(h, Acquire(v))]:
    return setdefault_keeps(h, v, good, value)


def borrowed(h: Heap, after: Heap, v: Nat, run: Run[h, after], good: Sound[h], mine: Eq[1 <= after.owners(v), True]) -> Eq[
    after.live(v), True
]:
    return borrowed_is_live(h, after, v, run, good, mine)
'''
RESULTS = '''
from dataclasses import dataclass
from pcc.proof.prelude import Refl
from pcc.proof.runtime import Data


class Taken[
    before: Memory, places: List[Place], k: Nat, live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], out: Out[Ptr],
](Data):
    pass


@dataclass(frozen=True)
class TakenBy[
    before: Memory, places: List[Place], k: Nat, live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], out: Out[Ptr],
](Taken[before, places, k, live, owners, counts, held, rooted, out]):
    after: Memory
    ends: Eq[out, Done(after, At(k, 0))]
    sound: Sound[State(live, raised(owners, k), counts, held, rooted, edges_of(after, places))]


class Given[
    before: Memory, places: List[Place], l: Nat, t: Nat, r: Nat, q: Nat, i: Nat, v: Nat, live: Fn[Nat, Bool], owners: Fn[Nat, Nat],
    counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], out: Out[Int],
](Data):
    pass


@dataclass(frozen=True)
class GivenBy[
    before: Memory, places: List[Place], l: Nat, t: Nat, r: Nat, q: Nat, i: Nat, v: Nat, live: Fn[Nat, Bool], owners: Fn[Nat, Nat],
    counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], out: Out[Int],
](Given[before, places, l, t, r, q, i, v, live, owners, counts, held, rooted, out]):
    after: Memory
    ends: Eq[out, Done(after, nonneg(1))]
    emptied: Eq[after.heap(r)(q), Link(Null())]
    sound: Sound[State(live, lowered(owners, v), counts, held, rooted, edges_of(after, Cons(Spot(l, t, i * 8), places)))]
'''


def test_the_claims_hold():
    head, body = CLAIMS.split("\n\n\n", 1)
    Session()._check_source("<claims>", "claims", f"{head}{RESULTS}\n\n{body}")


MUTANTS = {
    "the key stays in the table": (
        "py_set.py", '    store_ptr(entries, position * 16 + 8, global_load_ptr("py_set_dummy"))\n',
        "    store_ptr(entries, position * 16 + 8, key)\n",
    ),
    "the slot of the hash is emptied": (
        "py_set.py", '    store_ptr(entries, position * 16 + 8, global_load_ptr("py_set_dummy"))\n',
        '    store_ptr(entries, position * 16, global_load_ptr("py_set_dummy"))\n',
    ),
    "the slot after it is emptied": (
        "py_set.py", '    store_ptr(entries, position * 16 + 8, global_load_ptr("py_set_dummy"))\n',
        '    store_ptr(entries, position * 16 + 24, global_load_ptr("py_set_dummy"))\n',
    ),
    "the size stays": (
        "py_set.py", '    atomic_store_i64(s, 16, load_i64(s, 16) - 1, "release")\n    _set_call_bump_version(entries, capacity)\n    return key\n',
        "    _set_call_bump_version(entries, capacity)\n    return key\n",
    ),
    "the version overwrites an entry": (
        "py_set.py", "    store_i64(entries, capacity * 16, load_i64(entries, capacity * 16) + 1)\n",
        "    store_i64(entries, capacity * 16 - 8, load_i64(entries, capacity * 16) + 1)\n",
    ),
    "the root slot keeps the key": (
        "py_obj_ops_compare.py", "    store_i64(keys, PYLISTOBJECT_LENGTH_OFFSET, index + 1)\n    store_ptr(result, 0, null())\n    return 1\n",
        "    store_i64(keys, PYLISTOBJECT_LENGTH_OFFSET, index + 1)\n    return 1\n",
    ),
    "the list does not get longer": (
        "py_obj_ops_compare.py", "    store_i64(keys, PYLISTOBJECT_LENGTH_OFFSET, index + 1)\n    store_ptr(result, 0, null())\n    return 1\n",
        "    store_ptr(result, 0, null())\n    return 1\n",
    ),
    "the key goes to the next place": (
        "py_obj_ops_compare.py", "    store_ptr(load_ptr(keys, PYLISTOBJECT_ITEMS_OFFSET), index * C_POINTER_SIZE, value)\n    store_i64(keys",
        "    store_ptr(load_ptr(keys, PYLISTOBJECT_ITEMS_OFFSET), (index + 1) * C_POINTER_SIZE, value)\n    store_i64(keys",
    ),
    "a full list is written": (
        "py_obj_ops_compare.py", "            or load_i64(keys, PYLISTOBJECT_CAPACITY_OFFSET) <= index):\n        return 0\n    # The list names",
        "            or load_i64(keys, PYLISTOBJECT_CAPACITY_OFFSET) < index):\n        return 0\n    # The list names",
    ),
}


def proved_against(folder, name):
    """Check the theorems of ``transfers`` against the source in ``folder``."""
    session = Session()
    session.load("pcc.proof.collector_groups")
    session._check_source("<mutant>", f"{name}_source", extract.translate_transfers(str(folder)))
    session._check_source("<theorem>", name, (PROOF / "transfers.py").read_text("utf-8").replace("pcc.proof.transfer_source", f"{name}_source"))


@pytest.fixture
def runtime(tmp_path):
    for name in (*FILES, f"{extract.OFFSETS}.py"):
        (tmp_path / name).write_text((Path(extract.RUNTIME) / name).read_text("utf-8"), "utf-8")
    return tmp_path


@pytest.mark.parametrize("name", MUTANTS)
def test_a_wrong_source_has_no_proof(name, runtime):
    file, old, new = MUTANTS[name]
    text = (runtime / file).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    (runtime / file).write_text(text.replace(old, new), "utf-8")
    with pytest.raises(CheckError, match="<theorem>"):
        proved_against(runtime, "wrong_transfers")


def test_the_unchanged_source_passes_the_same_way(runtime):
    proved_against(runtime, "same_transfers")


#: Wrong moves of the model.
WRONG_MOVES = {
    "a reference is taken that no field had": (
        "        case Take(s, v):\n            return Member[Ref(s, v), h.edges]\n",
        "        case Take(s, v):\n            return Eq[h.live(v), True]\n",
    ),
    "a reference is given that the giver does not own": (
        "        case Give(s, v):\n            return And[Eq[h.live(s), True], Eq[1 <= h.owners(v), True]]\n",
        "        case Give(s, v):\n            return And[Eq[h.live(s), True], Eq[h.live(v), True]]\n",
    ),
    "a taken reference is counted": (
        "            return State(h.live, raised(h.owners, v), h.counts, h.held, h.rooted, remove(h.edges, s, v))\n",
        "            return State(h.live, raised(h.owners, v), raised(h.counts, v), h.held, h.rooted, remove(h.edges, s, v))\n",
    ),
    "a given reference is still the giver's": (
        "            return State(h.live, lowered(h.owners, v), h.counts, h.held, h.rooted, Cons(Ref(s, v), h.edges))\n",
        "            return State(h.live, h.owners, h.counts, h.held, h.rooted, Cons(Ref(s, v), h.edges))\n",
    ),
}


@pytest.mark.parametrize("name", WRONG_MOVES)
def test_a_wrong_move_has_no_proof(name):
    old, new = WRONG_MOVES[name]
    text = (PROOF / "heap_safety.py").read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    with pytest.raises(CheckError, match="<model>"):
        Session()._check_source("<model>", "wrong_heap", text.replace(old, new))
