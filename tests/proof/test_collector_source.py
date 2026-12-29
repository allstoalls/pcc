"""The collector's own source, translated and proved to compute the model's verdict."""

from __future__ import annotations

import ast
import os
from pathlib import Path
import random
import shutil

import pytest

from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS
from pcc.runtime.py.py_abi_constants import PY_TYPE_CEXT_TAG_BASE
from pcc.proof import collector_disposal_source as disposal
from pcc.proof import collector_source as translated
from pcc.proof import extract
from pcc.proof.memory import (
    At, Bits, Count, Done, Fault, Field, Gone, Link, Mem, Null, Raw, State, Tables, Tagged, Unfinished,
)
from pcc.proof.prelude import Both, Cons, Nil, Tt
from pcc.proof.session import CheckError, Session
from tests.proof.support import check

ROOT = Path(__file__).resolve().parents[2]
PROOF = ROOT / "pcc" / "proof"
SLOTS, COLLECTOR, ROOTS = (Path(extract.RUNTIME) / name for name in dict.fromkeys(name for name, _ in extract.SOURCES))


def test_translation_is_current():
    assert (PROOF / "collector_source.py").read_text() == extract.translate(), (
        "run python -m pcc.proof.extract > pcc/proof/collector_source.py and repair the proofs"
    )
    assert extract.translate_disposal() == Path(disposal.__file__).read_text()


# -- the premises can hold ---------------------------------------------------

