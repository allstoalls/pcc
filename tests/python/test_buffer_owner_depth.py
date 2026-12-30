"""Buffer depth contract (docs/project-intent.md: ordinary buffer semantics).

Production-body models use raw-address, allocation, retain, boolean-pin and
non-parking graph-lock doubles. They do not model moving GC, roots or safepoints.
The separate owned native fixture constructs real views, with automatic GC
explicitly disabled; neither lane proves GetBuffer relocation/parking safety.
"""

from pathlib import Path

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.runtime_body_model import load_functions


RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime/py"
DEPTHS = (0, 15, 16, 17, 32, 64)


class BufferModel:
    def __init__(self):
        self.memory = {}
        self.next_address = 4096
        self.allocations = set()
        self.pins = set()
        self.retains = {}
        self.edges = []
        self.errors = []
        self.globals = {"pcc_capi_buffer_lease_head": 0}
        self.locked = False
        self.fail_malloc = False
        self.no_park = 0
        self.payload_locked = 0
        self.frames = {}
        self.fail_frame = False
        self.conservative = False
        self.ns = dict(
            c_ptr=int, null=lambda: 0, ptr_is_null=lambda p: p == 0,
            ptr_eq=lambda a, b: a == b, ptr_add=lambda p, n: p + n,
            is_tagged_int=lambda p: bool(p & 1), cstr=lambda s: s,
            PY_TYPE_BYTES=abi.PY_TYPE_BYTES,
            PY_TYPE_BYTEARRAY=abi.PY_TYPE_BYTEARRAY,
            PY_TYPE_MEMORYVIEW=abi.PY_TYPE_MEMORYVIEW,
            load_ptr=self.load, load_i32=self.load, load_i64=self.load,
            store_ptr=self.store, store_i32=self.store, store_i64=self.store,
            store_i8=self.store, memset=self.zero, stack_alloc=self.raw,
            PyMem_Malloc=self.malloc, PyMem_Free=self.free, free_c=self.free,
            global_load_ptr=self.globals.__getitem__,
            global_store_ptr=self.globals.__setitem__,
            pcc_gc_load_ptr=self.edge,
            pcc_capi_cext_type_for_object=lambda obj: 0,
            pcc_gc_pin=lambda p: self.pin(p, True),
            pcc_gc_unpin=lambda p: self.pin(p, False),
            pcc_py_gc_minor_graph_lock=lambda: self.lock(True),
            pcc_py_gc_minor_graph_unlock=lambda: self.lock(False),
            py_bytearray_payload_lock=lambda p: self.payload_lock(1),
            py_bytearray_payload_unlock=lambda p: self.payload_lock(-1),
            py_incref=lambda p: self.retain(p, 1),
            py_decref=lambda p: self.retain(p, -1),
            py_memoryview_new=self.new_view,
            py_buffer_method_view=lambda obj: 0, py_err_occurred=lambda: 0,
            py_obj_special_state=lambda obj, name: 0,
            py_memoryview_format=lambda view: view + abi.PYMEMORYVIEWOBJECT_FORMAT_OFFSET,
            global_addr=lambda s: s,
            pcc_thread_no_park_enter=lambda: self.guard(1),
            pcc_thread_no_park_exit=lambda: self.guard(-1),
            pcc_gc_note_frame_enter_local_checked=self.enter_borrowed,
            pcc_gc_note_frame_leave_local=self.leave_borrowed,
            pcc_gc_resolve_borrowed_root_slot_unlocked=self.resolve_borrowed,
            py_memoryview_is_contiguous=lambda view: 1,
            py_memoryview_is_fortran_contiguous=lambda view: 1,
            atomic_rmw_i64=self.count,
            py_exc_new=lambda kind, s: ({62: "buffer"}[kind], s),
            py_raise_owned=self.errors.append,
            _value_error=lambda s: self.errors.append(("value", s)),
            _type_error=lambda s: self.errors.append(("type", s)),
            _runtime_error=lambda s: self.errors.append(("runtime", s)),
            _not_a_buffer=lambda obj, before: self.errors.append(("type", (before or "") + "a bytes-like object is required")),
        )
        load_functions(RUNTIME / "py_capi_buffer_runtime.py", {
            "PyObject_CheckBuffer", "PyObject_GetBuffer",
            "PyMemoryView_FromObject",
        }, self.ns)
        load_functions(RUNTIME / "py_obj_stubs.py", {"py_bytes_data_ptr"}, self.ns)
        load_functions(RUNTIME / "py_capi_misc_runtime.py", {"PyBuffer_Release"}, self.ns)

    def guard(self, n):
        self.no_park += n
        assert self.no_park >= 0

    def enter_borrowed(self, layout, slots):
        assert self.no_park and not self.locked and slots not in self.frames
        if self.fail_frame:
            return 0
        self.frames[slots] = layout
        return 1

    def leave_borrowed(self, slots):
        assert not self.locked and not self.no_park
        assert self.load(slots) == 0
        del self.frames[slots]

    def resolve_borrowed(self, slots, off):
        assert self.locked and (slots in self.frames or self.conservative)
        return self.load(slots, off)

    def raw(self, size):
        address = self.next_address
        self.next_address += (size + 15) // 16 * 16
        return address

    def load(self, pointer, offset=0):
        if isinstance(pointer, str):
            # global_addr is the identity: a name reads a model global.
            assert offset == 0
            return self.globals.get(pointer, 0)
        return self.memory.get(pointer + offset, 0)

    def store(self, pointer, offset, value):
        self.memory[pointer + offset] = value

    def zero(self, pointer, value, size):
        for offset in range(size):
            self.store(pointer, offset, value)

    def malloc(self, size):
        if self.fail_malloc:
            return 0
        pointer = self.raw(size)
        self.allocations.add(pointer)
        return pointer

    def free(self, pointer):
        self.allocations.remove(pointer)

    def lock(self, locked):
        assert self.locked != locked
        assert not self.payload_locked
        self.locked = locked

    def payload_lock(self, n):
        # A bytearray payload lock nests inside the graph lock (py_obj_stubs.py).
        assert self.locked
        self.payload_locked += n
        assert self.payload_locked in (0, 1)

    def pin(self, pointer, pin):
        assert self.locked
        if pin:
            assert pointer not in self.pins
            self.pins.add(pointer)
        else:
            self.pins.remove(pointer)

    def retain(self, pointer, delta):
        self.retains[pointer] = self.retains.get(pointer, 0) + delta

    def edge(self, owner, slot):
        assert slot == owner + 16
        self.edges.append(owner)
        return self.load(slot)

    def count(self, operation, pointer, offset, change, order):
        assert operation == "add"
        self.store(pointer, offset, self.load(pointer, offset) + change)

    def new_view(self, source):
        # Constructor double only: test_memoryview_exporter_attribute runs the
        # real one. A view of a view takes that view's base.
        if not source or source & 1 or self.load(source, 8) not in (
                abi.PY_TYPE_BYTES, abi.PY_TYPE_BYTEARRAY, abi.PY_TYPE_MEMORYVIEW):
            self.errors.append(("type", "a bytes-like object is required"))
            return 0
        leaf = source
        if self.load(source, 8) == abi.PY_TYPE_MEMORYVIEW:
            leaf = self.load(source, abi.PYMEMORYVIEWOBJECT_BASE_OFFSET)
        pointer = self.raw(abi.PYMEMORYVIEWOBJECT_DIMS_OFFSET + 16)
        self.store(pointer, 8, abi.PY_TYPE_MEMORYVIEW)
        self.store(pointer, abi.PYMEMORYVIEWOBJECT_BASE_OFFSET, leaf)
        self.store(pointer, abi.PYMEMORYVIEWOBJECT_START_OFFSET, self.ns["py_bytes_data_ptr"](leaf))
        self.store(pointer, abi.PYMEMORYVIEWOBJECT_NBYTES_OFFSET, 7)
        self.store(pointer, abi.PYMEMORYVIEWOBJECT_ITEMSIZE_OFFSET, 1)
        self.store(pointer, abi.PYMEMORYVIEWOBJECT_NDIM_OFFSET, 1)
        self.store(pointer, abi.PYMEMORYVIEWOBJECT_FORMAT_OFFSET, ord("B"))
        self.store(pointer, abi.PYMEMORYVIEWOBJECT_READONLY_OFFSET,
                   int(self.load(leaf, 8) == abi.PY_TYPE_BYTES))
        self.store(pointer, abi.PYMEMORYVIEWOBJECT_DIMS_OFFSET, 7)
        self.store(pointer, abi.PYMEMORYVIEWOBJECT_DIMS_OFFSET + 8, 1)
        return pointer

    def chain(self, depth, writable):
        leaf = self.raw(64)
        self.store(leaf, 8, abi.PY_TYPE_BYTEARRAY if writable else abi.PY_TYPE_BYTES)
        self.store(leaf, 16, 7)
        offset = self.ns["PYBYTEARRAYOBJECT_DATA_OFFSET" if writable else "PYBYTESOBJECT_DATA_OFFSET"]
        for index, byte in enumerate(b"lease\x00x"):
            self.store(leaf, offset + index, byte)
        outer = leaf
        for _ in range(depth):
            outer = self.ns["PyMemoryView_FromObject"](outer)
        self.edges.clear()
        return leaf, outer


