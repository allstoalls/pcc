"""List-to-tuple conversion owns what it copies, across collection points."""
from __future__ import annotations

import os
import subprocess

import pytest

from pcc.runtime.py import py_abi_constants as abi
from test_exception_constructor_roots import _Object, _Slots
from test_runtime_getter_roots import _GetterMemory
from tests.python.runtime_collector_contract_model import ConfiguredConsumer


class _TupleMemory(ConfiguredConsumer, _GetterMemory):
    def __init__(self, backend=4, phase="unregister", after_unlink=False,
                 prior_pin=False, fail="", fail_register=0, count=2):
        super().__init__(backend=backend, phase=phase, prior_pin=prior_pin,
                         fail_register=fail_register)
        self.after_unlink, self.fail = after_unlink, fail
        self.out = None
        self.release_depth = 0
        self.operation_error = None
        self.cleanup_error = False
        self.lst.fields[abi.PYLISTOBJECT_LENGTH_OFFSET] = count
        self.lst.fields[abi.PYLISTOBJECT_CAPACITY_OFFSET] = count
        for index in range(count):
            self.items.fields[index * 8] = self.item
        self.item.references = count
        self.lst.flags |= abi.PY_FLAG_GC_PINNED if prior_pin else 0
        self.caller_slot = _Slots(8)
        self.caller_slot.fields[0] = self.lst
        self.caller_handle = object()
        self.handles[self.caller_handle] = self.caller_slot
        self.namespace.update({
            "memset": self.zero, "store_i32": self.write, "store_i64": self.write,
            "py_decref": self.decref,
            "py_err_occurred": lambda: int(self.error is not None),
            "py_current_exception": lambda: self.error,
            "py_clear_exception": self.clear_error,
            "py_raise": self.raise_error,
            "py_raise_owned": self.raise_owned,
            "py_exc_new": self.new_exception,
        })
        self.load("pcc/runtime/py/py_tuple.py")
        self.namespace.update({"py_tuple_new": self.new_tuple, "pcc_gc_share_run": self.share_run,
                               "py_gc_track": lambda value: None})
        self.configure_consumer()

    def share_run(self, items, count, times, out):
        """py_incref and a store for each place; pcc/proof/shared_run.py."""
        for place in range(count * times):
            item = self.read(items, place % count * 8)
            self.incref(item)
            self.write(out, place * 8, item)

    def zero(self, slot, _byte, size):
        for offset in range(0, size, 8):
            self.write(slot, offset, None)

    def gc(self, phase):
        super().gc(phase)
        self.error = self.resolve(self.error)
        self.operation_error = self.resolve(self.operation_error)

    def register(self, slot):
        # Target conversion setup, not the nested getter's own registration
        # protocol (the real read barrier can heal its pre-link addresses).
        conversion_root = self.registrations < 4
        if conversion_root:
            self.gc("register_before")
        handle = super().register(slot)
        if conversion_root:
            self.gc("register_after")
        return handle

    def unregister(self, handle):
        if not self.after_unlink:
            self.gc("unregister")
        del self.handles[handle]
        if self.after_unlink:
            self.gc("unregister")

    def new_tuple(self, size):
        self.gc("allocation")
        if self.fail == "allocation":
            self.raise_owned(self.new_exception(19, "tuple: out of memory"))
            return None
        self.out = self.make(abi.PY_TYPE_TUPLE)
        self.out.fields[abi.PYTUPLEOBJECT_LEN_OFFSET] = size
        return self.out

    def new_exception(self, _tag, _message):
        self.operation_error = self.make(abi.PY_TYPE_EXC)
        return self.operation_error

    def decref(self, value):
        assert self.depth == 0, "finalizers must run outside the graph lease"
        self.release_depth += 1
        if isinstance(value, _Object):
            assert value.alive, "stale owner during release"
            value.references -= 1
            if value.references == 0:
                if value.tag == abi.PY_TYPE_TUPLE:
                    if self.cleanup_error:
                        self.error = self.make(abi.PY_TYPE_EXC)
                    for offset, item in list(value.fields.items()):
                        if offset >= abi.PYTUPLEOBJECT_ITEMS_OFFSET:
                            self.decref(item)
                value.alive = False
        self.release_depth -= 1
        if self.release_depth == 0:
            self.gc("decref")

    def clear_error(self):
        error, self.error = self.error, None
        self.decref(error)

    def raise_error(self, error):
        self.incref(error)
        old, self.error = self.error, error
        self.decref(old)

    def raise_owned(self, error):
        self.raise_error(error)
        self.decref(self.resolve(error))

    def convert(self):
        return self.namespace["py_tuple_from_list"](self.lst)

    def assert_balanced(self):
        assert self.handles == {self.caller_handle: self.caller_slot}
        assert self.depth == self.pins == 0
        assert self.resolve(self.lst).references == 1


