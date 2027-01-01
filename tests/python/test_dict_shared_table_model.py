"""A dict operation is right whatever another carrier does between its steps.

Another carrier's insert can replace a dict's tables (_rehash) and free the
old ones, so an operation may read them only under the dict's lock, and must
check them again when it takes that lock back. del and the lookup of a tuple
key read them without it: a probe that began in the old index table and went
on with the new capacity reported a stored key missing. dict.pop looked up
and then deleted, popitem copied an entry and then deleted it, and clear
emptied the tables in place, so two carriers could take one item.

The model runs the functions of py_dict.py on a small heap. While the carrier
under test holds no lock, one other operation runs to its end between two of
its memory accesses; every such place is tried. The heap fails on an access
to freed memory, on a lock that is still held where a finalizer or an
equality may run, and on a count that does not match the references. Freed
memory is handed out again at once, so new tables may have the addresses of
the old ones.
"""

from __future__ import annotations

import ast
import functools
import itertools
from pathlib import Path

import pytest

from pcc.runtime.py import py_abi_constants as abi

DICT_SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_dict.py"
KEY_ERROR = 4
STACK = 1 << 40


class Raised(Exception):
    """What an operation left pending: the kind given to py_exc_new."""


class Heap:
    def __init__(self, container_mode=1):
        self.words = {}
        self.blocks = {}
        self.live = set()
        self.free_blocks = {}
        self.next = 1 << 20
        self.stack = STACK
        self.objects = {}
        self.graph = 0
        self.table = 0
        self.error = None
        self.flags = {
            "pcc_gc_refcount_atomic": 1,
            "pcc_diagnostics_runtime_log_fast_state": 0,
            "pcc_debug_runtime_enabled_cache": 0,
            "pcc_gc_foreign_lease_active": 0,
            "pcc_gc_list_container_mode": container_mode,
        }
        # The tables that all empty dicts share are words of the program.
        self.no_tables = self.next
        self.next += 8 * len(_shared_words()) + 64
        for index, word in enumerate(_shared_words()):
            self.words[self.no_tables + index * 8] = word
            self.blocks[self.no_tables + index * 8] = self.no_tables
        self.plans = {}
        self.refused = set()
        self.steps = 0
        self.reads = 0
        self.other = None
        self.on_equal = None
        self.on_release = None
        self.ns = _load(self)

    # Another carrier.

    def step(self):
        """One memory access of the carrier under test."""
        if self.other is None or self.graph or self.table:
            return
        at, action = self.other
        if self.steps == at:
            self.other = None
            action()
        self.steps += 1

    # Memory.

    def malloc(self, size):
        self.outside("allocation")
        reused = self.free_blocks.get(size)
        if reused:
            address = reused.pop()
        else:
            address = self.next
            self.next += size + 64
        for offset in range(0, size, 8):
            self.blocks[address + offset] = address
            self.words.pop(address + offset, None)
        self.live.add((address, size))
        return address

    def free(self, address):
        if address == 0:
            return
        self.outside("release of a table")
        assert address != self.no_tables, "release of the tables of all empty dicts"
        size = next(size for start, size in self.live if start == address)
        self.live.remove((address, size))
        for offset in range(0, size, 8):
            del self.blocks[address + offset]
        self.free_blocks.setdefault(size, []).append(address)

    def alloc(self, size):
        address = self.stack
        self.stack += size + 64
        return address

    def load(self, address, offset=0, *_):
        if isinstance(address, str):
            return self.flags[address]
        self.reads += 1
        self.step()
        field = address + offset
        assert field >= STACK or field - field % 8 in self.blocks, "read of freed memory"
        return self.words.get(field, 0)

    def store(self, address, offset, value):
        self.step()
        field = address + offset
        assert field >= STACK or field in self.blocks, "write to freed memory"
        assert self.blocks.get(field) != self.no_tables, "write to the tables of all empty dicts"
        self.words[field] = value

    # Locks.

    def graph_lock(self):
        assert not self.table, "the graph lock goes outside the dict's lock"
        self.step()
        self.graph += 1

    def graph_unlock(self):
        assert self.graph > 0 and not self.table
        self.graph -= 1

    def table_lock(self, d):
        assert not self.table, "a container lock holder takes no second one"
        self.step()
        self.load(d)
        self.table = 1

    def table_unlock(self, d):
        assert self.table == 1
        self.table = 0

    def outside(self, what):
        assert not self.graph and not self.table, what + " inside a transaction"

    # Objects: counted, freed with their last reference.

    def obj(self, value, hash_value, tag=abi.PY_TYPE_STR):
        o = self.malloc(64)
        self.objects[o] = (value, hash_value)
        self.store(o, abi.PYOBJECTHEADER_REFCOUNT_OFFSET, 1)
        self.store(o, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET, tag)
        return o

    def refs(self, o):
        return self.words[o + abi.PYOBJECTHEADER_REFCOUNT_OFFSET]

    def retain(self, o):
        if o and not o & 1:
            count = self.load(o, abi.PYOBJECTHEADER_REFCOUNT_OFFSET)
            assert count > 0, "a reference to a dead object"
            self.words[o + abi.PYOBJECTHEADER_REFCOUNT_OFFSET] = count + 1

    def decref(self, o):
        if o == 0 or o & 1:
            return
        self.outside("release of a reference")
        self.step()
        assert self.refs(o) > 0, "one release too many"
        self.words[o + abi.PYOBJECTHEADER_REFCOUNT_OFFSET] -= 1
        if self.refs(o) == 0:
            self.free(o)
        if self.on_release:
            self.on_release(o)

    def try_init(self, destination, source):
        assert self.table or self.graph, "retain outside a transaction"
        value = self.load(source)
        if value in self.refused:
            return 0
        self.retain(value)
        self.store(destination, 0, value)
        return 1

    def prepare_owned(self, destination, source, plan):
        assert self.graph, "a planned retain without the graph lock"
        assert self.load(destination) == 0
        self.plans[plan] = 0
        value = self.load(source)
        self.retain(value)
        self.store(destination, 0, value)
        return 0

    def plan_init(self, plan, owner, backend):
        self.plans[plan] = 0

    def plan_commit(self, plan, owner, field, value):
        assert self.graph
        self.retain(value)
        self.plans[plan] = self.load(field)
        self.store(field, 0, value)
        return 1

    def plan_finish(self, plan):
        self.outside("the end of a store")
        self.decref(self.plans.pop(plan))

    # Python values.

    def hash(self, o):
        return o >> 1 if o & 1 else self.objects[o][1]

    def plain_hash(self, o, output):
        """Not for an object, whose __hash__ is code of the program."""
        if not o & 1 and self.load(o, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET) == abi.PY_TYPE_INSTANCE:
            return 0
        self.store(output, 0, self.hash(o))
        return 1

    def error_with(self, kind, value):
        """An exception takes a reference, so its value is alive."""
        if value and not value & 1:
            assert self.refs(value) > 0, "an exception with a dead object"
        return kind

    def payload(self, o, offset):
        assert offset == abi.PYFLOATOBJECT_VALUE_OFFSET
        return self.objects[o][0]

    def bytes_at(self, address):
        return self.objects[address - abi.PYBYTESOBJECT_DATA_OFFSET][0]

    def equal(self, a, b):
        self.outside("an equality")
        self.load(a)
        self.load(b)
        if self.on_equal:
            action, self.on_equal = self.on_equal, None
            action()
        self.load(a)
        return int((a if a & 1 else self.objects[a][0]) == (b if b & 1 else self.objects[b][0]))

    def str_equal(self, a, b):
        self.load(a)
        self.load(b)
        return int(self.objects[a][0] == self.objects[b][0])

    def tuple(self, count):
        return self.obj(None, 0, abi.PY_TYPE_TUPLE)

    def tuple_of(self, items, hash_value=0):
        o = self.obj(items, hash_value, abi.PY_TYPE_TUPLE)
        self.store(o, abi.PYTUPLEOBJECT_LEN_OFFSET, len(items))
        for index, item in enumerate(items):
            self.store(o, abi.PYTUPLEOBJECT_ITEMS_OFFSET + index * 8, item)
        return o

    def tuple_set(self, o, index, value):
        self.retain(value)
        self.store(o, abi.PYTUPLEOBJECT_ITEMS_OFFSET + index * 8, value)

    def raise_owned(self, kind):
        self.error = self.error or kind

    # The dict under test, as Python sees it.

    def dict(self, pairs=()):
        d = self.ns["py_dict_new"]()
        for key, value in pairs:
            self.ns["py_dict_set"](d, key, value)
        return d

    def pairs(self, d):
        """Its items, after a check that every index and count fits."""
        load = self.words.get
        capacity = load(d + abi.PYDICTOBJECT_CAPACITY_OFFSET)
        used = load(d + abi.PYDICTOBJECT_ENTRIES_USED_OFFSET)
        indices = load(d + abi.PYDICTOBJECT_INDICES_OFFSET)
        entries = load(d + abi.PYDICTOBJECT_ENTRIES_OFFSET)
        items = {}
        for entry in range(used):
            base = entries + entry * abi.DICTENTRY_SIZE
            if load(base + abi.DICTENTRY_KEY_OFFSET):
                items[entry] = (load(base + abi.DICTENTRY_KEY_OFFSET), load(base + abi.DICTENTRY_VALUE_OFFSET))
            else:
                start = load(base + abi.DICTENTRY_HASH_OFFSET)
                assert 0 <= start <= entry and not any(e in items for e in range(start, entry)), "a wrong run"
        named = [load(indices + slot * 8) for slot in range(capacity)]
        assert sorted(entry for entry in named if entry >= 0) == sorted(items), "index and entries differ"
        assert load(d + abi.PYDICTOBJECT_ITEM_COUNT_OFFSET) == len(items)
        return list(items.values())

    def call(self, name, *arguments):
        """One operation of one carrier, with its own pending exception."""
        saved, self.error = self.error, None
        result = self.ns[name](*arguments)
        error, self.error = self.error, saved
        if error is not None:
            raise Raised(error)
        return result