@pytest.mark.parametrize("depth", DEPTHS)
@pytest.mark.parametrize("writable", (False, True))
@pytest.mark.parametrize("reverse", (False, True))
def test_production_buffer_probe_selects_data_and_owner_once(depth, writable, reverse):
    model = BufferModel()
    # Only in the model, give the two exact leaf types different payload locations.
    model.ns["PYBYTESOBJECT_DATA_OFFSET"] += 3
    model.ns["PYBYTEARRAYOBJECT_DATA_OFFSET"] += 7
    leaf, outer = model.chain(depth, writable)
    assert model.ns["PyObject_CheckBuffer"](outer) == 1
    assert not model.edges
    views = [model.raw(80), model.raw(80)]
    for view in views:
        model.edges.clear()
        assert model.ns["PyObject_GetBuffer"](outer, view, 0x1C | int(writable)) == 0
        # A view holds the leaf itself: one base read at any depth.
        assert model.edges == ([outer] if depth else [])
        payload = model.load(view, 0)
        assert bytes(model.load(payload, i) for i in range(7)) == b"lease\x00x"
        assert model.load(view, 8) == outer
        assert model.load(view, 16) == 7
        assert model.load(view, 24) == 1
        assert model.load(view, 32) == int(not writable)
        assert model.load(view, 36) == 1
        if depth:  # The view's own format; its record is counted in the view.
            assert model.load(model.load(view, 40)) == ord("B")
        else:
            assert model.load(view, 40) == "B"
        assert model.load(model.load(view, 48)) == 7
        assert model.load(model.load(view, 56)) == 1
        assert model.load(view, 64) == 0
        assert model.load(model.load(view, 72), 16) == leaf

    def counted():  # The records a view counts, which its release() waits for.
        return model.load(outer, abi.PYMEMORYVIEWOBJECT_EXPORTS_OFFSET) if depth else len(model.allocations)

    assert counted() == 2
    assert not model.pins
    assert model.retains[outer] == 2
    first, last = reversed(views) if reverse else views
    model.ns["PyBuffer_Release"](first)
    assert counted() == 1
    assert not model.pins
    assert model.retains[outer] == 1
    assert len(model.allocations) == 1
    model.ns["PyBuffer_Release"](last)
    assert counted() == 0
    assert not model.pins and not model.allocations
    assert model.retains[outer] == 0
    assert model.globals["pcc_capi_buffer_lease_head"] == 0
    for view in views:
        assert all(model.load(view, offset) == 0 for offset in range(80))
        model.ns["PyBuffer_Release"](view)  # Idempotent release.
    assert not model.errors and not model.locked