INSTANCE = '''
from pcc.proof.arithmetic import nat_eq_true, zero_add
from pcc.proof.candidate_revalidation import counted
from pcc.proof.collection import Edge, First, Later, Member, Ref, inside, into
from pcc.proof.collector_batch import Whole, held_flag, turned
from pcc.proof.collector_frames import NoStack
from pcc.proof.collector_lists import ChainEnd, ChainNode, Own
from pcc.proof.collector_recheck import Judged, Verdict, finalizer_ran, judged_safe, setting
from pcc.proof.collector_recompute import recompute_marks
from pcc.proof.collector_refinement import (
    Clear, Index, Indexed, Layout, Nodes, NoSlots, Reads, Scratch, Scratched, Strong, chosen, no_flags,
)
from pcc.proof.collector_roots import AnObject, NoFrame, NoHandle
from pcc.proof.collector_runtime import ByNodes, Kinds, NoRegistry, Rooted, Rooting, Roots, is_root
from pcc.proof.collector_source import recompute_reachability
from pcc.proof.collector_verdict import graph, listed
from pcc.proof.collector_walk import Line, LineEnd, LineNode
from pcc.proof.heap_safety import Good, Heap, Sound, State as Heap_
from pcc.proof.memory import (
    At, Bits, Cell, Count, Field, Flags, Gone, Link, Mem, Memory, Null, Ptr, Slot, State, Tables, World,
)
from pcc.proof.prelude import Cons, Eq, Just, List, Maybe, Nil, Refl, cong, sym, trans
from pcc.proof.runtime import Bool, Nat, impossible, linear, nonneg, suc


# Object 1 refers to itself and its node is block 2. Nothing else refers to it.

def old() -> Flags:
    return Bits(True, False, False, False, False, False, False)


def words(b: Nat, o: Nat) -> Cell:
    match b, o:
        case (1, 0):
            return Count(nonneg(1))
        case (1, 12):
            return State(no_flags())
        case (1, 16):
            return Link(At(1, 0))
        case (2, 0):
            return Link(At(1, 0))
        case (2, 8):
            return Count(nonneg(7))
        case (2, 16):
            return State(old())
        case (2, 32):
            return Link(Null())
        case (_, _):
            return Gone()


def symbol(x: Nat) -> Cell:
    match x:
        case 0:
            return State(no_flags())
        case 1:
            return State(no_flags())
        case 4:
            return Count(nonneg(0))
        case 6:
            return Link(At(2, 0))
        case _:
            return Link(Null())


def node_of(p: Ptr) -> Ptr:
    match p:
        case At(1, 0):
            return At(2, 0)
        case _:
            return Null()


def slots_of(_: Ptr) -> List[Slot]:
    return Cons(Field(At(1, 16), nonneg(0)), Nil())


def one(v: Nat) -> Bool:
    return v == 1


def two(b: Nat) -> Bool:
    return b == 2


def itself(_: Nat) -> List[Nat]:
    return Cons(1, Nil())


def items() -> List[Maybe[Nat]]:
    return Cons(Just(1), Nil())


def edges() -> List[Edge]:
    return graph(lambda u: itself(u), items(), Nil())


def total(v: Nat) -> Nat:
    return into(edges(), v)


def world() -> World:
    return Tables(lambda p: node_of(p), lambda p: slots_of(p), lambda _: True, Nil(), True, lambda _: lambda _: False)


def layout() -> Layout:
    return Nodes(lambda v: one(v), lambda _: 2, lambda b: two(b), 3, lambda x: symbol(x))


def memory() -> Memory:
    return Mem(lambda b: lambda o: words(b, o), lambda x: symbol(x), 3)


def none() -> Roots:
    return Kinds(items(), Nil(), Nil(), Nil(), Nil(), Nil())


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


def low(b: Nat, e: Eq[b, 2]) -> Eq[b < 3, True]:
    return linear(e)


def index() -> Indexed[world(), layout()]:
    return Index(
        lambda v: lambda e: found(v, nat_eq_true(v, 1, e)), lambda v: lambda e: missed(v, e), lambda v: lambda e: Refl(),
        lambda u: lambda v: lambda a: lambda b: lambda _: trans(nat_eq_true(u, 1, a), sym(nat_eq_true(v, 1, b))),
        lambda b: lambda e: low(b, nat_eq_true(b, 2, e)),
    )


def unused(b: Nat, o: Nat, e: Eq[3 <= b, True]) -> Eq[words(b, o), Gone()]:
    match b:
        case 0:
            return impossible(e)
        case 1:
            return impossible(e)
        case 2:
            return impossible(e)
        case _:
            return Refl()


def slots() -> Reads[layout(), memory(), slots_of(Null()), itself(0)]:
    return Strong(Refl(), Refl(), Refl(), NoSlots())


def line() -> Line[world(), layout(), memory(), lambda u: itself(u), lambda v: total(v), At(2, 0), items()]:
    return LineNode(Refl(), Refl(), Refl(), Refl(), slots(), Null(), Refl(), LineEnd())


def scratch() -> Scratched[layout(), no_flags(), lambda _: old(), memory(), lambda _: nonneg(7)]:
    return Scratch(
        lambda v: lambda _: Refl(), lambda v: lambda _: Refl(), Refl(), Refl(), Refl(),
        lambda b: lambda o: lambda e: unused(b, o, e), lambda x: Refl(),
    )


def member(v: Nat, e: Eq[v, 1]) -> Member[v, Cons(1, Nil())]:
    match e:
        case Refl():
            return First()


def is_one(v: Nat, e: Eq[listed(v, items()), True]) -> Eq[one(v), True]:
    match v:
        case 1:
            return Refl()
        case _:
            return impossible(e)


def rooted() -> Rooted[
    setting(
        Whole(), world(), layout(), memory(), lambda u: itself(u), lambda v: total(v), lambda _: old(), no_flags(),
        lambda _: nonneg(7), Cons(1, Nil()), items(),
    ),
    memory(), lambda _: no_flags(), none(),
]:
    return Rooting(
        nonneg(0), Null(), Null(), Null(), Refl(), Refl(), Refl(), Refl(), Refl(),
        ByNodes(At(2, 0), Refl(), Refl(), ChainNode(
            At(1, 0), Null(), Refl(), Refl(), AnObject(), Own(Refl(), Refl()), ChainEnd()
        )),
        NoRegistry(Refl()), NoStack(), NoFrame(), NoFrame(), NoHandle(),
    )


def bound(fuel: Nat, size: Eq[fuel, 12]) -> Eq[3 < fuel, True]:
    return linear(size)


def judged(fuel: Nat, size: Eq[fuel, 12]) -> Judged[
    layout(), memory(), lambda v: listed(v, items()), edges(), lambda v: total(v), lambda _: held_flag(old()),
    lambda v: is_root(none(), lambda _: no_flags(), v), lambda _: finalizer_ran(old()),
    lambda _: turned(Whole(), old()),
    recompute_reachability(fuel, world(), memory()),
]:
    return recompute_marks(
        fuel, world(), layout(), memory(), lambda u: itself(u), lambda v: total(v), lambda _: old(), no_flags(), lambda _: nonneg(7),
        Cons(1, Nil()), Nil(), At(2, 0), items(), 10, lambda _: no_flags(), none(), index(), Refl(), Refl(), line(), scratch(),
        lambda v: Refl(), lambda v: lambda _: slots(), lambda v: lambda e: member(v, nat_eq_true(v, 1, e)),
        lambda b: lambda o: lambda e: unused(b, o, e), Refl(), lambda v: lambda e: is_one(v, e), lambda v: lambda _: Refl(),
        rooted(), size, bound(fuel, size),
    )


def source(s: Nat, v: Nat, e: Member[Ref(s, v), Cons(Ref(1, 1), Nil())]) -> Eq[one(s), True]:
    match e:
        case First():
            return Refl()
        case Later(more):
            return impossible(more)


def target(s: Nat, v: Nat, e: Member[Ref(s, v), Cons(Ref(1, 1), Nil())]) -> Eq[one(v), True]:
    match e:
        case First():
            return Refl()
        case Later(more):
            return impossible(more)


def no_owner(v: Nat, e: Eq[1 <= 0, True]) -> Eq[one(v), True]:
    return impossible(e)


def no_root(v: Nat, e: Eq[is_root(none(), lambda _: no_flags(), v), True]) -> Eq[one(v), True]:
    match v:
        case 1:
            return Refl()
        case _:
            return impossible(e)


def no_hold(v: Nat, e: Eq[held_flag(old()), True]) -> Eq[one(v), True]:
    return impossible(e)


def heap() -> Heap:
    return Heap_(
        lambda v: one(v), lambda _: 0, lambda v: total(v), lambda _: held_flag(old()),
        lambda v: is_root(none(), lambda _: no_flags(), v), edges(),
    )


def sound() -> Sound[heap()]:
    return Good(
        lambda v: sym(zero_add(total(v))), lambda s: lambda v: lambda e: source(s, v, e), lambda s: lambda v: lambda e: target(s, v, e),
        lambda v: lambda e: no_owner(v, e), lambda v: lambda e: no_root(v, e), lambda v: lambda e: no_hold(v, e),
    )


def verdict(fuel: Nat, size: Eq[fuel, 12]) -> Verdict[
    layout(), memory(), heap(), lambda v: listed(v, items()), lambda _: finalizer_ran(old()),
    lambda _: turned(Whole(), old()),
    recompute_reachability(fuel, world(), memory()),
]:
    return judged_safe(
        layout(), memory(), lambda v: one(v), lambda _: 0, lambda v: total(v), lambda _: held_flag(old()),
        lambda v: is_root(none(), lambda _: no_flags(), v), edges(), lambda v: listed(v, items()), lambda _: finalizer_ran(old()),
    lambda _: turned(Whole(), old()),
        recompute_reachability(fuel, world(), memory()), sound(), judged(fuel, size),
    )
'''