@functools.cache
def _dict_code():
    """py_dict.py's functions and constants, without its imports."""
    body = []
    for node in ast.parse(DICT_SOURCE.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.FunctionDef):
            node.decorator_list = []
            body.append(node)
        elif isinstance(node, ast.Assign) and node.targets[0].id.startswith(("_DICT_", "_KEY_", "_PLAIN_KEY_", "_FIRST_")):
            body.append(node)
    return compile(ast.Module(body, type_ignores=[]), str(DICT_SOURCE), "exec")


@functools.cache
def _shared_words():
    (call,) = (node.value for node in ast.parse(DICT_SOURCE.read_text(encoding="utf-8")).body
               if isinstance(node, ast.Expr) and ast.unparse(node).startswith("define_global_i64_array('pcc_dict_no_tables', "))
    return tuple(ast.literal_eval(word) for word in call.args[1:])


def _load(heap):
    ns = {name: getattr(abi, name) for name in dir(abi) if name.isupper()}
    null = lambda: 0
    ns.update({
        "c_ptr": int, "i64": int, "null": null,
        "load_i32": heap.load, "load_i64": heap.load, "load_ptr": heap.load,
        "atomic_load_i32": heap.load, "atomic_load_i64": heap.load,
        "store_i64": heap.store, "store_ptr": heap.store,
        "ptr_add": lambda pointer, offset: pointer + offset,
        "ptr_eq": lambda a, b: int(a == b),
        "ptr_is_null": lambda pointer: int(pointer == 0),
        "is_tagged_int": lambda o: o & 1, "untag_int": lambda o: o >> 1,
        "global_addr": lambda name: heap.no_tables if name == "pcc_dict_no_tables" else name,
        "cstr": lambda text: text,
        "stack_alloc": heap.alloc, "malloc": heap.malloc, "free": heap.free,
        "memset": lambda pointer, byte, size: None,
        "pcc_gc_alloc": lambda size, tag, flags: heap.obj(None, 0, tag),
        "py_gc_track": lambda o: None,
        "pcc_py_gc_minor_graph_lock": heap.graph_lock,
        "pcc_py_gc_minor_graph_unlock": heap.graph_unlock,
        "pcc_container_lock": heap.table_lock, "pcc_container_unlock": heap.table_unlock,
        "pcc_gc_backend": lambda: 0, "pcc_gc_counts_alone": lambda: 0,
        "pcc_gc_resolve_root_slot_unlocked": lambda slot, borrowed: heap.load(slot),
        "pcc_gc_try_init_ptr_locked": heap.try_init,
        "pcc_gc_root_copy_owned_prepare_locked": heap.prepare_owned,
        "pcc_gc_store_root_plan_finish": heap.plan_finish,
        "pcc_gc_store_ptr_plan_init": heap.plan_init,
        "pcc_gc_store_ptr_plan_commit_locked": heap.plan_commit,
        "pcc_gc_store_ptr_plan_finish": heap.plan_finish,
        "py_incref": heap.retain, "py_decref": heap.decref,
        "py_obj_hash": heap.hash, "py_str_hash": heap.hash, "py_obj_plain_hash": heap.plain_hash,
        "py_obj_eq": heap.equal, "py_str_eq": heap.str_equal,
        "py_err_occurred": lambda: int(heap.error is not None),
        "py_exc_new": lambda kind, message: kind,
        "py_exc_new_with_value": heap.error_with,
        "load_f64": heap.payload, "_memcmp": lambda a, b, size: int(heap.bytes_at(a) != heap.bytes_at(b)),
        "py_raise_owned": heap.raise_owned,
        "py_runtime_error_if_unset": lambda where, message: heap.raise_owned(message),
        "py_tuple_new": heap.tuple, "py_tuple_set_item": heap.tuple_set,
    })
    exec(_dict_code(), ns)
    return ns