@pytest.mark.parametrize("kind", ("null", "tagged", "unsupported", "readonly", "malloc"))
def test_production_buffer_failure_preserves_empty_export(kind):
    model = BufferModel()
    _, outer = model.chain(17, False)
    if kind == "null":
        outer = 0
    elif kind == "tagged":
        outer = 3
    elif kind == "unsupported":
        outer = model.raw(32)
        model.store(outer, 8, abi.PY_TYPE_TUPLE)  # Ordinary empty tuple, not an exporter.
    if kind in ("null", "tagged", "unsupported"):
        def unexpected_payload(obj):
            pytest.fail("non-exporters must not reach the leaf payload accessor")
        model.ns["py_bytes_data_ptr"] = unexpected_payload
    model.fail_malloc = kind == "malloc"
    view = model.raw(80)
    model.zero(view, 99, 80)
    assert model.ns["PyObject_GetBuffer"](outer, view, int(kind == "readonly")) == -1
    assert all(model.load(view, offset) == 0 for offset in range(80))
    assert not model.pins and not model.allocations and not model.retains
    assert not model.locked and not model.frames and not model.no_park
    assert model.errors == [{
        "malloc": ("runtime", "out of memory creating buffer view"),
        "readonly": ("buffer", "memoryview: underlying buffer is not writable"),
    }.get(kind, ("type", "a bytes-like object is required"))]
    if outer and not outer & 1:
        assert model.load(outer, abi.PYMEMORYVIEWOBJECT_EXPORTS_OFFSET) == 0
    if kind in ("null", "tagged", "unsupported"):
        assert model.ns["PyObject_CheckBuffer"](outer) == 0
        assert model.ns["PyMemoryView_FromObject"](outer) == 0
        assert model.errors[-1] == ("type", "a bytes-like object is required")