def test_the_premises_hold_for_an_unowned_cycle(tmp_path):
    """The whole theorem applies to a memory with one dead cycle, down to the sound heap."""
    check(tmp_path, INSTANCE, header=False)


# -- the source under CPython and its translation ----------------------------

class MemoryFault(Exception):
    pass


def number(flags):
    bits = (flags.b0, flags.b1, flags.b2, flags.b3, flags.b4, flags.b5, flags.b6)
    return sum(bool(bit) << i for i, bit in enumerate(bits))


def flags(value):
    return Bits(*(bool(value >> i & 1) for i in range(7)))


class Machine:
    """The operations of ``pcc.unsafe`` that the source uses, over checked cells."""

    def __init__(self, heap, symbols, nodes, slots, frames, room, limit, pending=()):
        self.heap, self.symbols, self.nodes, self.slots = dict(heap), dict(symbols), nodes, slots
        self.frames, self.room, self.next, self.pending = frames, room, limit, pending
        self.names = {
            "c_abi_export": lambda _: lambda function: function,
            "i64": int,
            **{name: getattr(self, name) for name in (
                "load_i64", "load_i32", "atomic_load_i32", "load_ptr", "store_i64", "store_i32", "atomic_store_i32", "store_ptr", "ptr_add", "global_addr",
                "pcc_gc_load_ptr", "py_gc_index_find", "pcc_gc_visit_object_slots", "stack_alloc", "malloc", "free",
                "memmove", "function_addr", "pcc_thread_visit_native_root_frames",
            )},
            "null": Null,
            "global_load_ptr": lambda name: self.load_ptr(name, 0),
            "ptr_is_null": lambda p: int(p == Null()),
            "ptr_eq": lambda p, q: int(p == q),
            "is_tagged_int": lambda p: int(isinstance(p, Tagged)),
            "pcc_thread_owns_stopped_world": lambda: 1,
            "py_incref": lambda p: self.add(p, 1),
            "py_decref": lambda p: self.add(p, -1),
            "py_user_del_pending": lambda p: int((0, p) in self.pending),
            "pcc_capi_cext_finalize_pending": lambda p: int((1, p) in self.pending),
            "py_weakref_invalidate": lambda _: None,
            "pcc_gc_clear_container_metadata": lambda _, tag: None,
            "abi_constant": ABI_CONSTANTS.__getitem__,
            "PY_TYPE_CEXT_TAG_BASE": PY_TYPE_CEXT_TAG_BASE,
            "_dealloc_unreachable": self.dispose,
            **dict.fromkeys(
                ("pcc_gc_default_unlink_tracked_node", "py_gc_index_remove", "pcc_gc_note_object_freeing"), lambda _: None,
            ),
        }

    def dispose(self, p):
        """The deallocator of an object whose owned slots are clear."""
        for slot in self.slots.get(p, ()):
            if slot.role in (1, 2):
                child = self.load_ptr(slot.place, 0)
                if child != Null() and not isinstance(child, Tagged):
                    if slot.role == 1:
                        raise MemoryFault
                    self.add(child, -1)
        self.free(p)

    def add(self, p, change):
        count = self.load_i64(p, 0)
        if count + min(change, 0) < 0:
            raise MemoryFault
        self.store_i64(p, 0, count + change)

    def key(self, p, offset):
        if isinstance(p, At):
            return self.heap, (p.block, p.offset + offset)
        if isinstance(p, str) and offset == 0:
            return self.symbols, p
        raise MemoryFault

    def load(self, p, offset, *kinds):
        table, key = self.key(p, offset)
        found = table.get(key)
        if not isinstance(found, kinds):
            raise MemoryFault
        return found

    def store(self, p, offset, new):
        self.load(p, offset, type(new), Raw)
        table, key = self.key(p, offset)
        table[key] = new

    def load_i64(self, p, offset):
        return self.load(p, offset, Count).count

    def load_i32(self, p, offset):
        # Explicit premise of this differential: final slot-only verdict.
        if p == "pcc_gc0_cext_edge_mode" and offset == 0:
            return 0
        found = self.load(p, offset, State, Count)
        return number(found.flags) if isinstance(found, State) else found.count

    def atomic_load_i32(self, p, offset, order):
        # This source/translation oracle runs an exclusive snapshot.
        assert order == "acquire"
        return self.load_i32(p, offset)

    def load_ptr(self, p, offset):
        return self.load(p, offset, Link).target

    def store_i64(self, p, offset, value):
        self.store(p, offset, Count(value))

    def store_i32(self, p, offset, value):
        self.store(p, offset, State(flags(value)))

    def atomic_store_i32(self, p, offset, value, order):
        assert order == "release"
        self.store_i32(p, offset, value)

    def store_ptr(self, p, offset, value):
        self.store(p, offset, Link(value))

    def ptr_add(self, p, distance):
        return At(p.block, p.offset + distance)

    def global_addr(self, name):
        return name

    def stack_alloc(self, size):
        block = self.next
        self.next += 1
        for offset in range(0, size, 8):
            self.heap[block, offset] = Raw()
        return At(block, 0)

    def malloc(self, size):
        return self.stack_alloc(size) if self.room(self.next) else Null()

    def free(self, p):
        if p == Null():
            return
        if not isinstance(p, At) or p.offset or isinstance(self.heap.get((p.block, 0), Gone()), Gone):
            raise MemoryFault
        for key in [key for key in self.heap if key[0] == p.block]:
            del self.heap[key]

    def memmove(self, to, source, size):
        for offset in range(0, size, 8):
            self.heap[to.block, offset] = self.heap[source.block, offset]

    def pcc_gc_load_ptr(self, _, slot):
        return self.load_ptr(slot, 0)

    def py_gc_index_find(self, p):
        return self.nodes.get(p, Null())

    def pcc_gc_visit_object_slots(self, p, action, context):
        for slot in self.slots.get(p, ()):
            action(slot.place, slot.role, context)
        return 1

    def function_addr(self, name):
        return self.names[name]

    def pcc_thread_visit_native_root_frames(self, action, context):
        for frame in self.frames:
            action(frame, context)


