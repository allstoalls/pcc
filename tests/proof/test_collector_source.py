"""The collector's own source, translated and proved to compute the model's verdict."""

from __future__ import annotations

import ast
import os
from pathlib import Path
import random
import shutil

import pytest

from pcc.proof import collector_source as translated
from pcc.proof import extract
from pcc.proof.memory import (
    At, Bits, Count, Done, Fault, Field, Gone, Link, Mem, Null, State, Tables, Tagged, Unfinished,
)
from pcc.proof.prelude import Cons, Nil
from pcc.proof.session import CheckError, Session
from tests.proof.support import check

ROOT = Path(__file__).resolve().parents[2]
PROOF = ROOT / "pcc" / "proof"
SLOTS, COLLECTOR = (Path(extract.RUNTIME) / name for name, _ in extract.SOURCES)


def test_translation_is_current():
    assert (PROOF / "collector_source.py").read_text() == extract.translate(), (
        "run python -m pcc.proof.extract > pcc/proof/collector_source.py and repair the proofs"
    )


# -- the premises can hold ---------------------------------------------------

INSTANCE = '''
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.candidate_revalidation import positive, residual
from pcc.proof.collection import inside
from pcc.proof.collector_batch import End, Entries, Object
from pcc.proof.collector_refinement import (
    Index, Indexed, Layout, Nodes, NoSlots, Scratch, Scratched, Strong,
)
from pcc.proof.collector_verdict import AllJust, AllNil, Residuals, graph, recheck_computes_residuals
from pcc.proof.memory import (
    At, Bits, Cell, Count, Field, Flags, Gone, Link, Mem, Memory, Null, Ptr, Slot, State, Tables, World,
)
from pcc.proof.prelude import Cons, Eq, Just, List, Nil, Refl, sym, trans
from pcc.proof.runtime import Bool, Nat, impossible, nonneg


# Object 1 refers to itself, its node is block 2 and the batch is block 3.

def words(b: Nat, o: Nat) -> Cell:
    match b, o:
        case (1, 0):
            return Count(nonneg(1))
        case (1, 16):
            return Link(At(1, 0))
        case (2, 0):
            return Link(At(1, 0))
        case (2, 8):
            return Count(nonneg(7))
        case (2, 16):
            return State(Bits(True, False, False, False, False, False, False))
        case (3, 0):
            return Link(At(2, 0))
        case (_, _):
            return Gone()


def node_of(p: Ptr) -> Ptr:
    match p:
        case At(1, 0):
            return At(2, 0)
        case _:
            return Null()


def slots_of(p: Ptr) -> List[Slot]:
    return Cons(Field(At(1, 16), nonneg(0)), Nil())


def one(v: Nat) -> Bool:
    return v == 1


def two(b: Nat) -> Bool:
    return b == 2


def world() -> World:
    return Tables(lambda p: node_of(p), lambda p: slots_of(p))


def layout() -> Layout:
    return Nodes(lambda v: one(v), lambda _: 2, lambda b: two(b))


def old() -> Flags:
    return Bits(False, False, False, False, False, False, False)


def memory() -> Memory:
    return Mem(lambda b: lambda o: words(b, o), lambda _: State(old()))


def itself(_: Nat) -> List[Nat]:
    return Cons(1, Nil())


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


def index() -> Indexed[world(), layout()]:
    return Index(
        lambda v: lambda e: found(v, nat_eq_true(v, 1, e)), lambda v: lambda e: missed(v, e), lambda v: lambda e: Refl(),
        lambda u: lambda v: lambda a: lambda b: lambda _: trans(nat_eq_true(u, 1, a), sym(nat_eq_true(v, 1, b))),
    )


def entries() -> Entries[
    world(), layout(), memory(), lambda u: itself(u), lambda _: 1, 3, 0, 0, Cons(Just(1), Nil())
]:
    return Object(
        Refl(), Refl(), Refl(), Refl(), Refl(), Strong(Refl(), Refl(), Refl(), NoSlots()), End()
    )


def scratch() -> Scratched[layout(), old(), lambda _: Bits(True, False, False, False, False, False, False), memory(), lambda _: nonneg(7)]:
    return Scratch(lambda v: lambda _: Refl(), lambda v: lambda _: Refl(), Refl())


def computed() -> Residuals[
    world(), layout(), memory(), lambda _: 1, lambda _: Bits(True, False, False, False, False, False, False), old(), lambda v: one(v),
    graph(lambda u: itself(u), Cons(Just(1), Nil()), Nil()), 3, 0, Cons(Just(1), Nil()), 0,
]:
    return recheck_computes_residuals(
        world(), layout(), memory(), lambda u: itself(u), lambda _: 1,
        lambda _: Bits(True, False, False, False, False, False, False), old(), lambda _: nonneg(7), lambda v: one(v), Nil(), 3, 0,
        Cons(Just(1), Nil()), 0, index(), entries(), scratch(), Refl(), AllJust(Refl(), AllNil()), lambda _: Refl(),
    )


def unowned() -> Eq[positive(residual(1, inside(lambda v: one(v), graph(lambda u: itself(u), Cons(Just(1), Nil()), Nil()), 1), False)), False]:
    return Refl()
'''