def test_buffer_leaf_borrowed_pointer_in_final_runtime_ir(tmp_path):
    # Compile the whole real module, then apply the runtime archive's final
    # optimization sequence. Never substitute a copied/extracted tiny helper.
    import re

    from pcc.frontends.python.pipeline import compile_python
    from pcc.frontends.python.owned_runtime_build import runtime_ir_passes
    from pcc.ir.optimization.driver import optimize_ir

    output = tmp_path / "buffer.ll"
    compile_python(
        str(RUNTIME / "py_capi_buffer_runtime.py"), str(output),
        backend="self", emit_llvm_only=True, python_library=True,
    )
    text = optimize_ir(output.read_text(), runtime_ir_passes(str(RUNTIME.parent)))
    symbol = "user_py_capi_buffer_runtime__buffer_leaf"
    match = re.search(
        r"^define[^\n]*\bptr\s+@" + re.escape(symbol) + r"\([^\n]*\n(.*?)^}",
        text, re.M | re.S,
    )
    assert match is not None, "buffer-leaf helper must return raw ptr"
    body = match.group(1)
    returns = [line.strip() for line in body.splitlines() if line.strip().startswith("ret ")]
    assert returns and all(line.startswith("ret ptr ") for line in returns)
    # Inspect only this helper's own calls. The real read barrier may perform
    # legitimate healing/ownership work in its separate implementation.
    calls = re.findall(r"\b(?:call|invoke)\b[^\n]*@([\w.$]+)\(", body)
    assert not any(re.search(
        r"(?:incref|decref|root_copy|root_move|store_root|foreign_lease|note_frame)", name
    ) for name in calls), calls
    assert "_buffer_lease_owner" not in text


def test_production_buffer_null_output_preserves_error_without_export():
    model = BufferModel()
    _, outer = model.chain(17, False)
    assert model.ns["PyObject_GetBuffer"](outer, 0, 0) == -1
    assert model.errors == [("runtime", "NULL Py_buffer")]
    assert not model.edges
    assert not model.pins and not model.allocations and not model.retains
    assert model.globals["pcc_capi_buffer_lease_head"] == 0
    assert not model.locked


@pytest.mark.parametrize("container", (0, 1))
def test_getbuffer_length_linearizes_when_record_is_committed(container):
    # Entirely model storage. A legitimate nonempty clear completes before
    # C admission. Check only .len / .shape and the retained object, never
    # read the old .buf or inspect a live native address. In container
    # mode the clear holds the leaf's container lock alone, never inside
    # GetBuffer's payload section. A bytearray that a view exports cannot be
    # cleared, so only the bytearray itself is asked for a buffer here.
    model = BufferModel()
    model.globals["pcc_gc_list_container_mode"] = container
    leaf, original = model.chain(0, True)
    view = model.raw(80)
    held = []
    def container_lock(obj):
        assert not model.payload_locked and not held
        held.append(obj)
    def container_unlock(obj):
        assert held == [obj]
        held.pop()
        model.clear_locks.append(obj)
    model.clear_locks = []
    clear_ns = dict(model.ns)
    clear_ns.update(pcc_gc_frame_enter_local=lambda layout, slot: None,
                    pcc_gc_frame_leave_local=lambda slot: None,
                    pcc_container_lock=container_lock,
                    pcc_container_unlock=container_unlock,
                    pcc_gc_resolve_borrowed_root_slot_unlocked=lambda slot, off: model.load(slot, off))
    load_functions(RUNTIME / "py_obj_stubs.py", {"py_bytearray_clear"}, clear_ns)
    allocations = []
    def allocate_record(size):
        assert not model.locked and not model.no_park
        assert not model.pins and not model.globals["pcc_capi_buffer_lease_head"]
        clear_ns["py_bytearray_clear"](leaf)
        assert model.load(leaf, 16) == 0
        allocations.append(size)
        return model.malloc(size)
    model.ns["PyMem_Malloc"] = allocate_record
    assert model.ns["PyObject_GetBuffer"](original, view, 0x1d) == 0
    assert allocations == [48] and model.load(view, 8) == original
    actual = (model.load(view, 16), model.load(model.load(view, 48)))
    model.ns["PyBuffer_Release"](view)
    assert not model.pins and not model.frames and not model.allocations and not model.errors
    assert actual == (0, 0)
    assert model.clear_locks == ([leaf] if container else []) and not held