def functions(name, names, loops=()):
    path = Path(extract.RUNTIME) / name
    tree = ast.parse(path.read_text())
    if name == "freestanding_gc_backend0_slots.py":
        names = (*names, "_readonly_edges", "_subtract_value", "_mark_value")
    found = [item for item in tree.body if isinstance(item, ast.FunctionDef) and item.name in names]
    tree.body = [
        item for item in tree.body if isinstance(item, (ast.Assign, ast.AnnAssign)) and isinstance(item.value, ast.Constant)
    ] + (extract.cut(found[0], loops) if loops else found)
    return compile(ast.fix_missing_locations(tree), str(path), "exec")


CODE = [functions(name, names) for name, names in (*extract.SOURCES, *extract.DISPOSAL)]
CODE.append(functions("freestanding_gc_sweep_slots.py", ("pcc_gc_backend0_direct_dispose_tag",)))
CODE.append(functions(extract.LOOPS_OF[0], extract.LOOPS_OF[1:2], extract.LOOPS_OF[2]))
EXPORTED = {"_mark_root_slot": "pcc_gc_backend0_mark_root_slot",
            "_subtract_value": "pcc_gc_backend0_subtract_value",
            "_mark_value": "pcc_gc_backend0_mark_value"}
SYMBOLS = (
    "pcc_gc_backend0_subset_active", "pcc_gc_full_marking", "pcc_gc_backend0_subset_pairs",
    "pcc_gc_scheduler_root_head", "pcc_gc_backend3_oldify_suspended", "pcc_gc_backend0_subset_count", "py_gc_head",
    "pcc_gc_root_slots", "pcc_gc_root_count", "pcc_gc_frame_head", "pcc_gc_continuation_root_head",
)


