"""A set's table transactions hold the set's own container lock.

The Stage2 link of the compiler's own closure spent a fifth of its graph-lock
waits in set.add and `in` on sets of tagged ints that no other carrier
touched (native_object._validate_packed_relocations, 2026-12-05): every set
transaction took the one global graph lock. As for dicts (py_dict
_dict_table_lock), in container mode (GC0 without the provenance probe)
every transaction on a set's table now holds the set's container lock, and
a contains or an add of a tagged int or an exact str holds it alone: the
probe and the equality of those keys run no callback, and an insert retains
the key with pcc_gc_try_init_ptr_locked. A remove of such a key and a pop of
any key hold it alone too, and move the table's reference out. Every other
transaction keeps the
graph lock outside the container lock, so a table replacement (_rehash,
which frees the old table) excludes both. An equal-hash key of another type
(1 against True or 1.0, a user __eq__) and a table at its growth threshold
take the rooted operation. The concurrent collector scans a set under the
same container lock.
"""

from __future__ import annotations

import ast
from pathlib import Path
import types

import pytest

from pcc.runtime.py import py_abi_constants as abi

ROOT = Path(__file__).resolve().parents[2]
SET_SOURCE = ROOT / "pcc/runtime/py/py_set.py"
COLLECTOR_SOURCE = ROOT / "pcc/runtime/py/freestanding_gc_backend0_incremental.py"

SIZE, CAPACITY, FILL, ENTRIES = 16, 24, 32, 40


class Heap:
    def __init__(self):
        self.words = {}
        self.next = 1 << 20
        self.refs = {}
        self.texts = {}
        self.calls = []
        self.graph = 0
        self.table = []
        self.dummy = 0x40
        self.rejected = set()
        self.flags = {
            "pcc_gc_refcount_atomic": 1,
            "pcc_diagnostics_runtime_log_fast_state": 0,
            "pcc_gc_foreign_lease_active": 0,
            "pcc_gc_list_container_mode": 1,
        }

    def alloc(self, size):
        address = self.next
        self.next += size + 64
        return address

    def string(self, text):
        address = self.alloc(32)
        self.words[address + abi.PYOBJECTHEADER_TYPE_TAG_OFFSET] = abi.PY_TYPE_STR
        self.texts[address] = text
        self.refs[address] = 1
        return address

    def heap_int(self):
        address = self.alloc(32)
        self.words[address + abi.PYOBJECTHEADER_TYPE_TAG_OFFSET] = abi.PY_TYPE_INT
        self.refs[address] = 1
        return address

    @staticmethod
    def tagged(value):
        return (value << 1) | 1

    def set(self, keys, capacity=8, tombstones=()):
        """keys: (position, key, hash) triples placed as the probe finds them."""
        s = self.alloc(48)
        entries = self.alloc(capacity * 16 + 16)
        for position, key, hash_value in keys:
            self.store(entries, position * 16, hash_value)
            self.store(entries, position * 16 + 8, key)
        for position in tombstones:
            self.store(entries, position * 16 + 8, self.dummy)
        self.store(s, SIZE, len(keys))
        self.store(s, CAPACITY, capacity)
        self.store(s, FILL, len(keys) + len(tombstones))
        self.store(s, ENTRIES, entries)
        return s

    def state(self, s):
        """The set's header words, its table's slots and the version."""
        capacity = self.load(s, CAPACITY)
        entries = self.load(s, ENTRIES)
        return (
            self.load(s, SIZE), capacity, self.load(s, FILL), entries,
            tuple((self.load(entries, i * 16), self.load(entries, i * 16 + 8))
                  for i in range(capacity)),
            self.load(entries, capacity * 16),
        )

    def key_at(self, s, position):
        return self.load(self.load(s, ENTRIES), position * 16 + 8)

    def hash_at(self, s, position):
        return self.load(self.load(s, ENTRIES), position * 16)

    def version(self, s):
        return self.load(self.load(s, ENTRIES), self.load(s, CAPACITY) * 16)

    def load(self, address, offset=0, *_):
        if isinstance(address, str):
            return self.flags[address]
        return self.words.get(address + offset, 0)

    def store(self, address, offset, value, *_):
        self.words[address + offset] = value

    def global_load_ptr(self, name):
        assert name == "py_set_dummy"
        return self.dummy

    def locked(self):
        """Inside a transaction on a set: its container lock in container
        mode, the graph lock otherwise."""
        if self.flags["pcc_gc_list_container_mode"]:
            return len(self.table) == 1
        return self.graph == 1

    def try_init(self, destination, source):
        assert self.locked(), "retain outside the set's transaction"
        assert self.load(destination) == 0, "retain into an occupied field"
        value = self.load(source)
        if value in self.rejected:
            return 0
        if not value & 1:
            self.refs[value] += 1
        self.store(destination, 0, value)
        return 1

    def decref(self, value):
        assert self.graph == 0 and not self.table, "a finalizer inside a transaction"
        if not value & 1:
            self.refs[value] -= 1

    def str_eq(self, left, right):
        assert self.locked(), "equality outside the set's transaction"
        return 1 if self.texts[left] == self.texts[right] else 0

    def lock(self):
        assert self.graph == 0 and not self.table, "graph lock inside a container lock"
        self.graph = 1
        self.calls.append(("lock",))

    def unlock(self):
        assert self.graph == 1 and not self.table
        self.graph = 0
        self.calls.append(("unlock",))

    def table_lock(self, s):
        assert not self.table, "a container lock holder takes no second one"
        self.table = [s]
        self.calls.append(("table_lock", s))

    def table_unlock(self, s):
        assert self.table == [s]
        self.table = []
        self.calls.append(("table_unlock", s))

    def table_lock_pair(self, a, b):
        assert not self.table, "a container lock holder takes no second one"
        self.table = [a, b]
        self.calls.append(("table_lock_pair", a, b))

    def table_unlock_pair(self, a, b):
        assert self.table == [a, b]
        self.table = []
        self.calls.append(("table_unlock_pair", a, b))