# A tuple of ints and strs is compared inside the transaction; an object has
# an __eq__, which runs outside it.
KINDS = ("int", "str", "tuple", "object")


class Shared:
    """A dict of three keys that share their first slots, and spare keys."""

    def __init__(self, kind, container_mode):
        self.heap = heap = Heap(container_mode)
        self.kind = kind
        self.keys = [self.key(number) for number in range(3)]
        self.values = [heap.obj("value %d" % number, 0) for number in range(3)]
        self.spare = [self.key(number) for number in range(3, 9)]
        self.d = heap.dict(zip(self.keys, self.values))
        self.held = {}

    def key(self, number):
        # One low half for all: with 8 slots every probe meets the others.
        hash_value = number * 8 + 1
        if self.kind == "int":
            return hash_value * 2 + 1
        heap = self.heap
        if self.kind == "object":
            return heap.obj(number, hash_value, abi.PY_TYPE_INSTANCE)
        if self.kind == "str":
            return heap.obj(number, hash_value)
        return heap.tuple_of((number * 2 + 1, heap.obj("same", 0)), hash_value)

    def equal_key(self, number):
        """Another object equal to key ``number``, as a program's literal is."""
        return self.key(number)

    def hold(self, o):
        """A reference an operation returned."""
        self.held[o] = self.held.get(o, 0) + 1

    def check(self):
        """Every count is one for this test, one for each reference returned
        and one for each entry."""
        heap = self.heap
        assert not heap.graph and not heap.table and not heap.plans
        pairs = heap.pairs(self.d)
        for o in self.keys + self.values + self.spare:
            if not o & 1:
                entries = sum((key == o) + (value == o) for key, value in pairs)
                assert heap.refs(o) == 1 + self.held.get(o, 0) + entries, heap.objects[o]
        return dict(pairs)