class RandomHeap:
    """A few objects with nodes, slots of each role, records, and roots of every kind."""

    def __init__(self, rng, subset):
        self.rng, self.heap, self.nodes, self.slots = rng, {}, {}, {}
        self.objects = range(1, rng.randrange(1, 5) + 1)
        heap, self.fresh = self.heap, 50
        for u in self.objects:
            heap[u, 0] = Count(rng.randrange(0, 4))
            heap[u, 12] = State(flags(64 * (rng.random() < 0.1)))
            if rng.random() < 0.9:
                self.nodes[At(u, 0)] = At(10 + u, 0)
                heap[10 + u, 0] = Link(At(u, 0))
                heap[10 + u, 8] = Count(rng.randrange(-2, 9))
                heap[10 + u, 16] = State(flags(rng.randrange(128)))
            self.slots[At(u, 0)] = []
            for i in range(rng.randrange(0, 4)):
                place = At(rng.choice([u, 30 + u]), 24 + 8 * i)
                heap[place.block, place.offset] = Link(self.target())
                self.slots[At(u, 0)].append(Field(place, rng.choice([0, 1, 2, 3])))
        heap[25, 0] = Link(Null())  # a node whose object is gone
        entries = [*self.nodes.values(), Null(), At(25, 0)]
        rng.shuffle(entries)
        for i, entry in enumerate(entries):
            heap[40, 32 + 8 * i] = Link(entry)
        self.batch = len(entries)
        listed = list(self.nodes.values())
        rng.shuffle(listed)
        for node, following in zip(listed, [*listed[1:], Null()]):
            heap[node.block, 32] = Link(following)
        records = [(node, heap[node.block, 0].target) for node in listed] + [(At(25, 0), At(1, 0)), (Null(), Null())]
        rng.shuffle(records)
        for i, (node, o) in enumerate(records):
            heap[41, 16 * i], heap[41, 16 * i + 8] = Link(node), Link(o)
        self.frames = [self.native_frame() for _ in range(rng.randrange(0, 3))]
        registered = self.array(rng.randrange(0, 3))
        values = (
            State(flags(subset)), State(flags(0)), Link(At(41, 0)), Link(self.handles()), Count(0), Count(len(records)),
            Link(listed[0] if listed else Null()), Link(registered[0]), Count(registered[1]), Link(self.chain()),
            Link(self.chain()),
        )
        self.symbols = dict(zip(SYMBOLS, values, strict=True))

    def target(self):
        return self.rng.choice([Null(), Tagged(5), *(At(v, 0) for v in self.objects)])

    def block(self, *words):
        self.fresh += 1
        for i, word in enumerate(words):
            self.heap[self.fresh, 8 * i] = word
        return At(self.fresh, 0)

    def array(self, count):
        # Most root slots are empty, so that some objects stay unmarked.
        words = [Link(self.target() if self.rng.random() < 0.2 else Null()) for _ in range(count)]
        return (self.block(*words), count) if count else (Null(), 0)

    def native_frame(self):
        ranges = [self.array(self.rng.randrange(0, 3)) for _ in range(self.rng.randrange(0, 3))]
        words = [word for p, n in ranges for word in (Link(p), Count(self.rng.choice([n, -n])))]
        return self.block(Link(Null()), Link(self.block(*words)), Count(len(ranges)))

    def chain(self):
        frame = Null()
        for _ in range(self.rng.randrange(0, 3)):
            p, n = self.array(self.rng.randrange(0, 3))
            sizes = [n, -n, 2**31 * -1, 100001] if n else [0]
            frame = self.block(Link(self.block(Count(self.rng.choice(sizes)))), Link(p), Link(frame))
        return frame

    def handles(self):
        handle = Null()
        for _ in range(self.rng.randrange(0, 3)):
            handle = self.block(Link(self.rng.choice([Null(), self.array(1)[0]])), Link(handle))
        return handle

    def damage(self):
        """One word is missing, or is a pointer where a number was."""
        key = self.rng.choice(sorted(self.heap))
        self.heap[key] = Gone() if isinstance(self.heap[key], Link) else self.rng.choice([Gone(), Link(Null())])


