"""A bytearray's in-place transactions hold the bytearray's own container lock.

A bytearray keeps its bytes inline behind an exact-fit allocation: its
length can shrink in place (pop, clear, del, a shorter slice assignment) and
no transaction replaces its storage. Item reads and writes, the shrinking
writers and the snapshot readers that copy one consistent (length, bytes)
pair took the global graph lock, and in the Stage2 link of the compiler's
own closure the per-thread relocation bitmaps' item reads and writes were a
third of all graph-lock waits (macho_obj._claim_relocation_offset,
2026-12-05). In container mode (GC0 without the provenance probe) each of
those transactions holds the bytearray's container lock instead: the holder
reads or writes only that object's memory, runs no callback and allocates
nothing, and a no-park lock leaves the caller's borrowed receiver where it
is, so no root slot is published. A slice assignment from another
bytes-like object locks both. Without container mode the graph lock stays.
"""

from __future__ import annotations

import ast
from pathlib import Path
import types

import pytest

from pcc.runtime.py import py_abi_constants as abi

ROOT = Path(__file__).resolve().parents[2]
STUBS_SOURCE = ROOT / "pcc/runtime/py/py_obj_stubs.py"
CAPI_BUFFER_SOURCE = ROOT / "pcc/runtime/py/py_capi_buffer_runtime.py"
INT_PARSE_SOURCE = ROOT / "pcc/runtime/py/py_int_parse.py"

LENGTH = abi.PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET
DATA = abi.PYBYTEARRAYOBJECT_DATA_OFFSET


class Heap:
    def __init__(self, container_mode=1):
        self.words = {}
        self.bytes = {}
        self.next = 1 << 20
        self.calls = []
        self.graph = 0
        self.table = []
        self.frames = 0
        self.none = 0x80
        self.flags = {"pcc_gc_list_container_mode": container_mode}

    def alloc(self, size):
        address = self.next
        self.next += size + 64
        return address

    def bytearray(self, payload, tag=abi.PY_TYPE_BYTEARRAY):
        o = self.alloc(DATA + len(payload) + 1)
        self.words[o + abi.PYOBJECTHEADER_TYPE_TAG_OFFSET] = tag
        self.words[o + LENGTH] = len(payload)
        for index, value in enumerate(payload):
            self.bytes[o + DATA + index] = value
        self.bytes[o + DATA + len(payload)] = 0
        return o

    def payload(self, o):
        return bytes(self.bytes[o + DATA + i] for i in range(self.words[o + LENGTH]))

    @staticmethod
    def tagged(value):
        return (value << 1) | 1

    def load(self, address, offset=0, *_):
        if isinstance(address, str):
            return self.flags[address]
        return self.words.get(address + offset, 0)

    def store(self, address, offset, value, *_):
        self.words[address + offset] = value

    def load_i8(self, address, offset):
        self.check_payload_access(address + offset)
        value = self.bytes[address + offset]
        return value - 256 if value > 127 else value

    def store_i8(self, address, offset, value):
        self.check_payload_access(address + offset)
        self.bytes[address + offset] = value & 255

    def memmove(self, destination, source, count):
        self.check_payload_access(destination)
        moved = [self.bytes[source + i] for i in range(count)]
        for i, value in enumerate(moved):
            self.bytes[destination + i] = value

    def check_payload_access(self, address):
        owner = max(o for o in self.objects() if o <= address)
        if self.flags["pcc_gc_list_container_mode"]:
            assert owner in self.table, "payload access outside its bytearray's lock"
        else:
            assert self.graph == 1, "payload access outside the graph lock"

    def objects(self):
        return [address - abi.PYOBJECTHEADER_TYPE_TAG_OFFSET for address, value in self.words.items()
                if value in (abi.PY_TYPE_BYTEARRAY, abi.PY_TYPE_BYTES)
                and address - abi.PYOBJECTHEADER_TYPE_TAG_OFFSET + LENGTH in self.words]

    def lock(self):
        assert self.graph == 0 and not self.table, "graph lock inside a container lock"
        self.graph = 1
        self.calls.append(("lock",))

    def unlock(self):
        assert self.graph == 1 and not self.table
        self.graph = 0
        self.calls.append(("unlock",))

    def table_lock(self, o):
        assert not self.table, "a container lock holder takes no second one"
        self.table = [o]
        self.calls.append(("table_lock", o))

    def table_unlock(self, o):
        assert self.table == [o]
        self.table = []
        self.calls.append(("table_unlock", o))

    def table_lock_pair(self, a, b):
        assert not self.table, "a container lock holder takes no second one"
        self.table = [a, b]
        self.calls.append(("table_lock_pair", a, b))

    def table_unlock_pair(self, a, b):
        assert self.table == [a, b]
        self.table = []
        self.calls.append(("table_unlock_pair", a, b))

    def frame_enter(self, _map, slot):
        self.frames += 1
        self.calls.append(("frame",))

    def frame_leave(self, slot):
        assert self.frames > 0
        self.frames -= 1

    def raise_owned(self, exc):
        self.calls.append(("raise",) + exc)


