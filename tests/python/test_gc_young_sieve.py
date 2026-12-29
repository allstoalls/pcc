"""A young collection gives nodes to possible garbage only, and finds all of it.

The exact verdict (freestanding_gc_backend0_collector.py) costs a node, two
walks and two lookups for each reference. Most young collections have nothing
to judge, and the sieve finds that out with one word for each object. The first
tests run its functions from the runtime's source over random object graphs and
compare them with reachability; the last one runs programs next to CPython.
pcc/proof/young_sieve.py says the same for every graph.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import random
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python
from tests.python.test_gc_mark_color_atomic import _load

SIEVE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/freestanding_gc_young_sieve.py"
TRACKED, YOUNG = 2, 131072


class Heap:
    """Objects with a count, flags and slots, a young log, and the middle generation."""

    def __init__(self):
        self.words, self.globals, self.slots, self.owned = {}, {}, {}, set()
        self.place = 8192
        self.outside_cells, self.nodes, self.noted = set(), [], []
        self.fail_malloc = self.fail_node = False
        ns = self.ns = dict(
            i64=int, c_ptr=int, null=lambda: 0, ptr_is_null=lambda p: int(p == 0), is_tagged_int=lambda p: p & 1,
            ptr_add=lambda p, n: p + n, int_to_ptr=lambda n: n, global_addr=self.address, function_addr=self.function,
            global_load_ptr=lambda name: self.load(self.address(name), 0), malloc=self.malloc, free=self.owned.remove,
            stack_alloc=self.reserve, atomic_load_i64=lambda p, o, order: self.load(p, o),
            atomic_load_i32=lambda p,o,order:self.load(p,o),
            pcc_gc_load_ptr=lambda owner, slot: self.load(slot, 0), pcc_gc_visit_object_readonly_edges=self.readonly_visit,
            pcc_gc_granule_is_object_start=lambda p: 1 if p in self.slots and p not in self.outside_cells else -1,
            pcc_gc_managed_pointer_index_contains=lambda p: int(p in self.outside_cells),
            pcc_gc_materialize_one=self.materialize, pcc_gc_middle_note=self.noted.append, pcc_gc_middle_drop=self.drop)
        for name in ("load_i32", "load_i64", "load_ptr"):
            ns[name] = self.load
        for name in ("store_i32", "store_i64", "store_ptr"):
            ns[name] = self.store
        self.functions = {}
        for node in ast.parse(SIEVE.read_text()).body:
            if isinstance(node, ast.AnnAssign):
                ns[node.target.id] = ast.literal_eval(node.value)
            elif isinstance(node, ast.FunctionDef):
                self.functions[ast.literal_eval(node.decorator_list[0].args[0])] = node.name
                _load(SIEVE, node.name, ns)
        self.store(self.address("pcc_gc_tracking_young_bit"), 0, YOUNG)

    def function(self, name):
        return self.ns[self.functions[name]]

    def address(self, name):
        return self.globals.setdefault(name, self.globals.get(name) or self.reserve(8))

    def reserve(self, size):
        self.place += size + 63 & ~15
        return self.place - (size + 15 & ~15)

    def malloc(self, size):
        if self.fail_malloc:
            return 0
        self.owned.add(self.reserve(size))
        return max(self.owned)

    def load(self, place, offset):
        return self.words.get(place + offset, 0)

    def store(self, place, offset, value):
        assert -2 ** 63 <= value < 2 ** 63
        self.words[place + offset] = value

    def visit(self, obj, visitor, context):
        for number, (role, child) in enumerate(self.slots[obj]):
            slot = obj + 64 + number * 8
            self.store(slot, 0, child)
            visitor(slot, role, context)
        return 1

    def readonly_visit(self,obj,visitor,value_visitor,context):
        for number,(role,child) in enumerate(self.slots[obj]):
            if role==-1:
                value_visitor(child,context)
            else:
                slot=obj+64+number*8
                self.store(slot,0,child)
                visitor(slot,role,context)
        return 2 if any(role==-1 for role,_ in self.slots[obj]) else 1

    def materialize(self, obj):
        if self.fail_node:
            return -1
        self.nodes.append(obj)
        return 1

    def drop(self):
        self.store(self.address("pcc_gc_middle_blocks"), 0, 0)

    def object(self, flags, size):
        obj = self.reserve(1024) + 32
        self.slots[obj] = []
        self.store(obj, 12, flags)
        self.store(obj, -24, size)
        return obj

    def chain(self, name, head, addresses, per):
        """A chain of chunks or blocks: the next one, a count, and the items behind ``head`` bytes."""
        first = 0
        for start in range(0, len(addresses), per):
            chunk = self.reserve(head + per * 8)
            self.store(chunk, 0, first)
            self.store(chunk, 8, len(addresses[start:start + per]))
            for number, address in enumerate(addresses[start:start + per]):
                self.store(chunk, head + number * 8, address)
            first = chunk
        self.store(self.address(name), 0, first)

    def sizes(self):
        return {obj: self.load(obj, -24) for obj in self.slots}


def graph(chance, rejoin):
    """A heap, what the collection looks at, and what of it is reachable."""
    heap = Heap()
    young = [heap.object(TRACKED | YOUNG, chance.randrange(16, 2000)) for _ in range(chance.randrange(1, 30))]
    middle = [heap.object(TRACKED, chance.randrange(16, 2000)) for _ in range(chance.randrange(0, 20))]
    old = [heap.object(TRACKED, chance.randrange(16, 2000)) for _ in range(5)]
    plain = [heap.object(0, chance.randrange(16, 2000)) for _ in range(5)]
    everything = young + middle + old + plain
    view = young + (middle if rejoin else [])
    counts = dict.fromkeys(everything, 0)
    for obj in young + middle + old:
        for _ in range(chance.choice((0, 1, 1, 2, 3))):
            child = chance.choice(everything)
            heap.slots[obj].append((-1 if len(heap.slots[obj]) % 2 == 0 else 0, child))
            counts[child] += 1
        heap.slots[obj] += chance.sample([(0, 0), (0, 41), (3, chance.choice(everything))], chance.randrange(3))
    for obj in everything:
        # References from frames and globals, and a release that stopped before its untrack.
        counts[obj] += chance.choice((0, 0, 0, 1))
        heap.store(obj, 0, counts[obj])
    inside = dict.fromkeys(view, 0)
    for obj in view:
        for role, child in heap.slots[obj]:
            if role != 3 and child in inside:
                inside[child] += 1
    reached = [obj for obj in view if counts[obj] > inside[obj] or counts[obj] == 0]
    for obj in reached:
        reached += [child for role, child in heap.slots[obj] if role != 3 and child in inside and child not in reached]
    log = young + chance.sample(young, len(young) // 4) + [heap.reserve(64)]
    chance.shuffle(log)
    heap.chain("pcc_gc_young_log_chunks", 48, log, 7)
    heap.chain("pcc_gc_middle_blocks", 16, middle + [heap.reserve(64)], 9)
    return heap, young, middle, view, set(reached)


@pytest.mark.parametrize("rejoin", [0, 1])
def test_only_unreachable_objects_get_nodes(rejoin):
    chance = random.Random(7 + rejoin)
    judged = 0
    for _ in range(150):
        heap, young, middle, view, reached = graph(chance, rejoin)
        sizes = heap.sizes()
        assert heap.function("pcc_gc_young_sieve")(rejoin, 1 - rejoin) == len(view) - len(reached)
        assert sorted(heap.nodes) == sorted(set(view) - reached)
        assert heap.sizes() == sizes and not heap.owned
        for obj in view:
            # The verdict decides about the ones with a node. The others were looked at.
            assert heap.load(obj, 12) == (TRACKED if obj in reached else TRACKED | YOUNG)
        assert sorted(heap.noted) == ([] if rejoin else sorted(reached))
        assert bool(heap.load(heap.address("pcc_gc_middle_blocks"), 0)) == (not rejoin and bool(middle) or not rejoin)
        judged += len(heap.nodes)
    assert judged > 20


@pytest.mark.parametrize("rejoin", [0, 1])
def test_a_view_with_an_object_outside_the_cells_is_left_as_it_was(rejoin):
    chance = random.Random(17)
    left = 0
    for _ in range(100):
        heap, young, middle, view, _ = graph(chance, rejoin)
        heap.outside_cells.add(chance.choice(view))
        sizes, blocks = heap.sizes(), heap.load(heap.address("pcc_gc_middle_blocks"), 0)
        assert heap.function("pcc_gc_young_sieve")(rejoin, 1 - rejoin) == -2
        assert heap.sizes() == sizes and not heap.owned and not heap.nodes and not heap.noted
        assert heap.load(heap.address("pcc_gc_middle_blocks"), 0) == blocks
        assert all(heap.load(obj, 12) == TRACKED | YOUNG for obj in young)
        left += 1
    assert left == 100


def test_without_memory_nothing_changes():
    chance = random.Random(27)
    for failing in ("fail_malloc", "fail_node"):
        for _ in range(50):
            heap, young, middle, view, reached = graph(chance, 0)
            setattr(heap, failing, True)
            sizes = heap.sizes()
            wanted = -2 if failing == "fail_malloc" else (-1 if len(reached) < len(view) else 0)
            assert heap.function("pcc_gc_young_sieve")(0, 1) == wanted
            assert heap.sizes() == sizes and not heap.owned
            if wanted < 0:
                assert not heap.noted and all(heap.load(obj, 12) == TRACKED | YOUNG for obj in young)


PROGRAM = '''
import gc
import json
import weakref


class Node:
    def __init__(self, name):
        self.name = name


class Last(Node):
    def __del__(self):
        gone.append("last words of " + self.name)
        if self.name == "phoenix":
            back.append(self)


def watched(name, kind=Node):
    node = kind(name)
    weakref.finalize(node, gone.append, name)
    return node


def pair():
    a, b = watched("pair a"), watched("pair b")
    a.other, b.other = b, a


def through_containers():
    a = watched("through containers")
    a.places = {"list": [1, (2, a)], "set": {frozenset(("x", 3))}}


def hangs_off(living):
    a, b = watched("cycle"), watched("hangs off a cycle")
    a.me, a.leaf, a.alive = a, b, living


def wide():
    a = watched("in a wide tuple")
    a.wide = tuple([a] + [None] * 1000)


def finalized():
    a = Last("finalized")
    a.me = a


def comes_back():
    a = Last("phoenix")
    a.me = a
    a.data = [1, 2, 3]


def deep():
    first = last = watched("deep")
    for _ in range(1500):
        node = Node("link")
        last.next = node
        last = node
    last.next = first


def allocate(count):
    keep = []
    for number in range(count):
        keep.append([number])
    return len(keep)


gone, back = [], []
living = watched("living")
living.me = living
living.list = [living, watched("held by a living one")]
rounds = []
for make in (pair, through_containers, lambda: hangs_off(living), wide, finalized, comes_back, deep):
    make()
    # Which generation it is in when it is dropped depends on the containers
    # that were made before: at most until a full collection.
    for _ in range(12):
        allocate(40000)
        if gone:
            break
    rounds.append(sorted(gone))
    gone.clear()
# What a big drop leaves behind does not wait until as much is made again.
allocate(400000)
pair()
allocate(9000)
rounds.append(sorted(gone))
print(json.dumps([rounds, [node.data for node in back], living.list[1].name, living.me is living, len(living.list)]))
'''


def test_young_collections_free_what_cpython_frees(tmp_path, pcc_runtime_archive):
    source, binary = tmp_path / "sieve.py", tmp_path / "sieve"
    source.write_text(PROGRAM, encoding="utf-8")
    compile_python(str(source), str(binary), runtime_archive=pcc_runtime_archive)
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    host = subprocess.run([sys.executable, "-c", PROGRAM], capture_output=True, text=True, timeout=60, check=True)
    assert json.loads(ran.stdout) == json.loads(host.stdout)