def test_the_premises_hold_for_an_unowned_cycle(tmp_path):
    check(tmp_path, INSTANCE, header=False)


# -- the source under CPython and its translation ----------------------------

class MemoryFault(Exception):
    pass


class Marked(Exception):
    """The source reached its third phase."""


def number(flags):
    bits = (flags.b0, flags.b1, flags.b2, flags.b3, flags.b4, flags.b5, flags.b6)
    return sum(bool(bit) << i for i, bit in enumerate(bits))


def flags(value):
    return Bits(*(bool(value >> i & 1) for i in range(7)))


class Machine:
    """The operations of ``pcc.unsafe`` that the source uses, over checked cells."""

    def __init__(self, heap, symbols, nodes, slots):
        self.heap, self.symbols, self.nodes, self.slots = dict(heap), dict(symbols), nodes, slots
        self.names = {
            "c_abi_export": lambda _: lambda function: function,
            "extern": lambda name, *_: getattr(self, name, None),
            "i64": int, "c_ptr": None, "c_void": None, "c_int64": None,
            **{name: getattr(self, name) for name in (
                "load_i64", "load_i32", "load_ptr", "store_i64", "store_i32", "ptr_add", "global_addr",
                "pcc_gc_load_ptr", "py_gc_index_find", "pcc_gc_visit_object_slots",
                "pcc_gc_backend0_mark_reachable", "_mark_runtime_roots",
            )},
            "null": Null,
            "ptr_is_null": lambda p: int(p == Null()),
            "is_tagged_int": lambda p: int(isinstance(p, Tagged)),
        }

    def key(self, p, offset):
        if isinstance(p, At):
            return self.heap, (p.block, p.offset + offset)
        if isinstance(p, str) and offset == 0:
            return self.symbols, p
        raise MemoryFault

    def load(self, p, offset, kind):
        table, key = self.key(p, offset)
        found = table.get(key)
        if not isinstance(found, kind):
            raise MemoryFault
        return found

    def store(self, p, offset, new):
        self.load(p, offset, type(new))
        table, key = self.key(p, offset)
        table[key] = new

    def load_i64(self, p, offset):
        return self.load(p, offset, Count).count

    def load_i32(self, p, offset):
        return number(self.load(p, offset, State).flags)

    def load_ptr(self, p, offset):
        return self.load(p, offset, Link).target

    def store_i64(self, p, offset, value):
        self.store(p, offset, Count(value))

    def store_i32(self, p, offset, value):
        self.store(p, offset, State(flags(value)))

    def ptr_add(self, p, distance):
        return At(p.block, p.offset + distance)

    def global_addr(self, name):
        return name

    def pcc_gc_load_ptr(self, _, slot):
        return self.load_ptr(slot, 0)

    def py_gc_index_find(self, p):
        return self.nodes.get(p, Null())

    def pcc_gc_visit_object_slots(self, p, action, context):
        for slot in self.slots.get(p, ()):
            action(slot.place, slot.role, context)
        return 0

    def pcc_gc_backend0_mark_reachable(self, p):
        raise Marked(p)

    def _mark_runtime_roots(self):
        raise Marked(None)


def functions(path, names):
    tree = ast.parse(path.read_text())
    tree.body = [
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name in names
        or isinstance(item, ast.Assign) and isinstance(item.value, ast.Constant)
    ]
    return compile(ast.fix_missing_locations(tree), str(path), "exec")