class _NamedTupleMemory(_TupleMemory):
    """Run the actual binder and tuple operations with an owned keyword dict."""

    def __init__(self, fail=""):
        super().__init__(backend=0, fail=fail)
        self.none = self.make(abi.PY_TYPE_NONE)
        self.global_cell("py_None").fields[0] = self.none
        self.keywords = self.make(abi.PY_TYPE_DICT)
        self.entries = {}
        self.lookups = []
        self.tracked = []
        self.namespace.update({
            "py_dict_len": lambda d: len(self.entries),
            "py_dict_entry_key_at": lambda d, i: self.owned(tuple(self.entries)[i]),
            "py_dict_get": self.lookup,
            "py_gc_track": self.tracked.append,
        })

    def owned(self, value):
        self.incref(value)
        return value

    def lookup(self, mapping, key):
        assert mapping is self.keywords
        self.lookups.append(key)
        return self.owned(self.entries.get(key))

    def words(self, items):
        value = self.make(abi.PY_TYPE_TUPLE)
        value.fields[abi.PYTUPLEOBJECT_LEN_OFFSET] = len(items)
        for index, item in enumerate(items):
            value.fields[abi.PYTUPLEOBJECT_ITEMS_OFFSET + index * abi.C_POINTER_SIZE] = item
        return value

    def bind(self, names, defaults, args):
        return self.namespace["py_namedtuple_values"](
            self.words(names), self.words(defaults), self.words(args), self.keywords)


def test_namedtuple_values_transfer_each_selected_owner_and_track_cycles():
    memory = _NamedTupleMemory()
    x, y, z = (memory.make(abi.PY_TYPE_STR) for _ in range(3))
    arg = memory.make(abi.PY_TYPE_STR)
    default = memory.make(abi.PY_TYPE_LIST)
    selected = memory.make(abi.PY_TYPE_STR)
    memory.entries[z] = selected
    result = memory.bind((x, y, z), (default, 9), (arg,))
    assert memory.tracked == [result]
    assert memory.lookups == [y, z]
    assert memory.entries == {z: selected}
    for i, item in enumerate((arg, default, selected)):
        assert memory.read(result, abi.PYTUPLEOBJECT_ITEMS_OFFSET + i * abi.C_POINTER_SIZE) is item
        assert item.references == 2
    memory.decref(result)
    assert all(obj.references == 1 for obj in (x, y, z, arg, default, selected))
    memory.assert_balanced()


@pytest.mark.parametrize("case", ["missing", "duplicate", "unexpected", "non-string", "allocation"])
def test_namedtuple_declines_do_not_steal_arguments_or_hide_allocation_errors(case):
    memory = _NamedTupleMemory(fail=case)
    x, y, z = (memory.make(abi.PY_TYPE_STR) for _ in range(3))
    arg = memory.make(abi.PY_TYPE_STR)
    item = memory.make(abi.PY_TYPE_LIST)
    key = {"missing": z, "duplicate": x, "non-string": memory.make(abi.PY_TYPE_INSTANCE)}.get(
        case, memory.make(abi.PY_TYPE_STR))
    memory.entries[key] = item
    defaults = (7,) if case == "missing" else (7, 9)
    result = memory.bind((x, y, z), defaults, (arg,))
    if case == "allocation":
        assert result is None and memory.error is memory.operation_error and memory.error.alive
    else:
        assert result is memory.none and memory.error is None
        memory.decref(result)
        if case == "non-string":
            assert not memory.lookups and memory.out is None
        else:
            assert not memory.out.alive
    assert memory.entries == {key: item}
    assert all(obj.references == 1 for obj in (x, y, z, arg, item, key, memory.none))
    memory.assert_balanced()


@pytest.mark.parametrize("backend", (0,))
@pytest.mark.parametrize("prior_pin", (False, True))
@pytest.mark.parametrize("count", (0, 1, 3))
def test_tuple_conversion_keeps_ownership_and_existing_pins(backend, prior_pin, count):
    memory = _TupleMemory(backend=backend, prior_pin=prior_pin, count=count)
    result = memory.convert()
    assert result is memory.resolve(memory.out) and result.references == 1
    assert memory.read(result, abi.PYTUPLEOBJECT_LEN_OFFSET) == count
    assert memory.item.references == count * 2
    assert bool(memory.item.flags & abi.PY_FLAG_GC_PINNED) == prior_pin
    assert bool(memory.lst.flags & abi.PY_FLAG_GC_PINNED) == prior_pin
    assert not result.flags & abi.PY_FLAG_GC_PINNED
    memory.assert_balanced()


