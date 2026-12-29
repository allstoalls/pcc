"""The disposal in ``_collect``: which objects it takes, what it clears, and the counts that it leaves."""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from pcc.proof import collector_disposal_source as disposal
from pcc.proof import extract, memory
from pcc.proof.session import CheckError, Session
from tests.proof.support import check, rejects

PROOF = Path(extract.__file__).parent
BACKEND, SWEEP, COLLECTOR = (
    Path(extract.RUNTIME) / name
    for name in ("freestanding_gc_backend0_slots.py", "freestanding_gc_sweep_slots.py", "freestanding_gc_backend0_collector.py")
)

# -- the premises can hold ---------------------------------------------------

INSTANCE = '''
from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_clear import (
    Cleared, Clears, CutChild, CutEnd, Cuts, Lists, ListsDead, ListsEnd, Pays, Tagged, Tags, clears_batch, cut, frees, kids_of,
    plus,
)
from pcc.proof.collector_disposal_source import collect_clear_loop1
from pcc.proof.collector_ground import Apart, Ground, Keeps, Kept, Parted, Site, first_or, touched
from pcc.proof.collector_hold import Spread, SpreadEnd, SpreadObject
from pcc.proof.collector_refinement import Index, Indexed, Layout, Nodes, no_flags
from pcc.proof.memory import (
    At, Cell, Count, Done, Field, Flags, Gone, Link, Mem, Memory, Null, Out, Ptr, Slot, State, Tables, World,
)
from pcc.proof.prelude import Cons, Eq, Just, List, Maybe, Nil, Refl, Tt, Unit, sym, trans
from pcc.proof.runtime import Bool, Data, Nat, Pi, Fn, impossible, linear, nonneg, suc


# Object 1 refers to itself and to object 3, which has another owner. Block 2 is the node, block 4 the array.

def words(b: Nat, o: Nat) -> Cell:
    match b, o:
        case (1, 0):
            return Count(nonneg(2))
        case (1, 8):
            return Count(nonneg(5))
        case (1, 16):
            return Link(At(1, 0))
        case (1, 24):
            return Link(At(3, 0))
        case (2, 0):
            return Link(At(1, 0))
        case (2, 16):
            return State(no_flags())
        case (3, 0):
            return Count(nonneg(2))
        case (3, 8):
            return Count(nonneg(5))
        case (4, 0):
            return Link(At(2, 0))
        case (_, _):
            return Gone()


def node_of(p: Ptr) -> Ptr:
    match p:
        case At(1, 0):
            return At(2, 0)
        case _:
            return Null()


def slots() -> List[Slot]:
    return Cons(Field(At(1, 16), nonneg(1)), Cons(Field(At(1, 24), nonneg(1)), Nil()))


def world() -> World:
    return Tables(lambda p: node_of(p), lambda _: slots(), lambda _: True, Nil(), True, lambda _: lambda _: False)


def layout() -> Layout:
    return Nodes(lambda v: v == 1, lambda _: 2, lambda b: b == 2, 5, lambda _: State(no_flags()))


def memory() -> Memory:
    return Mem(lambda b: lambda o: words(b, o), lambda _: State(no_flags()), 5)


def spot(b: Nat, o: Nat) -> Bool:
    return b == 1 and (o == 16 or o == 24)


def site() -> Ground:
    return Site(world(), layout(), lambda b: b == 1 or b == 3, lambda b: lambda o: spot(b, o), memory())


def found(v: Nat, e: Eq[v, 1]) -> Eq[node_of(At(v, 0)), At(2, 0)]:
    match e:
        case Refl():
            return Refl()


def missed(v: Nat, e: Eq[v == 1, False]) -> Eq[node_of(At(v, 0)), Null()]:
    match v:
        case 1:
            return impossible(e)
        case _:
            return Refl()


def low(b: Nat, e: Eq[b, 2]) -> Eq[b < 5, True]:
    return linear(e)


def index() -> Indexed[world(), layout()]:
    return Index(
        lambda v: lambda e: found(v, nat_eq_true(v, 1, e)), lambda v: lambda e: missed(v, e), lambda v: lambda e: Refl(),
        lambda u: lambda v: lambda a: lambda b: lambda _: trans(nat_eq_true(u, 1, a), sym(nat_eq_true(v, 1, b))),
        lambda b: lambda e: low(b, nat_eq_true(b, 2, e)),
    )


def is_thing(v: Nat, e: Eq[v == 1, True]) -> Eq[v == 1 or v == 3, True]:
    return first_or(v == 1, v == 3, e)


def node_no_thing(b: Nat, e: Eq[b == 2, True]) -> Eq[b == 1 or b == 3, False]:
    match b:
        case 2:
            return Refl()
        case _:
            return impossible(e)


def slot_no_node(b: Nat, o: Nat, e: Eq[spot(b, o), True]) -> Eq[b == 2, False]:
    match b:
        case 1:
            return Refl()
        case _:
            return impossible(e)


def slot_no_count(b: Nat, o: Nat, e: Eq[spot(b, o), True]) -> Eq[(b == 1 or b == 3) and o == 0, False]:
    match b, o:
        case (1, 0):
            return impossible(e)
        case (1, _):
            return Refl()
        case (_, _):
            return impossible(e)


def apart() -> Parted[site()]:
    return Apart(
        index(), lambda v: lambda e: is_thing(v, e), lambda b: lambda e: node_no_thing(b, e),
        lambda b: lambda o: lambda e: slot_no_node(b, o, e), lambda b: lambda o: lambda e: slot_no_count(b, o, e),
    )


def two(v: Nat, e: Eq[v == 1 or v == 3, True]) -> Eq[words(v, 0), Count(nonneg(2))]:
    match v:
        case 1:
            return Refl()
        case 3:
            return Refl()
        case _:
            return impossible(e)


def tag_word(v: Nat, e: Eq[v == 1 or v == 3, True]) -> Eq[words(v, 8), Count(nonneg(5))]:
    match v:
        case 1:
            return Refl()
        case 3:
            return Refl()
        case _:
            return impossible(e)


def tag_bare(v: Nat, e: Eq[v == 1 or v == 3, True]) -> Eq[touched(site(), v, 8), False]:
    match v:
        case 1:
            return Refl()
        case 3:
            return Refl()
        case _:
            return impossible(e)


def tags() -> Tagged[site(), lambda _: nonneg(5)]:
    return Tags(lambda v: lambda e: tag_word(v, e), lambda v: lambda e: tag_bare(v, e))


def none(b: Nat, o: Nat) -> Bool:
    return False


def never(b: Bool, c: Cell, e: Eq[b and False, True]) -> Eq[c, Link(Null())]:
    match b:
        case True:
            return impossible(e)
        case False:
            return impossible(e)


def kept() -> Kept[cut(site(), lambda b: lambda o: none(b, o)), lambda _: no_flags(), lambda _: 2, memory()]:
    return Keeps(
        lambda v: lambda e: Refl(), lambda v: lambda e: two(v, e), lambda b: lambda o: lambda e: Refl(), lambda x: Refl(), Refl(),
        lambda b: lambda o: lambda e: never(spot(b, o), words(b, o), e),
    )


def desk(o: Nat) -> Eq[touched(site(), 4, o), False]:
    return Refl()


def refs(_: Nat) -> List[Nat]:
    return Cons(1, Cons(3, Nil()))


def items() -> List[Maybe[Nat]]:
    return Cons(Just(1), Nil())


def last(b: Nat, o: Nat) -> Bool:
    return plus(plus(lambda b: lambda o: none(b, o), 1, 16), 1, 24)(b)(o)


def cuts() -> Cuts[site(), lambda b: lambda o: none(b, o), slots(), refs(1), lambda b: lambda o: last(b, o)]:
    return CutChild(Refl(), Refl(), Refl(), Refl(), Refl(), CutChild(Refl(), Refl(), Refl(), Refl(), Refl(), CutEnd()))


def lists() -> Lists[
    site(), lambda u: refs(u), lambda _: True, lambda b: lambda o: none(b, o), items(), lambda b: lambda o: last(b, o)
]:
    return ListsDead(Refl(), lambda b: lambda o: last(b, o), cuts(), ListsEnd())


def pays(v: Nat, e: Eq[frees(layout(), no_flags(), lambda _: no_flags(), lambda _: nonneg(5), v), False]) -> Eq[
    (suc(suc(0) if v == 3 else 0) if v == 1 else (suc(0) if v == 3 else 0)) <= 2, True
]:
    match v == 1, v == 3:
        case (True, True):
            return Refl()
        case (True, False):
            return Refl()
        case (False, True):
            return Refl()
        case (False, False):
            return Refl()


class Left[out: Out[Unit]](Data):
    pass


@dataclass(frozen=True)
class Leaves[out: Out[Unit]](Left[out]):
    after: Memory
    ended: Eq[out, Done(after, Tt())]
    lower: Eq[after.heap(3)(0), Count(nonneg(LIVE))]
    same: Eq[after.heap(1)(0), Count(nonneg(2))]
    first: Eq[after.heap(1)(16), Link(Null())]
    second: Eq[after.heap(1)(24), Link(Null())]


def run(spare: Nat) -> Left[collect_clear_loop1(spare + 2, world(), memory(), nonneg(1), At(4, 0), nonneg(0))]:
    match clears_batch(
        site(), lambda b: lambda o: none(b, o), lambda b: lambda o: last(b, o), no_flags(), lambda _: no_flags(), lambda _: nonneg(5), lambda _: 2,
        memory(),
        4, 0, 0, 1, items(), spare, lambda u: refs(u), lambda _: True,
        lambda v: frees(layout(), no_flags(), lambda _: no_flags(), lambda _: nonneg(5), v),
        apart(), lambda o: desk(o), SpreadObject(Refl(), Refl(), Refl(), SpreadEnd()), kept(), lists(), Refl(), tags(), lambda v: Refl(),
        lambda v: Refl(), lambda v: lambda e: pays(v, e), Refl(),
    ):
        case Clears(after, ended, Keeps(_, counted, _, _, _, empty)):
            return Leaves(after, ended, counted(3)(Refl()), counted(1)(Refl()), empty(1)(16)(Refl()), empty(1)(24)(Refl()))
'''