def _source_functions(path, names):
    tree = ast.parse(path.read_text())
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert sorted(node.name for node in nodes) == sorted(names)
    return compile(ast.Module(nodes, type_ignores=[]), str(path), "exec")


def _functions(heap, names):
    namespace = {name: getattr(abi, name) for name in dir(abi) if name.isupper()}
    namespace.update({
        "load_i32": heap.load, "load_i64": heap.load, "load_ptr": heap.load,
        "atomic_load_i32": heap.load, "atomic_load_i64": heap.load,
        "store_ptr": heap.store, "store_i64": heap.store, "atomic_store_i64": heap.store,
        "global_addr": lambda name: name,
        "global_load_ptr": heap.global_load_ptr,
        "ptr_add": lambda pointer, offset: pointer + offset,
        "ptr_is_null": lambda pointer: pointer == 0,
        "ptr_eq": lambda left, right: 1 if left == right else 0,
        "is_tagged_int": lambda value: value & 1,
        "null": lambda: 0,
        "stack_alloc": heap.alloc,
        "pcc_py_gc_minor_graph_lock": heap.lock,
        "pcc_py_gc_minor_graph_unlock": heap.unlock,
        "pcc_container_lock": heap.table_lock,
        "pcc_container_unlock": heap.table_unlock,
        "pcc_container_lock_pair": heap.table_lock_pair,
        "pcc_container_unlock_pair": heap.table_unlock_pair,
        "pcc_gc_try_init_ptr_locked": heap.try_init,
        "py_str_eq": heap.str_eq,
        "py_decref": heap.decref,
        "_maybe_grow": lambda s: heap.calls.append(("grow", s)),
    })
    code = _source_functions(SET_SOURCE, names)
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            namespace[const.co_name] = types.FunctionType(const, namespace)
    return namespace


LOCK_NAMES = ["_set_table_lock", "_set_table_unlock", "_set_read_lock", "_set_read_unlock",
              "_set_graph_table_lock", "_set_graph_table_unlock",
              "_set_graph_table_lock_pair", "_set_graph_table_unlock_pair"]
SCALAR_NAMES = ["_set_gc0_admitted_locked", "_set_scalar_key_kind", "_set_scalar_gc0_locked",
                "_set_take_entry_locked", "_set_pop_gc0_locked",
                "_set_call_bump_version", "_perturb_shift5"] + LOCK_NAMES

CONTAINS, REMOVE, ADD = 0, 1, 2


def _alone(s):
    return [("table_lock", s), ("table_unlock", s)]