def test_getbuffer_registration_failure_does_not_mask_readonly_or_publish():
    model = BufferModel()
    _, readonly = model.chain(2, False)
    _, mutable = model.chain(2, True)
    model.fail_frame = True
    def must_not_allocate(size):
        pytest.fail("record allocation after failed validation or frame admission")
    model.ns["PyMem_Malloc"] = must_not_allocate
    for original, error in ((readonly, ("buffer", "memoryview: underlying buffer is not writable")),
                            (mutable, ("runtime", "out of memory creating buffer view"))):
        view = model.raw(80)
        model.zero(view, 99, 80)
        assert model.ns["PyObject_GetBuffer"](original, view, 1) == -1
        assert all(model.load(view, offset) == 0 for offset in range(80))
        assert model.errors[-1] == error
    assert not model.pins and not model.frames and not model.retains and not model.allocations
    assert not model.no_park and not model.locked


def test_getbuffer_reloads_original_and_samples_live_base_at_commit():
    # Two generations of the same model graph. No native storage or actual
    # payload pointer is observed; a moving collector's update is modeled
    # on the original borrowed root, whose current base is sampled at commit.
    model = BufferModel()
    leaf, outer = model.chain(2, True)
    moved_leaf, moved_outer = model.chain(2, True)
    view = model.raw(80)
    def allocate_after_forwarding(size):
        assert not model.locked and not model.no_park
        (slots,) = model.frames
        assert model.load(slots) == outer
        assert model.load(slots, 8) == 0
        model.store(slots, 0, moved_outer)
        return model.malloc(size)
    model.ns["PyMem_Malloc"] = allocate_after_forwarding
    assert model.ns["PyObject_GetBuffer"](outer, view, 0x1c) == 0
    assert model.load(view, 8) == moved_outer
    assert not model.pins
    assert model.retains == {moved_outer: 1}
    model.ns["PyBuffer_Release"](view)
    assert model.retains == {moved_outer: 0}
    assert not model.pins and not model.frames and not model.allocations


def test_getbuffer_revalidates_view_after_record_allocation():
    model = BufferModel()
    leaf, outer = model.chain(2, True)
    view = model.raw(80)
    def allocate_after_release(size):
        assert not model.locked and not model.no_park
        model.store(outer, abi.PYMEMORYVIEWOBJECT_START_OFFSET, 0)
        (slots,) = model.frames
        assert model.load(slots) == outer and model.load(slots, 8) == 0
        return model.malloc(size)
    model.ns["PyMem_Malloc"] = allocate_after_release
    assert model.ns["PyObject_GetBuffer"](outer, view, 0x1c) == -1
    assert model.errors == [("value", "operation forbidden on released memoryview object")]
    assert all(model.load(view, off) == 0 for off in range(80))
    assert model.load(outer, abi.PYMEMORYVIEWOBJECT_EXPORTS_OFFSET) == 0
    assert model.load(leaf, abi.PYBYTEARRAYOBJECT_EXPORTS_OFFSET) == 0
    assert not model.frames and not model.allocations and not model.retains
    assert not model.globals["pcc_capi_buffer_lease_head"]
    assert not model.locked and not model.no_park
    model.ns["PyMem_Malloc"] = lambda n: pytest.fail("released view allocated a record")
    assert model.ns["PyObject_GetBuffer"](outer, view, 0x1c) == -1
    assert not model.frames and not model.allocations