def as_list(items):
    result = Nil()
    for one in reversed(items):
        result = Cons(one, result)
    return result


def both_ends(heap, symbols, nodes, slots, frames, room, entry, *arguments, pending=()):
    """The result and the words that remain, after the source and after its translation. None is a fault."""
    limit = max(block for block, _ in heap) + 1
    machine = Machine(heap, symbols, nodes, slots, frames, room, limit, pending)
    for code in CODE:
        exec(code, machine.names)
    machine.names.update((theirs, machine.names[ours]) for ours, theirs in EXPORTED.items())
    try:
        result = machine.names[entry if entry.startswith("collect_") else "_" + entry](*arguments)
        first = {key: machine.heap.get(key, Gone()) for key in heap} | {"result": result}
    except MemoryFault:
        first = None
    world = Tables(lambda p: nodes.get(p, Null()), lambda p: as_list(slots.get(p, ())), room, as_list(frames), True, lambda n: lambda p: (n, p) in pending)
    cells = list(symbols.values())
    memory = Mem(lambda b: lambda o: heap.get((b, o), Gone()), lambda x: cells[x], limit)
    out = getattr(disposal if entry.startswith("collect_") else translated, entry)(1000, world, memory, *arguments)
    assert not isinstance(out, Unfinished)
    second = None if isinstance(out, Fault) else {key: out.memory.heap(key[0])(key[1]) for key in heap}
    if second is not None:
        value = out.value
        second["result"] = None if value == Tt() else (value.left, value.right) if isinstance(value, Both) else value
    return first, second