def test_a_dead_cycle_is_cleared_and_its_live_child_loses_one_count(tmp_path):
    check(tmp_path, INSTANCE.replace("LIVE", "1"), header=False)


def test_the_live_child_does_not_keep_the_count(tmp_path):
    rejects(tmp_path, INSTANCE.replace("LIVE", "2"), r"Count\(2\)\) is required", header=False)


# -- a wrong source has no proof ---------------------------------------------

CLEARED = "        if ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0:\n            # Revalidation"
FREED_CHILD = '''    if (
        pcc_gc_backend0_is_unreachable(child) != 0
        and pcc_gc_backend0_direct_dispose_tag(load_i32(child, 8)) != 0
    ):
        return
    py_decref(child)'''
FREE = "            store_ptr(unreachable, collected * 8, node)\n"
MUTANTS = {
    "a class is freed": (
        COLLECTOR, '            and pcc_gc_backend0_direct_dispose_tag(load_i32(load_ptr(node, 0), 8)) != 0\n        ):\n            obj = load_ptr(node, 0)\n'
        "            pcc_gc_default_unlink", "        ):\n            obj = load_ptr(node, 0)\n            pcc_gc_default_unlink", "collector_free",
    ),
    "an object is freed twice": (
        COLLECTOR, "            _dealloc_unreachable(obj)\n", "            _dealloc_unreachable(obj)\n            _dealloc_unreachable(obj)\n",
        "collector_free",
    ),
    "a freed node is not kept for the drain": (COLLECTOR, FREE, "", "collector_free"),
    "a freed node is written over an unread entry": (
        COLLECTOR, FREE, "            store_ptr(unreachable, i * 8 + 8, node)\n", "collector_free",
    ),
    "a kept object is forgotten": (COLLECTOR, "            survivor_count = survivor_count + 1\n        i = i + 1\n    survivor_count = _append_dropped_holds", "            survivor_count = survivor_count + 0\n        i = i + 1\n    survivor_count = _append_dropped_holds", "collector_free"),
    "the hold is not released": (COLLECTOR, "        collected = collected + _release_survivor(load_ptr(survivors, i * 8), cext_marks, i)\n", "        py_incref(load_ptr(survivors, i * 8))\n", "collector_finish"),
    "a node is not freed": (COLLECTOR, "        free(load_ptr(unreachable, i * 8))\n", "        load_ptr(unreachable, i * 8)\n", "collector_finish"),

    "a class reference is cleared": (SWEEP, "if role != 1:  # only", "if role != 2:  # only", "collector_clear"),
    "the slot keeps its reference": (SWEEP, "    store_ptr(slot, 0, null())\n    if", "    store_ptr(slot, 0, child)\n    if", "collector_clear"),
    "a dead child is released": (
        SWEEP, FREED_CHILD, "    py_decref(child)", "collector_clear",
    ),
    "a dead class keeps the count of a cleared reference": (
        SWEEP, FREED_CHILD, "    if pcc_gc_backend0_is_unreachable(child) != 0:\n        return\n    py_decref(child)", "collector_clear",
    ),
    "a live child is not released": (SWEEP, "        return\n    py_decref(child)", "        return\n    py_incref(child)", "collector_clear"),
    "a marked child counts as dead": (
        BACKEND, "    if (load_i32(node, 16) & _GC0_REACHABLE) == 0:\n        return 1\n    return 0",
        "    if (load_i32(node, 16) & _GC0_REACHABLE) == 0:\n        return 1\n    return 1", "collector_clear",
    ),
    "the hold bit stays": (
        COLLECTOR, "_COLLECTOR_WEAK_CANDIDATE\n                          | _COLLECTOR_HELD))", "_COLLECTOR_WEAK_CANDIDATE))", "collector_clear",
    ),
    "a missing node is read": (
        COLLECTOR, CLEARED, "        if ptr_is_null(load_ptr(node, 0)) == 0:\n            # Revalidation", "collector_clear",
    ),
    "a member is not held": (COLLECTOR, "            py_incref(obj)\n", "", "collector_hold"),
    "the C finalizer is not asked": (
        COLLECTOR, "                or pcc_capi_cext_finalize_pending(obj) != 0\n",
        "                or py_user_del_pending(obj) != 0\n", "collector_hold",
    ),
    "a count of zero is taken": (
        COLLECTOR, "                if load_i64(obj_n, 0) > 0:", "                if load_i64(obj_n, 0) + 1 > 0:", "collector_select",
    ),
    "a marked record is taken": (
        COLLECTOR, "ptr_is_null(node) == 0 and (load_i32(node, 16) & _SUBSET_REACHABLE) == 0:\n                if load_i64(load_ptr",
        "ptr_is_null(node) == 0 and (load_i32(node, 16) & _SUBSET_REACHABLE) != 0:\n                if load_i64(load_ptr", "collector_select",
    ),
    "an entry is written over": (
        COLLECTOR, "                    store_ptr(unreachable, count * 8, node)\n                    count = count + 1\n            node =",
        "                    store_ptr(unreachable, 0, node)\n                    count = count + 1\n            node =", "collector_select",
    ),
}