def test_contains_of_a_tagged_int_holds_only_the_set_lock():
    heap = Heap()
    present = heap.tagged(3)
    s = heap.set([(3, present, 3)])
    ns = _functions(heap, SCALAR_NAMES)
    assert ns["_set_scalar_gc0_locked"](s, present, 1, 3, CONTAINS) == 1
    assert ns["_set_scalar_gc0_locked"](s, heap.tagged(4), 1, 4, CONTAINS) == 0
    # A tagged int sharing the hash is another value: probing goes on.
    assert ns["_set_scalar_gc0_locked"](s, heap.tagged(11), 1, 3, CONTAINS) == 0
    assert heap.calls == _alone(s) * 3


def test_add_below_the_growth_threshold_holds_only_the_set_lock():
    # The insert knows the fill it made under the set's lock. Below the
    # threshold it does not look again through _maybe_grow, whose reads
    # take the graph lock.
    heap = Heap()
    s = heap.set([(3, heap.tagged(3), 3)])
    item = heap.tagged(5)
    before = heap.version(s)
    ns = _functions(heap, SCALAR_NAMES)
    assert ns["_set_scalar_gc0_locked"](s, item, 1, 5, ADD) == 0
    assert (heap.key_at(s, 5), heap.hash_at(s, 5)) == (item, 5)
    assert (heap.load(s, SIZE), heap.load(s, FILL)) == (2, 2)
    assert heap.version(s) == before + 1
    assert heap.calls == _alone(s)


def test_add_that_crosses_the_growth_threshold_grows_after_the_transaction():
    heap = Heap()
    keys = [(position, heap.tagged(position), position) for position in range(5)]
    s = heap.set(keys)  # fill 5 == 8 * 2 // 3: this insert crosses it
    item = heap.tagged(7)
    ns = _functions(heap, SCALAR_NAMES)
    assert ns["_set_scalar_gc0_locked"](s, item, 1, 7, ADD) == 0
    assert (heap.key_at(s, 7), heap.load(s, SIZE), heap.load(s, FILL)) == (item, 6, 6)
    assert heap.calls == _alone(s) + [("grow", s)]


def test_add_reuses_the_first_tombstone_on_the_probe_path():
    heap = Heap()
    s = heap.set([], tombstones=(5,))
    item = heap.tagged(5)
    ns = _functions(heap, SCALAR_NAMES)
    assert ns["_set_scalar_gc0_locked"](s, item, 1, 5, ADD) == 0
    assert heap.key_at(s, 5) == item
    # Size counts the key; fill already counted the tombstone.
    assert (heap.load(s, SIZE), heap.load(s, FILL)) == (1, 1)


def test_add_of_a_present_key_changes_nothing():
    heap = Heap()
    item = heap.tagged(3)
    s = heap.set([(3, item, 3)])
    before = heap.state(s)
    ns = _functions(heap, SCALAR_NAMES)
    assert ns["_set_scalar_gc0_locked"](s, item, 1, 3, ADD) == 1
    assert heap.state(s) == before
    assert heap.calls == _alone(s)


def test_exact_str_keys_compare_by_content_and_retain_on_insert():
    heap = Heap()
    stored, equal, other = heap.string("alpha"), heap.string("alpha"), heap.string("beta")
    s = heap.set([(2, stored, 42)])
    ns = _functions(heap, SCALAR_NAMES)
    assert ns["_set_scalar_gc0_locked"](s, equal, 2, 42, CONTAINS) == 1
    assert ns["_set_scalar_gc0_locked"](s, equal, 2, 42, ADD) == 1
    assert heap.refs[equal] == 1 and heap.key_at(s, 2) == stored
    # Same hash, other text: the probe continues to the next free slot.
    assert ns["_set_scalar_gc0_locked"](s, other, 2, 42, ADD) == 0
    assert heap.refs[other] == 2 and heap.load(s, SIZE) == 2


