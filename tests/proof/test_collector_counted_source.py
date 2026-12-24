"""The runtime's source for counted objects beside its translation, on random memories."""

from __future__ import annotations

import os
from pathlib import Path
import random

import pytest

from pcc.proof import collector_counted_source as translated
from pcc.proof import extract, extract_counted
from pcc.proof.collector_counted_memory import Parts
from pcc.proof.memory import (
    At, Bits, Count, Done, Fault, Gone, Link, Mem, Null, Raw, State, Tables, Tagged, Unfinished, Zero,
)
from pcc.proof.prelude import Nil, Tt
from tests.proof.test_collector_source import Machine, MemoryFault, functions

NAMES = (
    "pcc_gc_full_worker_shutdown", "pcc_gc_full_concurrent", "pcc_gc_full_phase", "pcc_gc_full_worker", "pcc_gc_backend_frozen",
    "pcc_counted_objects_ready", "pcc_gc_backend4_auto_step_pending",
)
SHUTDOWN, CONCURRENT, PHASE, WORKER, _, READY, PENDING = range(len(NAMES))
FIRST = 11  # the number of the first of these globals
NONE = tuple(Count(0) for _ in NAMES)


def runtime_constants():
    module = extract.Module()
    module.parse(os.path.join(extract.RUNTIME, extract_counted.CONSTANTS))
    return module.constants


CONSTANTS = runtime_constants()
BITS = {CONSTANTS[name]: bit for name, bit in extract_counted.HEADER_FLAGS.items()}
CODE = [functions(name, [function for function, _ in found]) for name, found in extract_counted.COUNTED]


def test_the_globals_are_numbered_as_listed():
    text = Path(translated.__file__).read_text("utf-8")
    for number, name in enumerate(NAMES, FIRST):
        assert f"``Global({number})`` is ``{name}``." in text


class Runtime(Machine):
    """The model memory, with words that can be a number or an address."""

    def __init__(self, heap, symbols, room, limit, gate, batch, publish, register):
        super().__init__(heap, symbols, {}, {}, (), room, limit)
        self.gate, self.batch, self.frames_left = gate, batch, set()
        self.names.update({
            **{name: value for name, value in CONSTANTS.items() if name.startswith("PY")},
            "memset": self.memset,
            "call_void_ptr_i64_ptr": lambda visitor, place, role, context: visitor(place, role, context),
            "atomic_load_i32": lambda p, o, order: self.load_i32(p, o),
            "atomic_store_i32": lambda p, o, value, order: self.store_i32(p, o, value),
            "atomic_cas_i32": self.swap,
            "atomic_rmw_i32": self.set_flag,
            "py_gc_track": lambda p: self.flag(p, "PY_FLAG_GC_TRACKED", True),
            "py_gc_untrack": lambda p: self.flag(p, "PY_FLAG_GC_TRACKED", False),
            "pcc_gc_free_object_memory": self.free,
            "pcc_allocator_alloc_object": self.malloc,
            "pcc_allocator_object_publish_fresh": publish,
            "pcc_gc_pointer_register": register,
            "_concurrent_batch": self.run_batch,
            "_stop": lambda _: None,
            **dict.fromkeys(extract_counted.SILENT, lambda *_: None),
            **dict.fromkeys(extract_counted.GATES, self.pass_gate),
        })

    def block(self, size):
        """Storage with a cell at each place where eight bytes fit."""
        made = At(self.next, 0)
        self.heap.update({(self.next, offset): Raw() for offset in range(size - 7)})
        self.next += 1
        return made

    def stack_alloc(self, size):
        made = self.block(size)
        self.frames_left.add(made.block)
        return made

    def malloc(self, size):
        return self.block(size) if self.room(self.next) else Null()

    def pass_gate(self, *_):
        self.symbols = self.gate(self.symbols)

    def run_batch(self):
        self.symbols, outcome = self.batch(self.symbols)
        return outcome

    def load_i64(self, p, offset):
        found = self.load(p, offset, Count, Link, Zero)
        if isinstance(found, Zero):
            return 0
        if isinstance(found, Count):
            return found.count
        match found.target:
            case Null():
                return 0
            case Tagged(n):
                return 2 * n + 1
            case At(block, at):
                return (block << 20) + at

    def load_i32(self, p, offset):
        found = self.load(p, offset, State, Count, Zero)
        if isinstance(found, State):
            return sum(flag for flag, bit in BITS.items() if getattr(found.flags, f"b{bit}"))
        return found.count if isinstance(found, Count) else 0

    def store(self, p, offset, new):
        self.load(p, offset, type(new), Raw, Zero)
        table, key = self.key(p, offset)
        table[key] = new

    def store_i32(self, p, offset, value):
        self.store(p, offset, Count(value))

    def flag(self, p, name, on):
        found = self.load(p, 12, State, Zero)
        values = [getattr(found.flags, f"b{bit}") if isinstance(found, State) else False for bit in range(7)]
        values[extract_counted.HEADER_FLAGS[name]] = on
        self.store(p, 12, State(Bits(*values)))

    def set_flag(self, kind, p, offset, flag, order):
        assert (kind, offset) == ("or", 12)
        self.flag(p, next(name for name in extract_counted.HEADER_FLAGS if CONSTANTS[name] == flag), True)

    def swap(self, p, offset, expected, new, *orders):
        old = self.load_i32(p, offset)
        if old == expected:
            self.store_i32(p, offset, new)
        return old

    def memset(self, p, value, size):
        assert value == 0 and p.offset == 0
        for key in [key for key in self.heap if key[0] == p.block and key[1] < size]:
            self.heap[key] = Zero()