def _module_constants(path, names):
    tree = ast.parse(path.read_text())
    values = {}
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id in names):
            values[node.targets[0].id] = node.value.value if isinstance(node.value, ast.Constant) \
                else -node.value.operand.value
    assert sorted(values) == sorted(names)
    return values


def _functions(heap, names):
    namespace = {name: getattr(abi, name) for name in dir(abi) if name.isupper()}
    namespace.update(_module_constants(STUBS_SOURCE, [
        "_BUFFER_BYTES", "_BYTEARRAY_EMPTY", "_BYTEARRAY_INDEX_OUT_OF_RANGE",
        "_BYTEARRAY_BYTE_OUT_OF_RANGE", "_BYTEARRAY_EXPORTED",
        "_BYTEARRAY_MAX_CAPACITY", "_BYTEARRAY_ADOPTED", "_BYTEARRAY_OVERFLOW",
    ]))
    namespace.update({
        "load_i32": heap.load, "load_i64": heap.load, "load_ptr": heap.load,
        "store_ptr": heap.store, "store_i64": heap.store,
        "load_i8": heap.load_i8, "store_i8": heap.store_i8, "memmove": heap.memmove,
        "global_addr": lambda name: name,
        "global_load_ptr": lambda name: heap.none,
        "ptr_add": lambda pointer, offset: pointer + offset,
        "ptr_is_null": lambda pointer: pointer == 0,
        "ptr_eq": lambda left, right: 1 if left == right else 0,
        "null": lambda: 0,
        "cstr": lambda text: text,
        "stack_alloc": heap.alloc,
        "_type_of": lambda o: heap.load(o, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET),
        "_bytes_data": lambda o: o + DATA,
        "py_int_value_i64": lambda value: value >> 1,
        "is_tagged_int": lambda value: value & 1,
        "py_exc_new": lambda kind, message: (kind, message),
        "py_raise_owned": heap.raise_owned,
        "py_err_occurred": lambda: 1 if heap.calls and heap.calls[-1][0] == "raise" else 0,
        "store_i32": heap.store,
        "pcc_py_gc_minor_graph_lock": heap.lock,
        "pcc_py_gc_minor_graph_unlock": heap.unlock,
        "pcc_container_lock": heap.table_lock,
        "pcc_container_unlock": heap.table_unlock,
        "pcc_container_lock_pair": heap.table_lock_pair,
        "pcc_container_unlock_pair": heap.table_unlock_pair,
        "pcc_gc_frame_enter_local": heap.frame_enter,
        "pcc_gc_frame_leave_local": heap.frame_leave,
        "pcc_gc_resolve_borrowed_root_slot_unlocked": heap.load,
    })
    tree = ast.parse(STUBS_SOURCE.read_text())
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert sorted(node.name for node in nodes) == sorted(names)
    for node in nodes:
        node.decorator_list = []
    code = compile(ast.Module(nodes, type_ignores=[]), str(STUBS_SOURCE), "exec")
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            namespace[const.co_name] = types.FunctionType(const, namespace)
    assert heap.frames == 0
    if "_bytearray_replace_locked" in names:
        from tests.python.runtime_body_model import load_functions
        load_functions(STUBS_SOURCE.with_name("freestanding_mem_str.py"), {"buffer_capacity"}, namespace)
        namespace["_buffer_capacity"] = namespace["buffer_capacity"]
    return namespace


SLICE_HELPERS = ["_bytes_is_none_or_null", "_bytes_slice_lo", "_bytes_slice_hi",
                 "_bytes_normalize_lo", "_bytes_normalize_hi", "_bytearray_length_exact"]
ITEM_NAMES = ["_bytearray_read_item", "_bytearray_item_locked", "py_bytearray_setitem",
              "_bytearray_store_item_locked", "_bytearray_length_exact", "_bytearray_index_argument"]