def test_remove_leaves_a_tombstone_and_releases_the_key_after_the_transaction():
    heap = Heap()
    stored, equal = heap.string("alpha"), heap.string("alpha")
    s = heap.set([(2, stored, 42), (3, heap.tagged(3), 3)])
    before = heap.version(s)
    ns = _functions(heap, SCALAR_NAMES)
    assert ns["_set_scalar_gc0_locked"](s, equal, 2, 42, REMOVE) == 1
    assert heap.refs == {stored: 0, equal: 1}
    assert (heap.key_at(s, 2), heap.load(s, SIZE), heap.load(s, FILL)) == (heap.dummy, 1, 2)
    assert heap.version(s) == before + 1
    assert ns["_set_scalar_gc0_locked"](s, heap.tagged(3), 1, 3, REMOVE) == 1
    assert (heap.load(s, SIZE), heap.load(s, FILL)) == (0, 2)
    absent = heap.state(s)
    assert ns["_set_scalar_gc0_locked"](s, equal, 2, 42, REMOVE) == 0
    assert heap.state(s) == absent and heap.refs[equal] == 1
    assert heap.calls == _alone(s) * 3


def _finger(heap, s):
    return heap.load(heap.load(s, ENTRIES), heap.load(s, CAPACITY) * 16 + 8)


def test_pop_moves_the_reference_and_goes_on_after_the_last_pop():
    heap = Heap()
    key = heap.heap_int()  # a pop compares nothing: every key type qualifies
    s = heap.set([(1, heap.tagged(1), 1), (4, key, 4), (6, heap.tagged(6), 6)], tombstones=(0,))
    ns = _functions(heap, SCALAR_NAMES)
    pop = ns["_set_pop_gc0_locked"]
    assert (pop(s), _finger(heap, s)) == (heap.tagged(1), 2)
    before = heap.version(s)
    assert (pop(s), _finger(heap, s)) == (key, 5)
    assert heap.refs[key] == 1 and heap.version(s) == before + 1
    # An add behind the finger is found after the search wraps.
    assert ns["_set_scalar_gc0_locked"](s, heap.tagged(2), 1, 2, ADD) == 0
    assert (pop(s), pop(s)) == (heap.tagged(6), heap.tagged(2))
    assert (heap.load(s, SIZE), heap.load(s, FILL)) == (0, 5)
    empty = heap.state(s)
    assert pop(s) == 0 and heap.state(s) == empty
    assert heap.calls == _alone(s) * 6


def test_an_unadmitted_pop_or_remove_changes_nothing():
    heap = Heap()
    item = heap.tagged(3)
    s = heap.set([(3, item, 3)])
    heap.flags["pcc_gc_refcount_atomic"] = 0
    before = heap.state(s)
    ns = _functions(heap, SCALAR_NAMES)
    assert ns["_set_pop_gc0_locked"](s) == 0
    assert ns["_set_scalar_gc0_locked"](s, item, 1, 3, REMOVE) == -1
    assert heap.state(s) == before


@pytest.mark.parametrize("kind_of_item", ["tagged", "str"])
def test_an_equal_hash_key_of_another_type_takes_the_rooted_operation(kind_of_item):
    # 1 == True == 1.0 and a user __eq__: only the rooted path may compare.
    heap = Heap()
    s = heap.set([(3, heap.heap_int(), 3)])
    item = heap.tagged(3) if kind_of_item == "tagged" else heap.string("x")
    kind = 1 if kind_of_item == "tagged" else 2
    before = heap.state(s)
    ns = _functions(heap, SCALAR_NAMES)
    assert ns["_set_scalar_gc0_locked"](s, item, kind, 3, CONTAINS) == -1
    assert ns["_set_scalar_gc0_locked"](s, item, kind, 3, ADD) == -1
    assert ns["_set_scalar_gc0_locked"](s, item, kind, 3, REMOVE) == -1
    assert heap.state(s) == before


def test_a_table_past_its_growth_threshold_takes_the_rooted_operation():
    heap = Heap()
    keys = [(position, heap.tagged(position), position) for position in range(6)]
    s = heap.set(keys)  # fill 6 > 8 * 2 // 3
    before = heap.state(s)
    ns = _functions(heap, SCALAR_NAMES)
    assert ns["_set_scalar_gc0_locked"](s, heap.tagged(7), 1, 7, ADD) == -1
    assert heap.state(s) == before
    assert ns["_set_scalar_gc0_locked"](s, heap.tagged(7), 1, 7, CONTAINS) == 0
    assert ns["_set_scalar_gc0_locked"](s, heap.tagged(2), 1, 2, CONTAINS) == 1