def _grow(shared):
    for key in shared.spare:
        shared.heap.call("py_dict_set", shared.d, key, shared.values[0])


def _grow_twice(shared):
    # The second tables may take the addresses of the first.
    for key in shared.spare:
        shared.heap.call("py_dict_set", shared.d, key, shared.values[0])
    for key in shared.spare:
        shared.heap.call("py_dict_del", shared.d, key)


def _clear_and_refill(shared):
    # The other carrier puts the keys back in another order.
    shared.heap.call("py_dict_clear", shared.d)
    for number in (1, 0, 2):
        shared.heap.call("py_dict_set", shared.d, shared.keys[number], shared.values[number])


def _delete_a_neighbour(shared):
    shared.heap.call("py_dict_del", shared.d, shared.keys[0])


ACTIONS = {"grow": _grow, "grow twice": _grow_twice, "clear and refill": _clear_and_refill,
           "delete a neighbour": _delete_a_neighbour}


def _everywhere(kind, container_mode, operation, action, prepare=lambda shared: None):
    """(shared, result) of ``operation`` with ``action`` at each of its steps."""
    for at in itertools.count():
        shared = Shared(kind, container_mode)
        prepare(shared)
        shared.heap.steps = 0
        shared.heap.other = (at, lambda: action(shared))
        result = operation(shared)
        if shared.heap.other is not None:
            assert at > 1, "the operation has no unlocked step"
            return
        yield shared, result


modes = pytest.mark.parametrize("container_mode", (0, 1))
kinds = pytest.mark.parametrize("kind", KINDS)


@modes
@kinds
@pytest.mark.parametrize("action", ("grow", "grow twice", "delete a neighbour"))
def test_a_stored_key_is_deleted(kind, container_mode, action):
    def delete(shared):
        return shared.heap.call("py_dict_del", shared.d, shared.equal_key(2))

    for shared, status in _everywhere(kind, container_mode, delete, ACTIONS[action]):
        assert status == 0
        assert shared.keys[2] not in shared.check()


@modes
@kinds
@pytest.mark.parametrize("action", ("grow", "grow twice", "delete a neighbour"))
def test_a_class_attribute_is_deleted_with_its_class_records(kind, container_mode, action):
    # The delete of a class namespace changes the class's method records in
    # its transaction, or nothing when the namespace is not the class's.
    context = 1 << 30
    for valid in (1, 0):
        records = []

        def delete(shared):
            heap = shared.heap
            slots = heap.alloc(16)
            heap.words.update({slots: shared.d, slots + 8: shared.equal_key(2)})
            heap.ns.update({
                "ptr_to_int": lambda pointer: pointer, "int_to_ptr": lambda address: address,
                "py_class_namespace_validate_locked": lambda given, d: valid * (given == context and d == shared.d),
                "py_class_namespace_commit_locked": lambda given, d: records.append(heap.graph),
            })
            return heap.call("py_dict_namespace_del_slots", slots, slots + 8, context)

        for shared, status in _everywhere(kind, container_mode, delete, ACTIONS[action]):
            assert status == (0 if valid else -2) and records == [1] * valid
            assert (shared.keys[2] in shared.check()) == (not valid)
            records.clear()


@modes
@kinds
@pytest.mark.parametrize("action", ("grow", "grow twice", "delete a neighbour"))
def test_a_stored_key_is_found(kind, container_mode, action):
    def get(shared):
        return shared.heap.call("py_dict_get", shared.d, shared.equal_key(2))

    for shared, value in _everywhere(kind, container_mode, get, ACTIONS[action]):
        assert value == shared.values[2]
        shared.hold(value)
        assert shared.keys[2] in shared.check()


@modes
@kinds
@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_a_stored_value_is_replaced_once(kind, container_mode, action):
    def replace(shared):
        shared.heap.call("py_dict_set", shared.d, shared.equal_key(2), shared.values[1])

    for shared, _ in _everywhere(kind, container_mode, replace, ACTIONS[action]):
        numbers = [shared.heap.hash(key) for key, _ in shared.heap.pairs(shared.d)]
        assert numbers.count(2 * 8 + 1) == 1
        value = shared.heap.call("py_dict_get", shared.d, shared.keys[2])
        # Clearing after the replacement puts the old value back.
        assert value == shared.values[1] or (action == "clear and refill" and value == shared.values[2])
        shared.heap.decref(value)


@modes
@kinds
def test_two_carriers_do_not_pop_one_item_twice(kind, container_mode):
    taken = []

    def pop(shared):
        try:
            value = shared.heap.call("py_dict_pop", shared.d, shared.equal_key(1))
        except Raised as error:
            assert error.args == (KEY_ERROR,)
            return
        assert value == shared.values[1]
        shared.hold(value)
        taken.append(value)

    for shared, _ in _everywhere(kind, container_mode, pop, pop):
        assert len(taken) == 1
        taken.clear()
        assert set(shared.check()) == {shared.keys[0], shared.keys[2]}