SHRINK_NAMES = ["_bytearray_shrink", "_bytearray_shrink_locked", "py_bytearray_del_slice",
                "_bytearray_delete_contiguous", "_bytearray_delete_contiguous_locked",
                "_bytearray_delete_extended", "_bytearray_delete_extended_locked",
                "_bytearray_delete_selected"] + SLICE_HELPERS


def _alone(o):
    return [("table_lock", o), ("table_unlock", o)]


def _graph():
    return [("frame",), ("lock",), ("unlock",)]


@pytest.mark.parametrize("container_mode", [1, 0])
def test_item_read_and_write(container_mode):
    heap = Heap(container_mode)
    o = heap.bytearray(b"\x01\x02\xff")
    ns = _functions(heap, ITEM_NAMES)
    assert ns["_bytearray_read_item"](o, 0) == 1
    assert ns["_bytearray_read_item"](o, -1) == 255
    assert ns["_bytearray_read_item"](o, 3) == -2
    assert ns["py_bytearray_setitem"](o, heap.tagged(-2), heap.tagged(200)) == 0
    assert heap.payload(o) == b"\x01\xc8\xff"
    assert ns["py_bytearray_setitem"](o, heap.tagged(3), heap.tagged(1)) == -1
    assert ns["py_bytearray_setitem"](o, heap.tagged(0), heap.tagged(256)) == -1
    assert heap.payload(o) == b"\x01\xc8\xff" and heap.frames == 0
    transactions = _alone(o) if container_mode else _graph()
    raised = [call for call in heap.calls if call[0] == "raise"]
    assert [call[1] for call in raised] == [5, 2]
    # A byte out of range is refused before the store takes a lock.
    assert [call for call in heap.calls if call[0] != "raise"] == transactions * 5


@pytest.mark.parametrize("container_mode", [1, 0])
@pytest.mark.parametrize("initial", [b"", b"x", b"\xff\x00", b"1\x80234"])
def test_reverse_keeps_the_exported_payload(container_mode, initial):
    heap = Heap(container_mode)
    o = heap.bytearray(initial)
    heap.store(o, abi.PYBYTEARRAYOBJECT_EXPORTS_OFFSET, 1)
    ns = _functions(heap, [
        "py_bytearray_reverse", "pcc_bytearray_reorder", "_bytearray_reorder_locked", "_bytearray_length_exact",
    ])
    from tests.python.runtime_body_model import load_functions
    load_functions(STUBS_SOURCE.with_name("freestanding_mem_str.py"), {"buffer_reverse"}, ns)
    ns["_reverse_items"] = ns["buffer_reverse"]
    assert ns["py_bytearray_reverse"](o) is None
    assert heap.payload(o) == initial[::-1]
    assert heap.bytes[o + DATA + len(initial)] == 0
    assert heap.load(o, abi.PYBYTEARRAYOBJECT_EXPORTS_OFFSET) == 1
    assert not heap.frames and not heap.table and not heap.graph
    assert heap.calls == (_alone(o) if container_mode else _graph())


@pytest.mark.parametrize("container_mode", [1, 0])
def test_array_reordering_and_export_count_share_the_owner(container_mode):
    from tests.python.runtime_body_model import load_functions
    heap = Heap(container_mode)
    o = heap.bytearray(b"abcdefgh")
    ns = _functions(heap, [
        "_bytearray_lock", "_bytearray_unlock", "py_bytearray_view_export", "pcc_bytearray_exports",
        "pcc_bytearray_reorder", "_bytearray_reorder_locked", "_bytearray_length_exact",
    ])
    load_functions(STUBS_SOURCE.with_name("freestanding_mem_str.py"), {"buffer_byteswap", "buffer_reverse"}, ns)
    ns.update(_reverse_items=ns["buffer_reverse"], _swap_items=ns["buffer_byteswap"])
    for delta, count in ((1, 1), (1, 2), (-1, 1)):
        ns["py_bytearray_view_export"](o, delta)
        assert ns["pcc_bytearray_exports"](o) == count
    ns["pcc_bytearray_reorder"](o, 4, 0)
    assert heap.payload(o) == b"efghabcd"
    ns["pcc_bytearray_reorder"](o, 2, 1)
    assert heap.payload(o) == b"fehgbadc"
    assert ns["pcc_bytearray_exports"](o) == 1
    ns["py_bytearray_view_export"](o, -1)
    assert ns["pcc_bytearray_exports"](o) == 0
    assert not heap.frames and not heap.table and not heap.graph