THEOREMS = ("collector_select", "collector_hold", "collector_clear", "collector_yard", "collector_free", "collector_finish")


_BASE = []


@pytest.fixture
def verdict():
    """A session that holds what the theorems about the disposal import, so that each wrong source is checked alone."""
    if not _BASE:
        session = Session()
        for name in ("collector_lists", "collector_verdict", "collector_ground"):
            session.load(f"pcc.proof.{name}")
        _BASE.append(session)
    return _BASE[0]


def proves(session, prefix, module, theorem):
    """Check the theorems up to ``theorem`` against ``module``, under names of their own."""
    def renamed(text):
        for name in ("collector_disposal_source", *THEOREMS):
            text = text.replace(f"from pcc.proof.{name} import", f"from {prefix}_{name} import")
        return text

    session._check_source("collector_disposal_source.py", f"{prefix}_collector_disposal_source", module)
    for name in THEOREMS[:THEOREMS.index(theorem) + 1]:
        session._check_source(f"{name}.py", f"{prefix}_{name}", renamed((PROOF / f"{name}.py").read_text("utf-8")))


def test_the_right_disposal_has_a_proof(verdict):
    proves(verdict, "right", extract.translate_disposal(), THEOREMS[-1])


@pytest.mark.parametrize("name", MUTANTS)
def test_a_wrong_disposal_has_no_proof(name, tmp_path, verdict):
    path, old, new, theorem = MUTANTS[name]
    text = path.read_text()
    assert text.count(old) == 1, text.count(old)
    for source in {Path(extract.RUNTIME) / name for name, _ in (*extract.SOURCES, *extract.DISPOSAL)} | {COLLECTOR}:
        shutil.copy(source, tmp_path / source.name)
    (tmp_path / path.name).write_text(text.replace(old, new))
    module = extract.translate_disposal(str(tmp_path))
    assert module.partition("from __future__")[2] != extract.translate_disposal().partition("from __future__")[2]
    with pytest.raises(CheckError, match=rf"{theorem}\.py"):
        proves(verdict, f"wrong{list(MUTANTS).index(name)}", module, theorem)


# -- the translator ----------------------------------------------------------

def test_a_nested_branch_keeps_its_change(tmp_path):
    """The value that an inner ``if`` gives a variable reaches the statements after the outer one."""
    (tmp_path / "f.py").write_text(
        "def f(p) -> i64:\n    n: i64 = 0\n    if load_i64(p, 0) > 0:\n        if load_i64(p, 8) > 0:\n"
        "            store_i64(p, 8, 0)\n            n = n + 1\n    return n\n"
    )
    module = extract.Module()
    module.read(str(tmp_path / "f.py"), ("f",))
    names = {**vars(disposal), **vars(memory)}
    exec("from __future__ import annotations\n" + "\n".join(module.lines), names)
    heap = memory.Mem(lambda b: lambda o: memory.Count(1), lambda _: memory.Gone(), 9)
    out = names["f"](None, heap, memory.At(1, 0))
    assert isinstance(out, memory.Done) and out.value == 1