@modes
@kinds
def test_a_popped_value_is_the_one_the_entry_had(kind, container_mode):
    # The other carrier replaces the value while this one compares or waits:
    # that value is popped, or it is what the other carrier stored again.
    def pop(shared):
        return shared.heap.call("py_dict_pop", shared.d, shared.equal_key(1))

    def replace(shared):
        shared.heap.call("py_dict_set", shared.d, shared.keys[1], shared.values[0])

    for shared, value in _everywhere(kind, container_mode, pop, replace):
        shared.hold(value)
        left = shared.check()
        if value == shared.values[1]:
            assert left[shared.keys[1]] == shared.values[0]
        else:
            assert value == shared.values[0] and shared.keys[1] not in left


@modes
def test_popitem_steps_over_removed_entries_at_once(container_mode):
    """A dict used as a stack, or emptied from its end, takes about as many
    reads for each popitem, however many entries were removed before."""
    heap = Heap(container_mode)
    d = heap.dict([])
    model = {}
    reads = []

    def push(number):
        heap.call("py_dict_set", d, number * 2 + 1, 1)
        model[number * 2 + 1] = 1

    def pop():
        heap.reads = 0
        pair = heap.call("py_dict_popitem", d)
        reads.append(heap.reads)
        assert heap.words[pair + abi.PYTUPLEOBJECT_ITEMS_OFFSET] == model.popitem()[0]

    for number in range(0, 800, 2):
        push(number)
        push(number + 1)
        pop()
        if number % 8:
            pop()
    for number in range(1000, 1400):
        push(number)
    for number in [*range(1100, 1200), *reversed(range(1250, 1350)), 1000, 1002, 1001]:
        heap.call("py_dict_del", d, number * 2 + 1)
        del model[number * 2 + 1]
    heap.pairs(d)
    longest = max(reads)
    while model:
        pop()
    heap.pairs(d)
    # One popitem steps over the hundred entries that were removed from the
    # end down, which are a hundred runs, and leaves one run of them.
    assert longest < 100 and sorted(reads)[-2] < 100 < max(reads) < 400


@modes
@kinds
@pytest.mark.parametrize("action", ("popitem", "grow", "clear"))
def test_popitem_takes_the_last_item_once(kind, container_mode, action):
    popped = []

    def popitem(shared):
        try:
            pair = shared.heap.call("py_dict_popitem", shared.d)
        except Raised as error:
            assert error.args == (KEY_ERROR,) and action == "clear"
            return
        first = pair + abi.PYTUPLEOBJECT_ITEMS_OFFSET
        popped.append((shared.heap.load(first), shared.heap.load(first + 8)))
        for o in popped[-1]:
            shared.hold(o)

    other = {"popitem": popitem, "grow": _grow,
             "clear": lambda shared: shared.heap.call("py_dict_clear", shared.d)}[action]
    for shared, _ in _everywhere(kind, container_mode, popitem, other):
        left = shared.check()
        keys = [key for key, _ in popped]
        assert len(set(keys)) == len(keys) and not set(keys) & set(left)
        if action == "popitem":
            assert sorted(popped) == sorted(zip(shared.keys[1:], shared.values[1:]))
            assert left == {shared.keys[0]: shared.values[0]}
        elif action == "grow":
            assert len(left) == 8 and popped[0][0] in (shared.keys[2], shared.spare[-1])
        else:
            assert left == {} and len(popped) <= 1
        popped.clear()


@modes
@kinds
@pytest.mark.parametrize("size", (3, 9))
@pytest.mark.parametrize("action", ("set", "grow", "clear", "delete", "popitem"))
def test_clear_drops_every_item_once(kind, container_mode, size, action):
    def other(shared):
        heap, d = shared.heap, shared.d
        if action == "grow":
            _grow(shared)
        elif action == "clear":
            heap.call("py_dict_clear", d)
        elif action == "popitem":
            try:
                heap.decref_pair(heap.call("py_dict_popitem", d))
            except Raised:
                pass
        elif action == "delete":
            heap.call("py_dict_del", d, shared.keys[1])
        else:
            heap.call("py_dict_set", d, shared.spare[0], shared.values[0])

    def prepare(shared):
        if size == 9:
            _grow(shared)

    def clear(shared):
        def decref_pair(pair):
            first = pair + abi.PYTUPLEOBJECT_ITEMS_OFFSET
            for o in (shared.heap.load(first), shared.heap.load(first + 8), pair):
                shared.heap.decref(o)
        shared.heap.decref_pair = decref_pair
        shared.heap.call("py_dict_clear", shared.d)

    for shared, _ in _everywhere(kind, container_mode, clear, other, prepare):
        # What is left was stored after the clear.
        left = set(shared.check())
        assert left <= set(shared.spare) and (action in ("set", "grow") or not left)
        # The dict still works.
        shared.heap.call("py_dict_set", shared.d, shared.keys[0], shared.values[0])
        assert shared.check()[shared.keys[0]] == shared.values[0]