def test_the_symbols_are_numbered_as_listed():
    module = extract.Module()
    for name, names in extract.SOURCES:
        module.read(os.path.join(extract.RUNTIME, name), names)
    assert tuple(module.globals) == SYMBOLS


@pytest.mark.parametrize("entry", ["recompute_reachability", "recompute_subset", "recheck_batch"])
@pytest.mark.parametrize("broken", [False, True], ids=["whole", "broken"])
def test_translation_agrees_with_the_source(broken, entry):
    """Both readings end alike and leave the same words, faults included."""
    rng = random.Random(f"{entry} {broken}")
    faults = unmarked = 0
    for _ in range(250):
        subset = entry == "recompute_subset" or entry == "recheck_batch" and rng.random() < 0.5
        made = RandomHeap(rng, subset)
        if broken:
            made.damage()
        arguments = (At(40, 32), made.batch) if entry == "recheck_batch" else ()
        first, second = both_ends(
            made.heap, made.symbols, made.nodes, made.slots, made.frames, lambda _: True,
            "recompute_reachability" if entry == "recompute_subset" else entry, *arguments,
        )
        assert first == second
        faults += first is None
        unmarked += first is not None and any(
            not first[node.block, 16].flags.b0 for node in made.nodes.values()
        )
    assert unmarked >= 10, unmarked
    assert faults >= 10 if broken else faults == 0, faults


@pytest.mark.parametrize("entry", ["select", "flag", "hold", "rearm", "clear", "free", "drain", "release"])
@pytest.mark.parametrize("broken", [False, True], ids=["whole", "broken"])
def test_the_disposal_loops_agree_with_the_source(broken, entry):
    rng = random.Random(f"{entry} {broken}")
    faults, results = 0, set()
    for _ in range(250):
        made = RandomHeap(rng, rng.random() < 0.5)
        cleared = entry == "free" and rng.random() < 0.8
        for node in made.nodes.values():  # most nodes have few flags, as after a verdict
            if rng.random() < 0.7:
                made.heap[node.block, 16] = State(flags(rng.choice([0, 0, 1, 4, 5, 32])))
        for u in made.objects:
            made.heap[u, 8] = Count(rng.choice([10, *range(1, 16)]))
            for slot in made.slots[At(u, 0)] if cleared else ():
                if slot.role == 1:
                    made.heap[slot.place.block, slot.place.offset] = Link(Null())
        if broken:
            made.damage()
        arguments = made.batch, At(40, 32)
        if entry == "select":
            made.heap.update(((42, 8 * i), Raw()) for i in range(made.batch))
            arguments = made.symbols["pcc_gc_backend0_subset_count"].count, At(42, 0)
        elif entry == "free":
            made.heap.update(((42, 8 * i), Raw()) for i in range(made.batch + 1))
            arguments = 0, made.batch, At(40, 32), 0, At(42, 0)
        elif entry == "release":
            names = [Link(At(rng.choice(made.objects), 0)) for _ in range(rng.randrange(0, 4))]
            made.heap.update(((42, 8 * i), name) for i, name in enumerate(names))
            arguments = len(names), At(42, 0)
        pending = {(rng.randrange(2), At(u, 0)) for u in made.objects if rng.random() < 0.2}
        first, second = both_ends(
            made.heap, made.symbols, made.nodes, made.slots, made.frames, lambda _: True, "collect_" + entry, *arguments,
            pending=pending,
        )
        assert first == second
        faults += first is None
        results.add(first and first["result"])
    assert faults > 0 if broken or entry in ("clear", "free", "release") else faults == 0, faults
    assert len(results) > (1 if entry in ("select", "hold", "free") else 0), results


