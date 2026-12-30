"""A view owns its exact exporter and counts one export of a bytearray."""
import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.owned_regression_support import (
    assert_owned_program, assert_reference_program, explicit_owned_runtime,
)
from tests.python.runtime_body_model import RUNTIME, load_functions


class ViewModel:
    """Runs py_memoryview_runtime's object functions on word-addressed memory."""

    def __init__(self, kind):
        self.memory, self.live, self.refs, self.exports = {}, {}, {}, {}
        self.next_address, self.errors, self.fail_allocation = 0x1000, [], False
        self.ns = dict(
            null=lambda: 0, ptr_is_null=lambda value: int(value == 0),
            ptr_eq=lambda a, b: int(a == b), ptr_add=lambda base, offset: base + offset,
            is_tagged_int=lambda value: value & 1, cstr=lambda text: text,
            stack_alloc=self.address, memcpy=self.copy, strlen=self.strlen,
            load_i8=self.load, load_i32=self.load, load_i64=self.load, load_ptr=self.load,
            store_i8=self.store, store_i32=self.store, store_i64=self.store, store_ptr=self.store,
            atomic_load_i64=lambda base, offset, order: self.load(base, offset),
            pcc_gc_alloc=self.allocate, pcc_gc_free_object_memory=self.free,
            pcc_gc_load_ptr=lambda owner, slot: self.load(slot, 0),
            pcc_gc_store_ptr=self.store_member, pcc_gc_store_field_ptr=self.store_member,
            py_gc_track=lambda obj: None,
            pcc_py_gc_minor_graph_lock=lambda: None,
            pcc_py_gc_minor_graph_unlock=lambda: None,
            pcc_memoryview_free_owned_buffer=lambda buffer: pytest.fail("no buffer was made"),
            py_bytearray_view_export=self.export,
            py_bytes_len=lambda leaf: 3, py_bytes_data_ptr=lambda leaf: leaf + 64,
            py_bytes_payload=lambda value: 0, py_bytearray_payload=lambda value: 0,
            py_incref=self.retain, py_decref=self.drop,
            py_err_occurred=lambda: int(bool(self.errors)),
            py_exc_new=lambda kind, message: (kind, message),
            py_raise_owned=self.errors.append,
        )
        load_functions(RUNTIME / "py_memoryview_runtime.py", {
            "py_memoryview_new", "py_bytearray_member_view", "py_memoryview_release", "py_dealloc_memoryview",
            "py_memoryview_exporter", "py_memoryview_whole_base",
        }, self.ns)
        self.source = self.allocate(128, abi.PY_TYPE_BYTEARRAY if kind == "bytearray" else abi.PY_TYPE_BYTES, 0)

    def address(self, size):
        self.next_address += (size + 15) // 16 * 16
        return self.next_address - (size + 15) // 16 * 16

    def allocate(self, size, tag, flags):
        if self.fail_allocation:
            return 0
        obj = self.address(size)
        self.live[obj], self.refs[obj] = tag, 1
        self.store(obj, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET, tag)
        return obj

    def free(self, obj):
        assert self.refs[obj] == 0
        del self.live[obj]

    def load(self, base, offset):
        if isinstance(base, str):
            return ord(base[offset]) if offset < len(base) else 0
        return self.memory.get(base + offset, 0)

    def strlen(self, text):
        length = 0
        while self.load(text, length):
            length += 1
        return length

    def store(self, base, offset, value):
        self.memory[base + offset] = value

    def copy(self, destination, source, size):
        for offset in range(size):
            self.memory[destination + offset] = self.memory.get(source + offset, 0)

    def store_member(self, owner, slot, value):
        prior = self.load(slot, 0)
        if value:
            self.retain(value)
        self.store(slot, 0, value)
        if prior:
            self.drop(prior)

    def export(self, leaf, change):
        assert leaf in self.live
        self.exports[leaf] = self.exports.get(leaf, 0) + change
        assert self.exports[leaf] >= 0

    def retain(self, obj):
        assert obj in self.live
        self.refs[obj] += 1

    def drop(self, obj):
        assert obj in self.live and self.refs[obj] > 0
        self.refs[obj] -= 1
        if self.refs[obj] == 0:
            if self.live[obj] == abi.PY_TYPE_MEMORYVIEW:
                self.ns["py_dealloc_memoryview"](obj)
            else:
                assert self.exports.get(obj, 0) == 0
                self.free(obj)

    def views(self, depth):
        chain = [self.source]
        for _ in range(depth):
            chain.append(self.ns["py_memoryview_new"](chain[-1]))
        return chain[1:]