CODE = [
    functions(path, names) for path, (_, names) in zip((SLOTS, COLLECTOR), extract.SOURCES)
]


def random_heap(rng, broken):
    count = rng.randrange(1, 5)
    objects = range(1, count + 1)
    heap, nodes, slots = {}, {}, {}
    state = rng.choice([0, 1])
    for u in objects:
        heap[u, 0] = Count(rng.randrange(0, 4))
        if rng.random() < 0.9:
            nodes[At(u, 0)] = At(10 + u, 0)
            heap[10 + u, 0] = Link(At(u, 0))
            heap[10 + u, 8] = Count(rng.randrange(-2, 9))
            heap[10 + u, 16] = State(flags(rng.randrange(128)))
        slots[At(u, 0)] = []
        for i in range(rng.randrange(0, 4)):
            place = At(rng.choice([u, 30 + u]), 24 + 8 * i)
            target = rng.choice([Null(), Tagged(5), *(At(v, 0) for v in objects)])
            heap[place.block, place.offset] = Link(target)
            slots[At(u, 0)].append(Field(place, rng.choice([0, 1, 2, 3])))
    heap[25, 0] = Link(Null())  # a node whose object is gone
    entries = [*nodes.values(), Null(), At(25, 0)]
    rng.shuffle(entries)
    for i, entry in enumerate(entries):
        heap[40, 32 + 8 * i] = Link(entry)
    if broken:
        key = rng.choice(sorted(heap))
        heap[key] = rng.choice([Gone(), Count(0), Link(Null()), State(flags(0))])
    return heap, {"pcc_gc_backend0_subset_active": State(flags(state))}, nodes, slots, len(entries)


def checked_memory(heap, symbols):
    symbols = list(symbols.values())
    return Mem(
        lambda b: lambda o: heap.get((b, o), Gone()), lambda s: symbols[s] if s < len(symbols) else Gone()
    )


def as_list(items):
    result = Nil()
    for one in reversed(items):
        result = Cons(one, result)
    return result


@pytest.mark.parametrize("broken", [False, True], ids=["whole", "broken"])
def test_translation_agrees_with_the_source(broken):
    """Both readings end alike and leave the same words, faults included."""
    rng = random.Random(20261223 + broken)
    ends = {"fault": 0, "end": 0}
    for _ in range(400):
        heap, symbols, nodes, slots, count = random_heap(rng, broken)
        machine = Machine(heap, symbols, nodes, slots)
        for code in CODE:
            exec(code, machine.names)
        # The names of the translated files replace the stubs of the source's imports.
        machine.names.update(
            pcc_gc_backend0_mark_reachable=machine.pcc_gc_backend0_mark_reachable,
            _mark_runtime_roots=machine._mark_runtime_roots,
        )
        try:
            machine.names["_recheck_batch"](At(40, 32), count)
            raise AssertionError("the source did not mark its roots")
        except Marked as end:
            first = end.args[0]
        except MemoryFault:
            first = "fault"

        world = Tables(lambda p: nodes.get(p, Null()), lambda p: as_list(slots.get(p, ())))
        memory = checked_memory(heap, symbols)
        fuel = count + 1
        out = translated.recheck_batch_loop1(fuel, world, memory, At(40, 32), count, 0)
        if isinstance(out, Done):
            out = translated.recheck_batch_loop2(fuel, world, out.memory, At(40, 32), count, 0)
        if isinstance(out, Fault):
            assert first == "fault"
            ends["fault"] += 1
            continue
        after = out.memory
        assert {key: after.heap(key[0])(key[1]) for key in heap} == (
            machine.heap if first != "fault" else {key: after.heap(key[0])(key[1]) for key in heap}
        )
        third = translated.recheck_batch_loop3(fuel, world, after, At(40, 32), count, 0)
        # The third loop reaches the marker, which is outside the translation, or ends.
        assert isinstance(third, Done if first is None else Fault)
        ends["fault" if first == "fault" else "end"] += 1
    assert ends["end"] >= 100 and (not broken or ends["fault"] >= 20), ends


def test_a_small_bound_is_not_an_end():
    heap, symbols, nodes, slots, count = random_heap(random.Random(1), False)
    world = Tables(lambda p: nodes.get(p, Null()), lambda p: as_list(slots.get(p, ())))
    out = translated.recheck_batch_loop1(1, world, checked_memory(heap, symbols), At(40, 32), count, 0)
    assert isinstance(out, Unfinished)