@pytest.mark.parametrize("container_mode", [1, 0])
def test_shrinking_writers(container_mode):
    heap = Heap(container_mode)
    o = heap.bytearray(b"abcdefgh")
    ns = _functions(heap, SHRINK_NAMES)
    assert ns["_bytearray_shrink"](o, 1, 0) == ord("b")          # pop(1)
    assert heap.payload(o) == b"acdefgh"
    assert ns["py_bytearray_del_slice"](o, heap.tagged(1), heap.tagged(3), 0) == 0
    assert heap.payload(o) == b"aefgh"
    assert ns["py_bytearray_del_slice"](o, 0, 0, heap.tagged(2)) == 0  # del o[::2]
    assert heap.payload(o) == b"eg"
    assert ns["_bytearray_shrink"](o, 0, 1) == 0                  # clear()
    assert heap.payload(o) == b""
    assert ns["_bytearray_shrink"](o, -1, 0) == -1                # pop() from empty
    transactions = _alone(o) if container_mode else _graph()
    assert heap.calls == transactions * 5 and heap.frames == 0


COMMIT_NAMES = ["_bytearray_extended_commit", "_bytearray_contiguous_commit",
                "_bytes_normalize_lo", "_bytearray_replace", "_bytearray_replace_locked",
                "_bytearray_length_exact"]


@pytest.mark.parametrize("container_mode", [1, 0])
def test_slice_commits_lock_receiver_and_source(container_mode):
    heap = Heap(container_mode)
    target = heap.bytearray(b"0123456789")
    source = heap.bytearray(b"ab")
    namespace = _functions(heap, COMMIT_NAMES)
    namespace["unsigned_div_i64"] = lambda numerator, divisor: numerator // divisor
    namespace["memcpy"] = heap.memmove
    receiver, source_slot, scratch = heap.alloc(8), heap.alloc(8), heap.alloc(8)
    heap.store(receiver, 0, target)
    heap.store(source_slot, 0, source)
    # o[1:9:4] = b"ab", then o[0:4] = b"ab".
    assert namespace["_bytearray_extended_commit"](receiver, source_slot, scratch, 1, 9, 4, 0) == 0
    assert heap.payload(target) == b"0a234b6789"
    assert namespace["_bytearray_contiguous_commit"](receiver, source_slot, 0, 4) == 0
    assert heap.payload(target) == b"ab4b6789"
    if container_mode:
        assert heap.calls == [("table_lock_pair", target, source),
                              ("table_unlock_pair", target, source)] * 2
    else:
        assert heap.calls == [("lock",), ("unlock",)] * 2


def _called_names(node):
    return {call.func.id for call in ast.walk(node)
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)}


def test_every_graph_locked_payload_transaction_has_a_container_lock():
    # Item writers hold only the bytearray's lock, so a payload transaction
    # under the graph lock alone could copy a half-shifted pop.
    tree = ast.parse(STUBS_SOURCE.read_text())
    lockers = {"pcc_container_lock", "pcc_container_lock_pair", "_bytearray_lock"}
    takers = []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        called = _called_names(node)
        if "pcc_py_gc_minor_graph_lock" in called:
            takers.append(node.name)
            assert called & lockers, node.name
    assert "_bytearray_read_item" in takers and "py_bytearray_setitem" in takers


@pytest.mark.parametrize("path,function", [
    (CAPI_BUFFER_SOURCE, "PyObject_GetBuffer"),
    (INT_PARSE_SOURCE, "_copy_int_bytes_text"),
])
def test_snapshot_readers_lock_the_payload_inside_the_graph_lock(path, function):
    tree = ast.parse(path.read_text())
    node = next(node for node in tree.body
                if isinstance(node, ast.FunctionDef) and node.name == function)
    called = _called_names(node)
    assert {"py_bytearray_payload_lock", "py_bytearray_payload_unlock"} <= called, function


@pytest.mark.parametrize("container_mode", [1, 0])
def test_payload_lock_for_graph_lock_holders(container_mode):
    heap = Heap(container_mode)
    mutable, immutable = heap.bytearray(b"x"), heap.bytearray(b"y", tag=abi.PY_TYPE_BYTES)
    ns = _functions(heap, ["py_bytearray_payload_lock", "py_bytearray_payload_unlock"])
    for o in (mutable, immutable):
        ns["py_bytearray_payload_lock"](o)
        ns["py_bytearray_payload_unlock"](o)
    # Bytes never change; the graph lock the caller holds covers the rest.
    assert heap.calls == (_alone(mutable) if container_mode else [])