def both_ends(
    heap, symbols, room, entry, arguments, gate=lambda names: names, batch=None, publish=lambda p: 1, register=lambda p: 1, visitor=None,
):
    """The result and all words, after the source and after its translation. None is a fault."""
    limit = max((block for block, _ in heap), default=0) + 1
    machine = Runtime(heap, dict(zip(NAMES, symbols)), room, limit, gate, batch, publish, register)
    for code in CODE:
        exec(code, machine.names)
    theirs = [lambda p, role, _: visitor[0](machine, p, role), Null()] if visitor else []
    try:
        result = machine.names[entry](*arguments, *theirs)
        kept = {key: cell for key, cell in machine.heap.items() if key[0] not in machine.frames_left}
        first = present(kept), tuple(machine.symbols.values()), result
    except MemoryFault:
        first = None

    def moved(m, change):
        names = change(dict(zip(NAMES, (m.globals(FIRST + i) for i in range(len(NAMES))))))
        return Mem(m.heap, lambda x: names[NAMES[x - FIRST]], m.next)

    def batched(m):
        outcomes = []

        def change(names):
            names, outcome = batch(names)
            outcomes.append(outcome)
            return names

        after = moved(m, change)
        return Done(after, outcomes[0])

    host = Parts(lambda m: moved(m, gate), publish, register, batched, lambda m: Done(m, Tt()))
    world = Tables(lambda p: Null(), lambda p: Nil(), room, Nil(), True, lambda n: lambda p: False)
    memory = Mem(lambda b: lambda o: heap.get((b, o), Gone()), lambda x: symbols[x - FIRST], limit)
    ours = entry.lstrip("_")
    mine = [lambda m: lambda p: lambda role: visitor[1](m, p, role), Null()] if visitor else []
    fuel = () if ours == "pcc_rt_object_free" else (1000,)
    out = getattr(translated, ours)(*fuel, world, host, memory, *arguments, *mine)
    assert not isinstance(out, Unfinished)
    if isinstance(out, Fault):
        return first, None
    cells = {key: out.memory.heap(key[0])(key[1]) for key in {*heap, *machine.heap}}
    value = None if out.value == Tt() else out.value
    return first, (present(cells), tuple(out.memory.globals(FIRST + i) for i in range(len(NAMES))), value)


def present(cells):
    return {key: cell for key, cell in cells.items() if not isinstance(cell, Gone)}


def random_object(rng):
    """A descriptor in block 1, an object in block 2 with raw words, fixed slots and elements, and what its slots name."""
    raw, fixed, each = rng.randrange(3), rng.randrange(4), rng.randrange(2)
    elements, first = rng.randrange(4), 32 + 8 * raw
    words = (2, first + 8 * fixed, 8 * each or rng.choice([0, 1, 8]), first, fixed, each, rng.randrange(9))
    heap = {(1, 8 * i): Count(word) for i, word in enumerate(words)}
    children = range(3, 6)
    heap |= {(child, 0): Count(rng.randrange(3, 6)) for child in children}
    heap |= {
        (2, 0): Count(1), (2, 8): Count(35), (2, 12): State(Bits(False, True, *[False] * 5)), (2, 16): Link(At(1, 0)), (2, 24): Count(elements),
    }
    heap |= {(2, 32 + 8 * i): Count(rng.randrange(100)) for i in range(raw)}
    if not each and rng.random() < 0.5:  # A dead object that the code keeps: the word links the next one.
        heap[2, 24] = Link(At(rng.choice(children), 0))
    for i in range(fixed + each * elements):
        heap[2, first + 8 * i] = rng.choice([
            Zero(), Link(Null()), Count(4 * rng.randrange(9) + rng.randrange(1, 4)), Link(Tagged(rng.randrange(9))),
            *(Link(At(rng.choice(children), 0)) for _ in range(5)),
        ])
    return heap


# -- the walk over the slots -------------------------------------------------

def changed(m, key, cell):
    return Done(Mem(lambda b: lambda o: cell if (b, o) == key else m.heap(b)(o), m.globals, m.next), Tt())


def subtract(machine, place, role):
    """A visitor that takes a count from what the slot names."""
    child = machine.load_ptr(place, 0)
    machine.store_i64(child, 0, machine.load_i64(child, 0) - role)


def subtract_model(m, place, role):
    slot = m.heap(place.block)(place.offset)
    if not isinstance(slot, Link) or not isinstance(slot.target, At):
        return Fault()
    key = slot.target.block, slot.target.offset
    found = m.heap(key[0])(key[1])
    return changed(m, key, Count(found.count - role)) if isinstance(found, Count) else Fault()