@pytest.mark.parametrize("room", [True, False])
def test_a_wide_object_fills_the_worklist(room):
    """More children than the first worklist holds, with and without storage for a larger one."""
    count = 70
    heap, nodes, slots = {}, {}, {}
    for u in range(1, count + 1):
        heap[u, 0], heap[u, 12] = Count(1), State(flags(0))
        nodes[At(u, 0)], slots[At(u, 0)] = At(200 + u, 0), []
        heap[200 + u, 0], heap[200 + u, 8], heap[200 + u, 16] = Link(At(u, 0)), Count(0), State(flags(0))
        heap[200 + u, 32] = Link(At(201 + u, 0) if u < count else Null())
    for v in range(2, count + 1):
        heap[1, 16 * v] = Link(At(v, 0))
        slots[At(1, 0)].append(Field(At(1, 16 * v), 0))
    symbols = dict.fromkeys(SYMBOLS, Link(Null())) | {
        SYMBOLS[0]: State(flags(0)), SYMBOLS[1]: State(flags(0)), SYMBOLS[4]: Count(0), "py_gc_head": Link(At(201, 0)),
    }
    first, second = both_ends(heap, symbols, nodes, slots, [], lambda _: room, "recompute_reachability")
    assert first == second and all(first[200 + u, 16].flags.b0 for u in range(1, count + 1))


def test_a_small_bound_is_not_an_end():
    made = RandomHeap(random.Random(1), False)
    world = Tables(lambda p: made.nodes.get(p, Null()), lambda _: Nil(), lambda _: True, Nil(), True, lambda _: lambda _: False)
    memory = Mem(lambda b: lambda o: made.heap.get((b, o), Gone()), lambda x: list(made.symbols.values())[x], 100)
    out = translated.recheck_batch_loop1(1, world, memory, At(40, 32), made.batch, 0)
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
    "child not queued": (SLOTS, "store_i64(context, _MARK_COUNT, count + 1)", "store_i64(context, _MARK_COUNT, count)"),
    "worklist not grown": (SLOTS, "    if count == capacity:", "    if count == capacity + 1:"),
    "hold ignored by the first verdict": (
        COLLECTOR, "        if (kept & _COLLECTOR_HELD) != 0:\n            held = 1\n        store_i64",
        "        if (kept & _COLLECTOR_HELD) != 0:\n            held = 0\n        store_i64",
    ),
    "one owner is not enough": (
        COLLECTOR, "        if load_i64(node, 8) > 0 or (\n            load_i64(obj, 0) == 0",
        "        if load_i64(node, 8) > 1 or (\n            load_i64(obj, 0) == 0",
    ),
    "another flag pins": (
        COLLECTOR, "is_tagged_int(obj) == 0:\n                if (load_i32(obj, 12) & 64) != 0:",
        "is_tagged_int(obj) == 0:\n                if (load_i32(obj, 12) & 32) != 0:",
    ),
    "scheduler roots skipped": (
        COLLECTOR, "        continuation = load_ptr(continuation, 16)\n\n    _visit_scheduler_root_slots()\n",
        "        continuation = load_ptr(continuation, 16)\n",
    ),
    "borrowed native slots skipped": (
        ROOTS, "        if ptr_is_null(slots) == 0 and count > 0:", "        if ptr_is_null(slots) == 0 and borrowed == 0 and count > 0:",
    ),
}


@pytest.mark.parametrize("name", MUTANTS)
def test_a_wrong_source_has_no_proof(name, tmp_path):
    path, old, new = MUTANTS[name]
    text = path.read_text()
    assert text.count(old) == 1, text.count(old)
    for source in (SLOTS, COLLECTOR, ROOTS):
        shutil.copy(source, tmp_path / source.name)
    (tmp_path / path.name).write_text(text.replace(old, new))
    module = extract.translate(str(tmp_path))
    assert module != extract.translate()
    session = Session()
    session._check_source("<mutant>", "pcc.proof.collector_source", module)  # a reserved name
    with pytest.raises(CheckError):
        session.load("pcc.proof.collector_recompute")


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