def test_a_continuation_is_found_through_a_stuck_call(tmp_path):
    """The elaborator reads the rest of a ``bind`` off the goal; the kernel still decides."""
    source = """
    from pcc.proof.collector_refinement import step
    from pcc.proof.memory import Done, Memory, Out, bind
    from pcc.proof.prelude import Eq, Refl
    from pcc.proof.runtime import Bool, Nat, suc

    def f(first: Out[Nat], m: Memory, n: Nat, e: Eq[first, Done(m, n)]) -> Eq[
        bind(first, lambda m: lambda x: bind(first, lambda m: lambda y: Done(m, x + y))), Done(m, n + {end})
    ]:
        return step(e, step(e, Refl()))
    """
    check(tmp_path, source.replace("{end}", "n"), header=False)
    with pytest.raises(CheckError):
        check(tmp_path, source.replace("{end}", "0"), "wrong", header=False)


# -- a wrong source has no proof ---------------------------------------------

MUTANTS = {
    "weak slot counted": (SLOTS, "if role == 3:  # borrowed", "if role == 4:  # borrowed"),
    "subtracts two": (SLOTS, "load_i64(node, 8) - 1)", "load_i64(node, 8) - 2)"),
    "wrong field": (SLOTS, "store_i64(node, 8, load_i64(node, 8) - 1)", "store_i64(node, 24, load_i64(node, 8) - 1)"),
    "hold ignored": (COLLECTOR, "                held = 1\n            store_i64(node, 8, load_i64(load_ptr(node, 0), 0) - held)",
                     "                held = 0\n            store_i64(node, 8, load_i64(load_ptr(node, 0), 0) - held)"),
    "hold flag dropped": (COLLECTOR, "_SUBSET_CANDIDATE | _COLLECTOR_FINALIZED_ZERO | _COLLECTOR_HELD\n",
                          "_SUBSET_CANDIDATE | _COLLECTOR_FINALIZED_ZERO\n"),
    "first entry skipped": (COLLECTOR, "    i = 0\n    while i < count:\n        node = load_ptr(unreachable, i * 8)\n        if ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0:\n            # A decrement",
                            "    i = 1\n    while i < count:\n        node = load_ptr(unreachable, i * 8)\n        if ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0:\n            # A decrement"),
    "null node read": (COLLECTOR, "        if ptr_is_null(node) == 0 and ptr_is_null(load_ptr(node, 0)) == 0:\n            held",
                       "        if ptr_is_null(load_ptr(node, 0)) == 0:\n            held"),
}


@pytest.mark.parametrize("name", MUTANTS)
def test_a_wrong_source_has_no_proof(name, tmp_path):
    path, old, new = MUTANTS[name]
    text = path.read_text()
    assert text.count(old) == 1, text.count(old)
    for source in (SLOTS, COLLECTOR):
        shutil.copy(source, tmp_path / source.name)
    (tmp_path / path.name).write_text(text.replace(old, new))
    module = extract.translate(str(tmp_path))
    assert module != extract.translate()
    session = Session()
    session._check_source("<mutant>", "pcc.proof.collector_source", module)  # a reserved name
    with pytest.raises(CheckError):
        session.load("pcc.proof.collector_verdict")


# -- the translator refuses what it does not know ----------------------------

@pytest.mark.parametrize(("body", "message"), [
    ("    return unknown_function(p)", "unknown_function is not Int"),
    ("    for i in p:\n        pass", "For"),
    ("    return load_i64(p, 0) / 2", "Div"),
    ("    return load_i64(p, 0) & 3", "BitAnd on Int"),
    ("    return load_i32(p, 0) & 128", "BitAnd on Int"),
    ("    while load_i64(p, 0) > 0:\n        return 1", "a loop with a return"),
    ("    store_i32(p, 0, 128)", "a flag that the model does not have"),
    ("    unknown_function(p)", "a call to unknown_function"),
    ("    m: i64 = 0\n    return m", "m is reserved"),
])
def test_unknown_source_is_refused(body, message, tmp_path):
    (tmp_path / "f.py").write_text("def f(p) -> i64:\n" + body + "\n")
    with pytest.raises((extract.Unsupported, ValueError), match=message):
        extract.Module().read(os.fspath(tmp_path / "f.py"), ("f",))