@pytest.mark.parametrize("previous", ["empty", "tombstone"])
def test_a_refused_retain_restores_the_slot(previous):
    heap = Heap()
    s = heap.set([], tombstones=(5,) if previous == "tombstone" else ())
    item = heap.string("refused")
    heap.rejected.add(item)
    before = heap.state(s)
    ns = _functions(heap, SCALAR_NAMES)
    assert ns["_set_scalar_gc0_locked"](s, item, 2, 5, ADD) == -1
    assert heap.state(s) == before and heap.refs[item] == 1
    assert ("grow", s) not in heap.calls


@pytest.mark.parametrize("flag,value", [
    ("pcc_gc_refcount_atomic", 0),
    ("pcc_diagnostics_runtime_log_fast_state", 1),
    ("pcc_gc_foreign_lease_active", -1),
])
def test_unadmitted_transactions_change_nothing(flag, value):
    heap = Heap()
    item = heap.tagged(3)
    s = heap.set([(3, item, 3)])
    heap.flags[flag] = value
    before = heap.state(s)
    ns = _functions(heap, SCALAR_NAMES)
    assert ns["_set_scalar_gc0_locked"](s, item, 1, 3, CONTAINS) == -1
    assert ns["_set_scalar_gc0_locked"](s, heap.tagged(4), 1, 4, ADD) == -1
    assert heap.state(s) == before


def test_without_container_mode_the_transaction_is_a_graph_transaction():
    heap = Heap()
    heap.flags["pcc_gc_list_container_mode"] = 0
    item = heap.tagged(5)
    s = heap.set([])
    ns = _functions(heap, SCALAR_NAMES)
    assert ns["_set_scalar_gc0_locked"](s, item, 1, 5, ADD) == 0
    assert ns["_set_scalar_gc0_locked"](s, item, 1, 5, CONTAINS) == 1
    assert heap.calls == [("lock",), ("unlock",), ("lock",), ("unlock",)]


def test_key_kinds_are_tagged_ints_and_exact_strs():
    heap = Heap()
    ns = _functions(heap, SCALAR_NAMES)
    assert ns["_set_scalar_key_kind"](heap.tagged(9)) == 1
    assert ns["_set_scalar_key_kind"](heap.string("s")) == 2
    assert ns["_set_scalar_key_kind"](heap.heap_int()) == 0


@pytest.mark.parametrize("container_mode", [1, 0])
def test_graph_transactions_take_the_table_locks_inside_the_graph_lock(container_mode):
    heap = Heap()
    heap.flags["pcc_gc_list_container_mode"] = container_mode
    ns = _functions(heap, LOCK_NAMES)
    a, b = heap.set([]), heap.set([])
    ns["_set_graph_table_lock"](a)
    ns["_set_graph_table_unlock"](a)
    ns["_set_graph_table_lock_pair"](a, b)
    ns["_set_graph_table_unlock_pair"](a, b)
    if container_mode:
        assert heap.calls == [
            ("lock",), ("table_lock", a), ("table_unlock", a), ("unlock",),
            ("lock",), ("table_lock_pair", a, b), ("table_unlock_pair", a, b), ("unlock",),
        ]
    else:
        assert heap.calls == [("lock",), ("unlock",)] * 2


def _called_names(node):
    return {call.func.id for call in ast.walk(node)
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)}


def test_only_the_lock_helpers_take_the_graph_lock():
    # A contains or add of a tagged int or str holds only the set's lock, so
    # any transaction that read the table under the graph lock alone could
    # see a half-made insert or a table being freed by _rehash.
    tree = ast.parse(SET_SOURCE.read_text())
    takers = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)
              and "pcc_py_gc_minor_graph_lock" in _called_names(node)}
    assert takers == {"_set_read_lock", "_set_graph_table_lock", "_set_graph_table_lock_pair"}


def test_scalar_entry_tries_the_one_transaction_before_rooting():
    tree = ast.parse(SET_SOURCE.read_text())
    entry = next(node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name == "_set_scalar_rooted")
    lines = {}
    for call in ast.walk(entry):
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name):
            lines[call.func.id] = min(call.lineno, lines.get(call.func.id, call.lineno))
    # Contains and add of a tagged int or str register no root frame.
    assert lines["_set_scalar_gc0_locked"] < lines["pcc_gc_frame_enter"]