@pytest.mark.parametrize("kind", ("bytes", "bytearray"))
@pytest.mark.parametrize("depth", (1, 2, 5))
@pytest.mark.parametrize("newest_first", (False, True))
def test_each_view_owns_the_exporter_itself(kind, depth, newest_first):
    model = ViewModel(kind)
    views = model.views(depth)
    # No view holds another view: the base is always the exact leaf.
    assert model.refs[model.source] == depth + 1
    assert model.exports.get(model.source, 0) == (depth if kind == "bytearray" else 0)
    assert all(model.ns["py_memoryview_whole_base"](view) for view in views)
    got = model.ns["py_memoryview_exporter"](views[-1])
    assert got == model.source
    model.drop(model.source)
    for view in reversed(views) if newest_first else views:
        model.drop(view)
    # The object .obj returned is an owner of its own.
    assert model.live == {got: model.live[got]} and model.refs[got] == 1
    model.drop(got)
    assert not model.live and not model.errors


@pytest.mark.parametrize("kind", ("bytes", "bytearray"))
def test_release_gives_the_exporter_back_once(kind):
    model = ViewModel(kind)
    first, second = model.views(2)
    release = model.ns["py_memoryview_release"]
    assert release(first) == 0 and release(first) == 0
    assert model.refs[model.source] == 2
    assert model.exports.get(model.source, 0) == (1 if kind == "bytearray" else 0)
    assert model.ns["py_memoryview_exporter"](first) == 0
    assert model.ns["py_memoryview_new"](first) == 0
    message = "operation forbidden on released memoryview object"
    assert model.errors == [(2, message)] * 2
    assert model.ns["py_memoryview_exporter"](second) == model.source
    for obj in (model.source, first, second, model.source):
        model.drop(obj)
    assert not model.live


def test_subclass_views_keep_the_owner_and_count_exports_on_its_storage():
    model = ViewModel("bytearray")
    owner = model.allocate(128, abi.PY_TYPE_INSTANCE, 0)
    model.ns["py_bytearray_payload"] = lambda obj: model.source if obj == owner else 0
    first = model.ns["py_bytearray_member_view"](owner, model.source)
    second = model.ns["py_memoryview_new"](first)
    assert model.exports == {model.source: 2}
    assert model.refs[owner] == 3
    model.drop(first)
    assert model.exports[model.source] == 1
    answer = model.ns["py_memoryview_exporter"](second)
    assert answer == owner
    assert model.ns["py_memoryview_release"](second) == 0
    assert model.exports[model.source] == 0
    for obj in (owner, second, answer, model.source):
        model.drop(obj)
    assert not model.live and not model.errors


def test_release_waits_for_a_c_buffer_record():
    model = ViewModel("bytearray")
    view, = model.views(1)
    model.store(view, abi.PYMEMORYVIEWOBJECT_EXPORTS_OFFSET, 1)
    assert model.ns["py_memoryview_release"](view) == -1
    assert model.errors[0][0] == 62
    assert model.refs[model.source] == 2 and model.exports[model.source] == 1
    model.store(view, abi.PYMEMORYVIEWOBJECT_EXPORTS_OFFSET, 0)
    assert model.ns["py_memoryview_release"](view) == 0
    assert model.refs[model.source] == 1 and model.exports[model.source] == 0


@pytest.mark.parametrize("pending", ([], ["the allocator's own error"]))
def test_failed_allocation_leaves_the_exporter_unchanged(pending):
    model = ViewModel("bytearray")
    view, = model.views(1)
    model.fail_allocation = True
    for source in (model.source, view):
        model.errors[:] = pending
        assert model.ns["py_memoryview_new"](source) == 0
        assert model.errors == (pending or [(19, "memoryview: out of memory")])
    assert model.refs[model.source] == 2 and model.exports[model.source] == 1


PROGRAM = """import gc

def owner(view):
    return view.obj

def just_owner():
    return memoryview(memoryview(bytearray(b'246'))).obj

def main():
    b = b'123'
    vb = memoryview(b)
    nb = memoryview(vb)
    print(vb.obj is b, nb.obj is b, owner(nb) is b)
    data = bytearray(b'123')
    direct = memoryview(data)
    nested = memoryview(direct)
    print(direct.obj is data, nested.obj is data, getattr(nested, 'obj') is data)
    alias = owner(nested)
    alias[0] = 57
    print(bytes(data), int(nested))
    keep = just_owner()
    gc.collect()
    print(isinstance(keep, bytearray), bytes(keep))
    print(getattr(data, 'obj', None) is None)

main()
"""
EXPECTED = "True True True\nTrue True True\nb'923' 923\nTrue b'246'\nTrue\n"


def test_exporter_attribute_public_reference(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
def test_exporter_attribute_public_native(python_program_compiler, request,
                                          explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params['python_program_compiler']
    assert_owned_program(PROGRAM, EXPECTED, tmp_path, python_program_compiler, mode,
                         explicit_owned_runtime, capfd)