@pytest.mark.parametrize("backend", (0,))
def test_tuple_conversion_accepts_tagged_elements_and_null_input(backend):
    memory = _TupleMemory(backend=backend)
    memory.items.fields.update({0: 85, 8: 87})
    result = memory.convert()
    assert memory.read(result, abi.PYTUPLEOBJECT_ITEMS_OFFSET) == 85
    assert memory.read(result, abi.PYTUPLEOBJECT_ITEMS_OFFSET + 8) == 87
    assert memory.namespace["py_tuple_from_list"](None) is None
    memory.assert_balanced()


@pytest.mark.parametrize("backend", (0,))
def test_failed_tuple_conversion_keeps_the_items_and_the_error(backend):
    memory = _TupleMemory(backend=backend, fail="allocation")
    assert memory.convert() is None
    assert memory.error is not None and memory.error.alive
    assert memory.error.tag == abi.PY_TYPE_EXC and memory.error.references == 1
    assert memory.error is memory.operation_error
    assert memory.item.references == 2
    memory.assert_balanced()


@pytest.mark.parametrize("backend", (0,))
def test_tuple_conversion_starts_again_when_the_list_has_changed(backend):
    memory = _TupleMemory(backend=backend, count=3)
    made = []
    original_new = memory.namespace["py_tuple_new"]

    def shorter_meanwhile(size):
        result = original_new(size)
        made.append(result)
        if len(made) == 1:
            memory.lst.fields[abi.PYLISTOBJECT_LENGTH_OFFSET] = 2
        return result

    memory.namespace["py_tuple_new"] = shorter_meanwhile
    result = memory.convert()
    assert [value.alive for value in made] == [False, True] and result is made[1]
    assert memory.read(result, abi.PYTUPLEOBJECT_LEN_OFFSET) == 2
    assert memory.item.references == 3 + 2
    memory.assert_balanced()


@pytest.mark.parametrize("backend", (0,))
def test_tuple_conversion_owned_return_restores_preexisting_output_pin(backend):
    memory = _TupleMemory(backend=backend)
    original_new = memory.namespace["py_tuple_new"]

    def pinned_new(size):
        result = original_new(size)
        result.flags |= abi.PY_FLAG_GC_PINNED
        return result

    memory.namespace["py_tuple_new"] = pinned_new
    result = memory.convert()
    assert result.flags & abi.PY_FLAG_GC_PINNED
    assert result.references == 1
    memory.assert_balanced()


_NATIVE_SOURCE = '''import gc
class Record:
    def __init__(self, value):
        self.value = value

def consume(first, middle, last):
    assert first is middle
    assert first is last
    return first

def suspended(record):
    result = (record, (yield record), record)
    yield result

def main():
    for iteration in range(24):
        record = Record(iteration)
        source = [record, record]
        # Mixed tuple splats and dynamic call argument normalization both
        # execute py_tuple_from_list, including source/result/item owners.
        converted = (record, *source, record)
        assert len(converted) == 4
        for item in converted:
            assert item is record
            assert item.value == iteration
        callback = consume
        assert callback(record, *[record], record) is record
        generator = suspended(record)
        assert next(generator) is record
        gc.collect()
        resumed = generator.send(record)
        assert len(resumed) == 3
        assert resumed[0] is record
        assert resumed[1] is record
        assert resumed[2] is record
        assert next(generator, None) is None
        gc.collect()
        assert converted[0] is record
        assert converted[3].value == iteration
    print("TUPLE_CONVERSION_ROOTS_OK")
main()
'''


@pytest.mark.integration
def test_tuple_conversion_executes_all_collectors(tmp_path, monkeypatch,
        pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "tuple_conversion_roots.py"
    source.write_text(_NATIVE_SOURCE)
    binary = tmp_path / "tuple_conversion_roots"
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    python_program_compiler(str(source), str(binary), backend="self",
        ir_scaffold_mode="on",
        runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        result = subprocess.run([str(binary)], capture_output=True, text=True,
            timeout=30, env=dict(os.environ, PCC_GC_BACKEND=str(backend),
                                 PCC_GC_REFCOUNT_PROVENANCE_PROBE="2"))
        assert result.returncode == 0, (backend, result.returncode, result.stdout, result.stderr)
        assert result.stdout == "TUPLE_CONVERSION_ROOTS_OK\n", (backend, result.stdout)
        assert result.stderr == "", (backend, result.stderr)