GROWTH_NAMES = ["_maybe_grow", "_rehash", "_rehash_find_empty_slot", "_alloc_entries",
                "_entry_key", "_perturb_shift5"] + LOCK_NAMES


def _growth(heap, during_allocation):
    """The real growth functions; ``during_allocation(size)`` is what other
    carriers do while the new tables are allocated, and returns False when
    that allocation fails."""
    freed = []

    def malloc(size):
        assert heap.graph == 0 and not heap.table, "allocation inside a transaction"
        return heap.alloc(size) if during_allocation(size) else 0

    ns = _functions(heap, GROWTH_NAMES)
    ns.update({
        "malloc": malloc,
        "free": lambda pointer: freed.append(pointer) if pointer else None,
        "memset": lambda pointer, byte, size: None,
        "pcc_gc_load_ptr": lambda owner, field: heap.load(field),
    })
    return ns, freed


def _keys(heap, s):
    return {heap.key_at(s, position) for position in range(heap.load(s, CAPACITY))} - {0, heap.dummy}


def test_growth_finishes_while_other_carriers_change_the_set():
    # Comparing the size and the fill with those read before the allocation
    # made growth give up after eight changes, with the table still full.
    heap = Heap()
    s = heap.set([(position, heap.tagged(position), position) for position in range(6)])
    old_entries = heap.load(s, ENTRIES)
    present = [False]

    def toggle(size):
        if size == 16 * 16 + 16:  # once for each new table
            key_field = old_entries + 7 * 16 + 8
            if not heap.load(key_field):
                heap.store(s, FILL, 7)
            present[0] = not present[0]
            heap.store(old_entries, 7 * 16, 7)
            heap.store(key_field, 0, heap.tagged(7) if present[0] else heap.dummy)
            heap.store(s, SIZE, 7 if present[0] else 6)
        return True

    ns, freed = _growth(heap, toggle)
    assert ns["_maybe_grow"](s) == 0
    assert (heap.load(s, SIZE), heap.load(s, CAPACITY), heap.load(s, FILL)) == (7, 16, 7)
    assert _keys(heap, s) == {heap.tagged(position) for position in (0, 1, 2, 3, 4, 5, 7)}
    assert old_entries in freed and heap.load(s, ENTRIES) not in freed


def test_growth_keeps_the_table_another_carrier_installed():
    heap = Heap()
    s = heap.set([(position, heap.tagged(position), position) for position in range(6)])
    other = heap.set([(position, heap.tagged(position), position) for position in range(6)], capacity=16)

    def install(size):
        for field in (SIZE, CAPACITY, FILL, ENTRIES):
            heap.store(s, field, heap.load(other, field))
        return True

    ns, freed = _growth(heap, install)
    before = heap.state(other)
    assert ns["_rehash"](s, 16) == 0
    assert heap.state(s) == before
    assert len(freed) == 2 and before[3] not in freed
    # A table that is no longer past its threshold needs no replacement.
    freed.clear()
    assert ns["_rehash"](s, 16) == 0
    assert heap.state(s) == before and not freed


@pytest.mark.parametrize("failing", [16 * 16 + 16, 8 * 16])
def test_growth_reports_a_failed_allocation_and_changes_nothing(failing):
    heap = Heap()
    s = heap.set([(position, heap.tagged(position), position) for position in range(8)])
    before = heap.state(s)
    ns, freed = _growth(heap, lambda size: size != failing)
    assert ns["_maybe_grow"](s) == -1
    assert heap.state(s) == before and before[3] not in freed and len(freed) == 1


def test_the_concurrent_collector_scans_a_set_under_its_lock():
    tree = ast.parse(COLLECTOR_SOURCE.read_text())
    scan = next(node for node in tree.body
                if isinstance(node, ast.FunctionDef) and node.name == "_scan")
    locked_tags = set()
    for node in ast.walk(scan):
        if isinstance(node, ast.If) and any(
            isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
            and call.func.id == "pcc_container_lock"
            for statement in node.body for call in ast.walk(statement)
        ):
            for call in ast.walk(node.test):
                if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                        and call.func.id == "abi_constant"):
                    locked_tags.add(call.args[0].value)
    assert {"object.type.dict", "object.type.list", "object.type.set"} <= locked_tags