@modes
@pytest.mark.parametrize("action", sorted(ACTIONS))
@pytest.mark.parametrize("operation", ("get", "del", "pop", "set"))
def test_an_equality_may_change_the_dict(container_mode, action, operation):
    # The comparison with the first key runs the action, so the probe stands
    # in tables that were replaced, perhaps at the same addresses.
    shared = Shared("object", container_mode)
    heap = shared.heap
    same_hash = heap.obj("unequal", heap.hash(shared.keys[2]), abi.PY_TYPE_INSTANCE)
    d = shared.d = heap.dict([(shared.keys[0], shared.values[0]), (same_hash, shared.values[1]),
                              (shared.keys[2], shared.values[2])])
    heap.on_equal = lambda: ACTIONS[action](shared)
    key = shared.equal_key(2)
    if operation == "set":
        heap.call("py_dict_set", d, key, shared.values[0])
        found = shared.values[0]
    elif operation == "del":
        assert heap.call("py_dict_del", d, key) == 0
        found = 0
    else:
        value = heap.call("py_dict_" + operation, d, key)
        assert value == shared.values[2]
        found = shared.values[2] if operation == "get" else 0
    assert heap.on_equal is None
    assert dict(heap.pairs(d)).get(shared.keys[2], 0) == found


def _clear(shared):
    # Eight slots are cleared in place. Sixteen get new tables, and the second
    # clear gets the first tables back.
    heap, d = shared.heap, shared.d
    heap.call("py_dict_clear", d)
    if heap.words[d + abi.PYDICTOBJECT_CAPACITY_OFFSET] == 16:
        heap.call("py_dict_set", d, shared.spare[1], shared.values[1])
        heap.call("py_dict_clear", d)
    heap.call("py_dict_set", d, shared.keys[1], shared.values[1])


def _rehash_until_the_tables_return(shared):
    heap, d = shared.heap, shared.d
    fields = d + abi.PYDICTOBJECT_INDICES_OFFSET, d + abi.PYDICTOBJECT_ENTRIES_OFFSET
    tables, moved = [heap.words[field] for field in fields], False
    for key in shared.keys:
        heap.call("py_dict_del", d, key)
    while not moved or [heap.words[field] for field in fields] != tables:
        heap.call("py_dict_del", d, shared.spare[1])
        heap.call("py_dict_set", d, shared.spare[1], shared.values[1])
        moved = moved or heap.words[fields[0]] != tables[0]