def clear(machine, place, role):
    machine.store_ptr(place, 0, Null())


def clear_model(m, place, role):
    key = place.block, place.offset
    return changed(m, key, Link(Null())) if isinstance(m.heap(key[0])(key[1]), Link) else Fault()


@pytest.mark.parametrize("visitor", [(subtract, subtract_model), (clear, clear_model)], ids=["subtract", "clear"])
@pytest.mark.parametrize("broken", [False, True], ids=["whole", "broken"])
def test_the_walks_agree(visitor, broken):
    rng = random.Random(f"walk {broken}")
    faults = calls = 0
    for _ in range(200):
        heap = random_object(rng)
        if broken:
            heap[rng.choice(sorted(heap))] = Gone()
        first, second = both_ends(heap, NONE, lambda _: True, "pcc_gc_visit_object_slots", [At(2, 0)], visitor=visitor)
        assert first == second
        faults += first is None
        calls += first is not None and any(first[0][key] != cell for key, cell in present(heap).items())
    assert calls >= 20, calls
    assert faults >= 10 if broken else faults == 0, faults


# -- the storage -------------------------------------------------------------

def thread_ends(names):
    """The collector thread leaves while this one waits."""
    return {**names, "pcc_gc_full_worker": Count(0)}


@pytest.mark.parametrize("case", ["room", "full", "refused", "large", "first", "wrong"])
def test_the_allocations_agree(case):
    rng = random.Random(f"allocate {case}")
    made = 0
    for _ in range(100):
        heap, elements = random_object(rng), rng.randrange(6)
        if case == "wrong":
            key, value = rng.choice([((1, 0), 1), ((1, 8), 24), ((1, 16), -8), (None, -1), (None, (1 << 48) + 1)])
            if key:
                heap[key] = Count(value)
            else:
                elements = value
        symbols = list(NONE)
        symbols[READY], symbols[PENDING] = Count(int(case != "first")), Count(rng.randrange(2))
        if case == "first":
            symbols[CONCURRENT], symbols[WORKER] = Count(rng.choice([-1, 0, 1, 2])), Count(rng.randrange(2))
        published, registered = {"refused": (0, -1), "large": (0, 1)}.get(case, (1, 1))
        first, second = both_ends(
            heap, tuple(symbols), lambda _: case != "full", "pcc_rt_object_alloc", [At(1, 0), elements], gate=thread_ends,
            publish=lambda p: published, register=lambda p: registered,
        )
        assert first == second and first is not None
        made += first[2] != Null()
        if case == "first":
            assert (first[1][CONCURRENT], first[1][WORKER], first[1][READY]) == (Count(-1), Count(0), Count(1))
    assert made == (100 if case in ("room", "large", "first") else 0), made


@pytest.mark.parametrize("broken", [False, True], ids=["whole", "broken"])
def test_the_releases_agree(broken):
    rng = random.Random(f"free {broken}")
    for _ in range(100):
        heap = random_object(rng)
        heap[2, 12] = rng.choice([Zero(), State(Bits(*(rng.random() < 0.5 for _ in range(7))))])
        if broken:
            heap[2, rng.choice([0, 12])] = Gone()
        first, second = both_ends(heap, NONE, lambda _: True, "pcc_rt_object_free", [At(2, 0)])
        assert first == second
        assert (first is None) == broken
        assert broken or all(block != 2 for block, _ in first[0])


# -- the switch of the collector thread --------------------------------------

def batch(names):
    phase = names["pcc_gc_full_phase"].count
    return {**names, "pcc_gc_full_phase": Count(max(phase - 1, 0))}, phase % 4


def test_the_switch_and_the_thread_agree():
    rng = random.Random("thread")
    ran = 0
    for _ in range(200):
        symbols = [Count(rng.randrange(2)) for _ in NAMES]
        symbols[SHUTDOWN], symbols[PHASE] = Count(int(rng.random() < 0.2)), Count(rng.randrange(6))
        symbols[CONCURRENT] = Count(rng.choice([-1, 0, 1, 2]))
        symbols, barred = tuple(symbols), symbols[CONCURRENT] == Count(-1)
        for enabled in (-3, -1, 0, 1, 5):
            first, second = both_ends({}, symbols, lambda _: True, "pcc_gc_backend0_full_set_concurrent", [enabled])
            assert first == second and first is not None
            assert not barred or first[1] == symbols
        first, second = both_ends({}, symbols, lambda _: True, "_prepare", [], gate=thread_ends)
        assert first == second and first is not None
        assert first[1][CONCURRENT] == Count(-1) and first[1][READY] == Count(1)
        # The thread takes one batch and then sees that it is switched off, so that it ends.
        first, second = both_ends(
            {}, symbols, lambda _: True, "pcc_gc_backend0_full_worker_main", [Null()],
            batch=lambda names: ({**batch(names)[0], "pcc_gc_full_concurrent": Count(0)}, batch(names)[1]), gate=thread_ends,
        )
        assert first == second and first is not None
        moved = first[1][PHASE] != symbols[PHASE]
        ran += moved
        assert not (moved and barred)
    assert ran >= 20, ran