@modes
@pytest.mark.parametrize("replace,capacity", ((_clear, 8), (_clear, 16), (_rehash_until_the_tables_return, 8)))
@pytest.mark.parametrize("operation", ("get", "del", "pop", "set"))
def test_other_tables_at_the_old_addresses_are_noticed(container_mode, replace, capacity, operation):
    # While the stored key is compared, its entry goes and another key with
    # its hash gets the same entry and index slot at the same addresses.
    shared = Shared("object", container_mode)
    heap = shared.heap
    d = shared.d = heap.ns["py_dict_new_presized"](5 * capacity // 8)
    for key, value in zip(shared.keys, shared.values):
        heap.call("py_dict_set", d, key, value)
    other = heap.obj("other", heap.hash(shared.keys[2]), abi.PY_TYPE_INSTANCE)
    fields = [d + offset for offset in (abi.PYDICTOBJECT_INDICES_OFFSET, abi.PYDICTOBJECT_ENTRIES_OFFSET,
                                        abi.PYDICTOBJECT_CAPACITY_OFFSET, abi.PYDICTOBJECT_ENTRIES_USED_OFFSET)]
    before = [heap.words[field] for field in fields]
    slot = [heap.words[before[0] + slot * 8] for slot in range(capacity)].index(2)
    assert before[2] == capacity

    def change():
        replace(shared)
        for key in (shared.keys[0], other):
            heap.call("py_dict_set", d, key, shared.values[0])
        assert [heap.words[field] for field in fields] == before
        assert heap.words[before[0] + slot * 8] == 2 and heap.pairs(d)[2][0] == other

    heap.on_equal = change
    key = shared.equal_key(2)
    if operation == "set":
        heap.call("py_dict_set", d, key, shared.values[2])
        assert dict(heap.pairs(d))[key] == shared.values[2]
    else:
        # The key is gone, so nothing is found and nothing is removed.
        missing = -1 if operation == "del" else 0
        assert heap.call("py_dict_take" if operation == "pop" else "py_dict_" + operation, d, key) == missing
    assert heap.on_equal is None
    assert dict(heap.pairs(d))[other] == shared.values[0]


@modes
def test_a_key_stored_again_during_its_comparison_is_found(container_mode):
    # As in CPython, the lookup starts over when the compared entry is gone.
    shared = Shared("object", container_mode)
    heap, d = shared.heap, shared.d

    def store_again():
        heap.call("py_dict_del", d, shared.keys[2])
        heap.call("py_dict_set", d, shared.keys[2], shared.values[0])

    heap.on_equal = store_again
    assert heap.call("py_dict_get", d, shared.equal_key(2)) == shared.values[0]


@modes
@pytest.mark.parametrize("operation", ("get", "del", "pop"))
def test_a_refused_retain_takes_the_graph_lock(container_mode, operation):
    # pcc_gc_try_init_ptr_locked refuses a contended count and an object of
    # an extension type: the operation then goes on under the graph lock.
    shared = Shared("object", container_mode)
    shared.heap.refused.update(shared.keys + shared.values)
    result = shared.heap.call("py_dict_" + operation, shared.d, shared.equal_key(1))
    if operation == "del":
        assert result == 0
    else:
        assert result == shared.values[1]
        shared.hold(result)
    assert (shared.keys[1] in shared.check()) == (operation == "get")


@modes
@kinds
def test_a_finalizer_finds_the_item_gone(kind, container_mode):
    # The references of a removed entry are released after the transaction:
    # their finalizers see a dict without it and may change it.
    for name in ("py_dict_del", "py_dict_clear"):
        shared = Shared(kind, container_mode)
        seen = []

        def released(o):
            if o in shared.values:
                shared.heap.on_release = None
                seen.append(shared.keys[1] in dict(shared.heap.pairs(shared.d)))
                shared.heap.call("py_dict_set", shared.d, shared.spare[0], shared.values[0])

        shared.heap.on_release = released
        shared.heap.call(name, shared.d, *([shared.keys[1]] if name == "py_dict_del" else []))
        assert seen == [False]
        assert shared.spare[0] in shared.check()


def test_a_failed_allocation_leaves_the_items_in_place():
    shared = Shared("str", 1)
    _grow(shared)
    heap, d = shared.heap, shared.d
    before = shared.check()
    live = set(heap.live)
    allocate, heap.ns["malloc"] = heap.ns["malloc"], lambda size: 0
    with pytest.raises(Raised):
        heap.call("py_dict_clear", d)
    assert shared.check() == before and heap.live == live
    empty = heap.dict()
    with pytest.raises(Raised):
        heap.call("py_dict_set", empty, shared.keys[0], shared.values[0])
    assert heap.pairs(empty) == [] and _capacity(heap, empty) == 1
    heap.ns["malloc"] = allocate
    heap.call("py_dict_set", empty, shared.keys[0], shared.values[0])
    assert heap.pairs(empty) == [(shared.keys[0], shared.values[0])]
    shared = Shared("str", 1)
    shared.heap.ns["py_tuple_new"] = lambda count: 0
    assert shared.heap.call("py_dict_popitem", shared.d) == 0
    assert len(shared.check()) == 3


@modes
def test_an_ordinary_dict_is_changed_under_its_own_lock(container_mode):
    # Carriers working on different dicts do not queue on the graph lock.
    # A class namespace keeps it, for the readers in py_class.
    for namespace in (False, True):
        for name in ("py_dict_del", "py_dict_pop", "py_dict_popitem", "py_dict_clear"):
            shared = Shared("str", container_mode)
            heap = shared.heap
            if namespace:
                flags = shared.d + abi.PYOBJECTHEADER_FLAGS_OFFSET
                heap.words[flags] = heap.ns["_DICT_CLASS_NAMESPACE_FLAG"]
            taken = []
            lock = heap.graph_lock
            heap.ns["pcc_py_gc_minor_graph_lock"] = lambda: (taken.append(name), lock())
            heap.call(name, shared.d, *([shared.equal_key(1)] if name in ("py_dict_del", "py_dict_pop") else []))
            assert bool(taken) == (namespace or not container_mode), name


def test_a_plain_key_is_compared_without_user_code():
    heap = Heap()
    compare = lambda left, right: heap.ns["_dict_plain_key_eq_locked"](left, right, 0)
    one, two = 1 * 2 + 1, 2 * 2 + 1
    text, same, other = heap.obj("a", 0), heap.obj("a", 0), heap.obj("b", 0)
    thing, nested = heap.obj("x", 0, abi.PY_TYPE_INSTANCE), heap.tuple_of((one,))
    pair = lambda *items: heap.tuple_of(items)
    number = lambda value: heap.obj(value, 0, abi.PY_TYPE_FLOAT)

    def raw(value):
        o = heap.obj(value, 0, abi.PY_TYPE_BYTES)
        heap.store(o, abi.PYBYTESOBJECT_BYTE_LEN_OFFSET, len(value))
        return o

    def nest(levels):
        o = heap.tuple_of((one,))
        for _ in range(levels):
            o = heap.tuple_of((o,))
        return o

    for left, right, expected in (
        (one, two, 0), (text, same, 1), (text, other, 0),
        (one, text, -1), (text, one, -1), (text, nested, -1), (thing, heap.obj("x", 0, abi.PY_TYPE_INSTANCE), -1),
        (pair(), pair(), 1), (pair(one, text), pair(one, same), 1), (pair(thing), pair(thing), 1),
        (pair(one, text), pair(two, same), 0), (pair(one, text), pair(one, other), 0),
        # Only py_obj_eq knows these: True equals 1, a tuple may hold objects.
        (pair(one), pair(thing), -1), (pair(thing), pair(text), -1), (pair(text), pair(thing), -1),
        (pair(nested), pair(heap.tuple_of((one,))), 1), (pair(nested), pair(heap.tuple_of((two,))), 0),
        (pair(nested), pair(heap.tuple_of((thing,))), -1), (pair(one), pair(one, one), -1),
        # Values, not objects: 0.0 equals -0.0, and a NaN no other object.
        (number(1.5), number(1.5), 1), (number(1.5), number(2.5), 0), (number(0.0), number(-0.0), 1),
        (number(float("nan")), number(float("nan")), 0), (one, number(1.0), -1), (number(1.0), text, -1),
        (raw(b"ab"), raw(b"ab"), 1), (raw(b"ab"), raw(b"ac"), 0), (raw(b"ab"), raw(b"abc"), 0), (raw(b""), raw(b""), 1),
        (raw(b"a"), text, -1), (pair(raw(b"a"), number(1.0)), pair(raw(b"a"), number(1.0)), 1),
        # Tuples are followed for some levels only.
        (nest(7), nest(7), 1), (nest(8), nest(8), -1),
        # The first difference decides, as in CPython.
        (pair(one, thing), pair(two, text), 0), (pair(thing, one), pair(text, two), -1),
    ):
        assert compare(left, right) == expected, (heap.objects.get(left), heap.objects.get(right))


@modes
def test_a_plain_tuple_is_found_in_one_transaction(container_mode):
    shared = Shared("tuple", container_mode)
    heap = shared.heap
    heap.ns["py_obj_eq"] = lambda a, b: pytest.fail("the general comparison")
    transactions = []
    name = "pcc_container_lock" if container_mode else "pcc_py_gc_minor_graph_lock"
    lock = heap.ns[name]
    heap.ns[name] = lambda *d: (transactions.append(name), lock(*d))
    assert heap.call("py_dict_get", shared.d, shared.equal_key(2)) == shared.values[2]
    assert len(transactions) == 1


def _capacity(heap, d):
    return heap.words[d + abi.PYDICTOBJECT_CAPACITY_OFFSET]


def _popitem(heap, d, key, value):
    try:
        pair = heap.call("py_dict_popitem", d)
    except Raised as error:
        assert error.args == (KEY_ERROR,)
        return
    first = pair + abi.PYTUPLEOBJECT_ITEMS_OFFSET
    for o in (heap.load(first), heap.load(first + 8), pair):
        heap.decref(o)


def _delete(heap, d, key, value):
    assert heap.call("py_dict_del", d, key) in (0, -1)


def _pop(heap, d, key, value):
    try:
        heap.decref(heap.call("py_dict_pop", d, key))
    except Raised as error:
        assert error.args == (KEY_ERROR,)


def _get(heap, d, key, value):
    heap.decref(heap.call("py_dict_get", d, key))


ON_EMPTY = {
    "set": lambda heap, d, key, value: heap.call("py_dict_set", d, key, value),
    "get": _get, "del": _delete, "pop": _pop, "popitem": _popitem,
    "clear": lambda heap, d, key, value: heap.call("py_dict_clear", d),
}


@modes
@kinds
@pytest.mark.parametrize("operation", sorted(ON_EMPTY))
@pytest.mark.parametrize("other", sorted(ON_EMPTY))
def test_an_empty_dict_gets_tables_of_its_own_with_its_first_entry(kind, container_mode, operation, other):
    """Two carriers work on a dict without tables. The heap refuses a store to
    the shared ones and their release; every other new dict stays empty."""
    def apply(name, number):
        return lambda shared: ON_EMPTY[name](shared.heap, shared.empty, shared.keys[number], shared.values[number])

    for at in itertools.count():
        shared = Shared(kind, container_mode)
        heap = shared.heap
        shared.empty, neighbour = heap.dict(), heap.dict()
        assert _capacity(heap, shared.empty) == 1 and heap.pairs(shared.empty) == []
        heap.steps, heap.other = 0, (at, lambda: apply(other, 1)(shared))
        apply(operation, 0)(shared)
        if heap.other is not None:
            break
        pairs = heap.pairs(shared.empty)
        written = {"set"} & {operation, other}
        assert (_capacity(heap, shared.empty) == 1) == (not written)
        assert len(pairs) <= [operation, other].count("set") and (pairs or {operation, other} != {"set"})
        assert heap.pairs(neighbour) == [] and _capacity(heap, neighbour) == 1
        shared.d, shared.empty = shared.empty, None
        for number in range(3):
            heap.call("py_dict_set", shared.d, shared.keys[number], shared.values[0])
        heap.words[shared.values[0] + abi.PYOBJECTHEADER_REFCOUNT_OFFSET] -= 3
        assert len(heap.pairs(shared.d)) == 3


@modes
def test_a_cleared_dict_keeps_its_own_tables(container_mode):
    """There is no way back to the shared tables, so a probe that saw them and
    finds them again has missed nothing."""
    shared = Shared("str", container_mode)
    for size in (1, 3, 8):
        d = shared.heap.dict((key, shared.values[0]) for key in [*shared.keys, *shared.spare][:size])
        shared.heap.call("py_dict_clear", d)
        assert shared.heap.pairs(d) == [] and _capacity(shared.heap, d) >= 8
