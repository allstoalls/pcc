"""Hostile production-body models for traceback cache and raw ABI boundaries.

Native execution of the original pooled traceback fixture remains a separate
qualification gate; these models make relocation/reentry schedules repeatable.
"""
from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

import pytest

from test_foreign_address_leases import _functions
from pcc.runtime.py import py_abi_constants as abi

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "pcc/runtime/py/py_exc_traceback.py"


class Model:
    def __init__(self):
        self.memory = {}
        self.objects = {}
        self.roots = set()
        self.registrations = Counter()
        self.leases = Counter()
        self.next_address = 1000
        self.depth = 0
        self.mutex = False
        self.constructed = []
        self.destroyed = []
        self.strings = {}
        self.class_attributes = {}
        self.destroyed_strings = []
        self.error = None
        self.construct_hook = None
        self.fail_registration = False
        self.fail_allocation = False
        self.fail_module_allocation = False
        self.fail_module_store = False
        self.fail_lock = False
        self.moves = 0
        self.collections = 0
        self.ns = dict(
            C_POINTER_SIZE=abi.C_POINTER_SIZE, PY_FLAG_IMMORTAL=abi.PY_FLAG_IMMORTAL, _TB_VALUE=8,
            null=lambda: 0, ptr_is_null=lambda x: int(x == 0),
            ptr_eq=lambda x, y: int(x == y), ptr_add=lambda p, n: p + n,
            cstr=lambda s: s, global_addr=lambda s: s,
            load_i32=self.load, load_ptr=self.load, store_i32=self.store,
            store_ptr=self.store, pcc_gc_load_ptr=lambda owner, slot: self.load(slot),
            pcc_gc_store_root=self.root_store,
            pcc_py_gc_minor_graph_lock=self.graph_lock,
            pcc_py_gc_minor_graph_unlock=self.graph_unlock,
            pcc_gc_scheduler_root_register_handle=self.register,
            pcc_mutex_lock=self.lock, pcc_mutex_unlock=self.unlock,
            _tb_cache_mutex=lambda: 99,
            py_runtime_error_if_unset_abi=self.set_error,
            py_class_new=self.construct, py_str_new=self.string,
            py_class_setattr_raw=self.class_setattr, py_decref=self.decref,
            atomic_rmw_i32=self.atomic,
            pcc_gc_note_slot_write_barrier=lambda owner, slot, value: self.check(value),
            py_cleanup_one_root_preserving_exception=self.clear,
            pcc_gc_foreign_lease_acquire=self.acquire,
            py_cleanup_one_lease_preserving_exception=self.release,
            py_instance_new=self.instance, py_instance_setattr=self.setattr,
        )
        _functions(SOURCE, {
            '_tb_error', '_tb_adopt', '_tb_cache_class', '_tb_discard_class',
            '_tb_new_instance', '_tb_set_slot', '_tb_set_value',
        }, self.ns)

    def alloc(self):
        self.next_address += 100
        return self.next_address

    def root(self, value=0):
        slot = self.alloc()
        self.roots.add(slot)
        self.memory[slot] = value
        return slot

    def object(self, kind='class', immortal=None):
        # py_class_new supplies a mortal, collectable heap class. Only the
        # separately exported py_class_new_builtin marks a static type immortal.
        if immortal is None:
            immortal = kind == "None"
        value = self.alloc()
        self.objects[value] = (kind, len(self.constructed))
        self.memory[value + abi.PYOBJECTHEADER_REFCOUNT_OFFSET] = 1
        self.memory[value + abi.PYOBJECTHEADER_FLAGS_OFFSET] = abi.PY_FLAG_IMMORTAL if immortal else 0
        if kind == "class":
            self.memory[value + abi.PYOBJECTHEADER_TYPE_TAG_OFFSET] = abi.PY_TYPE_CLASS
            self.class_attributes[value] = {}
        elif kind == "str":
            self.memory[value + abi.PYOBJECTHEADER_TYPE_TAG_OFFSET] = abi.PY_TYPE_STR
        return value

    def check(self, value):
        if value:
            assert value in self.objects, 'stale pointer crossed relocation'

    def load(self, base, offset=0):
        return self.memory.get(base + offset if isinstance(base, int) else base, 0)

    def store(self, base, offset, value):
        self.memory[base + offset] = value

    def move(self):
        if self.depth:
            return
        # One collector (item 2 (d)): the collection point is reached and
        # moves nothing.
        self.collections += 1

    def graph_lock(self):
        self.move()
        self.depth += 1

    def graph_unlock(self):
        assert self.depth > 0
        self.depth -= 1

    def lock(self, mutex):
        self.move()
        assert not self.mutex, 'constructor reentered while cache lock held'
        if self.fail_lock:
            self.fail_lock = False
            return -1
        self.mutex = True
        return 0

    def unlock(self, mutex):
        assert self.mutex
        self.mutex = False
        return 0

    def register(self, slot):
        assert self.mutex
        assert self.load(slot) == 0, 'cache must register empty'
        if self.fail_registration:
            self.fail_registration = False
            return 0
        self.registrations[slot] += 1
        self.roots.add(slot)
        return 1

    def retain(self, value):
        self.check(value)
        if value and not (self.load(value, abi.PYOBJECTHEADER_FLAGS_OFFSET) & abi.PY_FLAG_IMMORTAL):
            count = self.load(value, abi.PYOBJECTHEADER_REFCOUNT_OFFSET)
            assert count > 0
            self.memory[value + abi.PYOBJECTHEADER_REFCOUNT_OFFSET] = count + 1

    def root_store(self, slot, value):
        self.check(value)
        assert slot in self.roots
        old = self.load(slot)
        if old == value:
            return
        # pcc_gc_store_root retains the incoming counted owner and publishes
        # it before releasing the displaced owner. Equal values are a no-op.
        self.retain(value)
        self.memory[slot] = value
        self.decref(old)

    def construct(self, name, bases, n_bases, fields, n_fields):
        assert not self.mutex and not self.depth
        assert bases == n_bases == fields == n_fields == 0
        self.move()
        if self.construct_hook:
            hook, self.construct_hook = self.construct_hook, None
            hook()
        if self.fail_allocation:
            self.fail_allocation = False
            return 0
        value = self.object(immortal=False)
        # py_class_new tracks the completed class before returning it. The
        # model needs only the public tracked/immortal bits, not collector
        # generation bookkeeping.
        self.memory[value + abi.PYOBJECTHEADER_FLAGS_OFFSET] |= abi.PY_FLAG_GC_TRACKED
        self.constructed.append(self.objects[value])
        return value

    def string(self, utf8, byte_len):
        # py_str_new returns one mortal owned reference with the production
        # string header, not an immortal sentinel or a borrowed Python value.
        self.move()
        payload = utf8.encode("utf-8")
        assert byte_len == len(payload)
        if self.fail_module_allocation:
            self.fail_module_allocation = False
            return 0
        value = self.object("str", immortal=False)
        self.strings[value] = payload
        self.memory[value + abi.PYSTROBJECT_BYTE_LEN_OFFSET] = byte_len
        self.memory[value + abi.PYSTROBJECT_CP_LEN_OFFSET] = -1
        self.memory[value + abi.PYSTROBJECT_HASH_OFFSET] = -1
        return value

    def class_setattr(self, cls, name, value):
        # The production py_class_setattr_raw exchanges an attribute in its
        # owned dictionary; the incoming value is borrowed, and the dict
        # retains it on success. This cache only writes its new __module__.
        self.move()
        self.check(cls)
        self.check(value)
        assert self.load(cls, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET) == abi.PY_TYPE_CLASS
        assert self.load(value, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET) == abi.PY_TYPE_STR
        assert cls in {self.load(root) for root in self.roots}
        assert name == "__module__" and self.strings[value] == b"builtins"
        assert self.load(value, abi.PYOBJECTHEADER_REFCOUNT_OFFSET) == 1
        if self.fail_module_store:
            self.fail_module_store = False
            return -1
        assert name not in self.class_attributes[cls]
        self.retain(value)
        self.class_attributes[cls][name] = value
        return 0

    def decref(self, value):
        self.move()
        if not value:
            return
        self.check(value)
        if self.load(value, abi.PYOBJECTHEADER_FLAGS_OFFSET) & abi.PY_FLAG_IMMORTAL:
            return
        count = self.load(value, abi.PYOBJECTHEADER_REFCOUNT_OFFSET)
        assert count > 0
        self.memory[value + abi.PYOBJECTHEADER_REFCOUNT_OFFSET] = count - 1
        if count > 1:
            return
        assert all(self.load(root) != value for root in self.roots)
        assert all(value not in attrs.values() for attrs in self.class_attributes.values())
        kind = self.objects.pop(value)
        if kind[0] == "str":
            self.destroyed_strings.append(self.strings.pop(value))
        else:
            self.destroyed.append(kind)
        for attr_value in self.class_attributes.pop(value, {}).values():
            self.decref(attr_value)

    def atomic(self, operation, value, offset, mask, order):
        assert operation == 'and' and self.depth > 0
        self.check(value)
        assert offset == abi.PYOBJECTHEADER_FLAGS_OFFSET and mask == ~abi.PY_FLAG_IMMORTAL
        self.memory[value + offset] &= mask

    def clear(self, slot):
        self.move()
        old = self.load(slot)
        self.check(old)
        self.memory[slot] = 0
        self.decref(old)

    def assert_cache_module(self, cached):
        cls = self.load(cached)
        assert self.load(cls, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET) == abi.PY_TYPE_CLASS
        flags = self.load(cls, abi.PYOBJECTHEADER_FLAGS_OFFSET)
        assert flags & abi.PY_FLAG_GC_TRACKED and not flags & abi.PY_FLAG_IMMORTAL
        assert self.load(cls, abi.PYOBJECTHEADER_REFCOUNT_OFFSET) == sum(self.load(slot) == cls for slot in self.roots)
        assert "__module__" in self.class_attributes[cls]
        value = self.class_attributes[cls]["__module__"]
        assert self.strings[value] == b"builtins"
        assert self.load(value, abi.PYSTROBJECT_BYTE_LEN_OFFSET) == 8
        assert self.load(value, abi.PYOBJECTHEADER_REFCOUNT_OFFSET) == 1
        assert self.load(value, abi.PYOBJECTHEADER_FLAGS_OFFSET) == 0
        assert set(self.strings) == {value}

    def set_error(self, helper, message):
        if self.error is None:
            self.error = message

    def acquire(self, slot):
        self.move()
        self.check(self.load(slot))
        self.leases[slot] += 1
        return 1

    def release(self, slot, token):
        assert token == 1 and self.leases[slot] > 0
        self.leases[slot] -= 1
        self.move()

    def instance(self, cls):
        self.move()
        self.check(cls)
        assert cls in {self.load(slot) for slot in self.roots}
        return self.object('instance', immortal=False)

    def setattr(self, obj, name, value):
        self.move()
        self.check(obj)
        self.check(value)
        rooted = {self.load(slot) for slot in self.roots}
        assert obj in rooted and value in rooted
        return 0

    def cache(self, cache, registered, destination, candidate):
        return self.ns['_tb_cache_class'](cache, registered, 'traceback', destination, candidate)


def test_cache_survives_collection_and_registers_once():
    m = Model()
    destination, candidate = m.root(), m.root()
    assert m.cache(700, 800, destination, candidate) == 0
    winner = m.objects[m.load(destination)]
    assert m.load(m.load(700), abi.PYOBJECTHEADER_REFCOUNT_OFFSET) == 2
    m.clear(destination)
    assert m.load(m.load(700), abi.PYOBJECTHEADER_REFCOUNT_OFFSET) == 1
    m.move()
    assert m.cache(700, 800, destination, candidate) == 0
    assert m.objects[m.load(destination)] == winner
    assert m.load(destination) == m.load(700)
    assert m.registrations == {700: 1}
    assert len(m.constructed) == 1 and not m.destroyed
    m.assert_cache_module(700)
    assert not m.destroyed_strings
    assert not m.mutex and m.depth == 0 and m.collections > 0 and m.moves == 0


def test_reentrant_constructor_publishes_once_and_retires_loser():
    m = Model()
    outer, candidate = m.root(), m.root()
    nested, nested_candidate = m.root(), m.root()
    m.construct_hook = lambda: m.cache(700, 800, nested, nested_candidate)
    assert m.cache(700, 800, outer, candidate) == 0
    assert m.load(outer) == m.load(nested) == m.load(700)
    assert m.registrations == {700: 1}
    assert len(m.constructed) == 2 and len(m.destroyed) == 1
    m.assert_cache_module(700)
    assert m.destroyed_strings == [b"builtins"]
    assert m.load(m.load(700), abi.PYOBJECTHEADER_REFCOUNT_OFFSET) == 3
    m.clear(outer)
    m.clear(nested)
    assert m.load(m.load(700), abi.PYOBJECTHEADER_REFCOUNT_OFFSET) == 1
    m.assert_cache_module(700)
    assert not m.load(candidate) and not m.load(nested_candidate)
    assert not m.mutex and m.depth == 0


@pytest.mark.parametrize('failure', ['fail_registration', 'fail_allocation', 'fail_lock'])
def test_cache_failure_allows_retry(failure):
    m = Model()
    destination, candidate = m.root(), m.root()
    setattr(m, failure, True)
    assert m.cache(700, 800, destination, candidate) == -1
    assert not m.mutex and m.depth == 0 and m.error
    m.error = None
    assert m.cache(700, 800, destination, candidate) == 0
    assert m.load(destination) == m.load(700)
    assert m.registrations == {700: 1}
    m.assert_cache_module(700)


@pytest.mark.parametrize("failure", ["fail_module_allocation", "fail_module_store"])
def test_module_initialization_failure_does_not_publish(failure):
    # Exercise the actual public wrapper, including the caller's cleanup of
    # a private candidate if module construction failed. Its heap class is
    # mortal, so that final owner drop must dispose it, not abandon a shell.
    m = Model()
    setattr(m, failure, True)
    constants = {node.targets[0].id: ast.literal_eval(node.value)
                 for node in ast.parse(SOURCE.read_text()).body
                 if isinstance(node, ast.Assign) and len(node.targets) == 1
                 and isinstance(node.targets[0], ast.Name)
                 and node.targets[0].id in ("_TB_SLOT_COUNT", "_TB_CLASS", "_TB_FRAME_CLASS", "_TB_VALUE")}
    count = constants["_TB_SLOT_COUNT"]
    frames = []
    globals_ = {"py_traceback_class_cache": 700, "pcc_traceback_cache_registered": 800,
                "pcc_traceback_owned_map": 900}

    def stack_alloc(size):
        assert size == count * abi.C_POINTER_SIZE
        return m.alloc()

    def memset(base, value, size):
        assert value == 0 and size == count * abi.C_POINTER_SIZE
        for index in range(count):
            m.store(base, index * abi.C_POINTER_SIZE, 0)

    def enter(layout, base):
        assert layout == globals_["pcc_traceback_owned_map"]
        frames.append(base)
        m.roots.update(base + index * abi.C_POINTER_SIZE for index in range(count))

    def leave(base):
        assert frames.pop() == base
        for index in range(count):
            slot = base + index * abi.C_POINTER_SIZE
            assert m.load(slot) == 0  # no candidate survives this failed call
            m.roots.remove(slot)

    def take(slot):
        value = m.load(slot)
        m.store(slot, 0, 0)
        return value

    m.ns.update(constants, global_addr=lambda name: globals_[name], stack_alloc=stack_alloc,
                memset=memset, pcc_gc_frame_enter=enter, pcc_gc_frame_leave=leave,
                pcc_gc_take_slot=take)
    _functions(SOURCE, {"py_traceback_object_type"}, m.ns)
    assert m.ns["py_traceback_object_type"](0) == 0
    assert not m.load(700) and m.registrations == {700: 1}
    assert m.error and not m.mutex and m.depth == 0 and not frames
    assert m.roots == {700} and not m.objects and not m.class_attributes and not m.strings
    assert len(m.constructed) == len(m.destroyed) == 1
    assert m.destroyed_strings == ([b"builtins"] if failure == "fail_module_store" else [])


@pytest.mark.parametrize("missing", ["attribute", "release"])
def test_cache_ownership_model_rejects_omitted_module_step(tmp_path, missing):
    # Deliberately alter the production body, not the mock API semantics.
    original = SOURCE.read_text()
    if missing == "attribute":
        before = ' or py_class_setattr_raw(load_ptr(candidate, 0), cstr("__module__"), module) != 0'
        after = ''
    else:
        before = '    py_decref(module)\n    if pcc_mutex_lock(mutex) != 0:'
        after = '    if pcc_mutex_lock(mutex) != 0:'
    assert original.count(before) == 1
    changed = tmp_path / SOURCE.name
    changed.write_text(original.replace(before, after))
    m = Model()
    _functions(changed, {"_tb_cache_class"}, m.ns)
    destination, candidate = m.root(), m.root()
    assert m.cache(700, 800, destination, candidate) == 0
    with pytest.raises(AssertionError):
        m.assert_cache_module(700)


def test_instance_constructor_keeps_rooted_class_and_roots_new_result():
    m = Model()
    slots = 20000
    m.roots.update({slots, slots + 8})
    m.memory[slots] = m.object()
    assert m.ns['_tb_new_instance'](slots, 0, 1) == 0
    m.check(m.load(slots + 8))
    assert not any(m.leases.values())


def test_attribute_store_uses_both_rooted_operands():
    m = Model()
    slots = 20000
    m.roots.update({slots, slots + 8})
    m.memory[slots] = m.object('instance', immortal=False)
    m.memory[slots + 8] = m.object('value', immortal=False)
    assert m.ns['_tb_set_slot'](slots, 0, 'field', 1) == 0
    assert not any(m.leases.values())


def test_no_implicit_poll_build_parity_and_early_borrowed_publication():
    build = (ROOT / 'pcc/frontends/python/runtime_object_step.py').read_text()
    make = (ROOT / 'pcc/runtime/Makefile').read_text()
    assert '"py_cleanup_runtime", "py_exc_traceback"' in build
    rule = make.split('$(OBJDIR_PY)/py_exc_traceback.o:', 1)[1].split('\n\n', 1)[0]
    assert 'PCC_IMPLICIT_THREAD_SAFEPOINTS=0' in rule
    tree = ast.parse(SOURCE.read_text())
    body = next(n.body for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'py_exc_traceback_object')
    calls = [n.value for n in body if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)]
    assert calls[0].func.id == 'store_ptr'
    assert calls[1].func.id == 'pcc_gc_frame_enter'


@pytest.mark.parametrize("failed", [False, True])
def test_prepend_frame_preserves_pending_ownership_across_cleanup(failed):
    model = Model()
    pending = [model.object("exception")]
    original = pending[0]
    error = model.object("failure")
    frame = model.object("frame")
    entered = []
    released = []
    contexts = []

    def swap(slot):
        assert len(entered) == 2
        old = model.load(slot)
        model.store(slot, 0, pending[0])
        pending[0] = old

    def prepend(slots, borrowed):
        assert not pending[0]
        assert entered == [borrowed, slots]
        assert model.load(borrowed) == frame and model.load(slots) == original
        model.store(slots, 48, frame)
        if failed:
            pending[0] = error
            return -1
        return 0

    def cleanup(slot):
        assert pending[0] == (error if failed else original)
        if model.load(slot):
            released.append(model.load(slot))
            model.store(slot, 0, 0)

    def leave(slot):
        assert entered.pop() == slot

    model.ns.update(
        _TB_SLOT_COUNT=9, _TB_FRAME_CLASS=2, stack_alloc=lambda size: model.alloc(),
        memset=lambda *args: None,
        pcc_gc_frame_enter=lambda layout, base: entered.append(base),
        pcc_gc_frame_leave=leave, py_tls_exc_swap_slot=swap,
        _tb_prepend_frame_body=prepend, py_err_occurred=lambda: bool(pending[0]),
        py_cleanup_one_root_preserving_exception=cleanup,
        py_runtime_error_if_unset_abi=lambda *args: None if pending[0] else pytest.fail("lost error"),
        py_exc_set_implicit_context_slots=lambda exc, old: contexts.append((model.load(exc), model.load(old))),
    )
    _functions(SOURCE, {"py_exc_prepend_frame"}, model.ns)
    assert model.ns["py_exc_prepend_frame"](frame) == (-1 if failed else 0)
    assert not entered and pending == [error if failed else original]
    assert released == ([original, frame] if failed else [frame])
    assert contexts == ([(error, original)] if failed else [])


def test_publication_lock_failure_retires_unpublished_candidate():
    m = Model()
    destination, candidate = m.root(), m.root()
    m.construct_hook = lambda: setattr(m, 'fail_lock', True)
    assert m.cache(700, 800, destination, candidate) == -1
    assert not m.load(700) and not m.load(candidate)
    assert len(m.destroyed) == 1
    assert not m.strings and m.destroyed_strings == [b"builtins"]
    assert not m.mutex and m.depth == 0
    assert m.cache(700, 800, destination, candidate) == 0
    m.assert_cache_module(700)


def test_emitted_ir_preserves_slot_and_no_poll_boundaries(tmp_path, monkeypatch):
    import re
    from pcc.frontends.python.owned_runtime_build import _compile_runtime_module

    monkeypatch.setenv('PCC_WITH_THREADS', '1')
    monkeypatch.setenv('PCC_PY_FRONTEND_IR_CACHE', '0')
    output = tmp_path / 'traceback.ll'
    _compile_runtime_module('py_exc_traceback', str(SOURCE), str(output), 'x86_64-unknown-linux-gnu')
    ir = output.read_text()

    def body(symbol):
        match = re.search(r'^define[^\n]*@' + symbol + r'\([^\n]*\)[^\n]*\{\n(.*?)^}', ir, re.M | re.S)
        assert match, symbol
        return match.group(1)

    entry = body('py_exc_traceback_object')
    assert entry.index('store ptr %exc') < entry.index('call ')
    assert '@pcc_gc_root_move(' in entry
    prepend = body('py_exc_prepend_frame')
    assert prepend.index('store ptr %frame') < prepend.index('call ')
    assert prepend.index('@pcc_gc_frame_enter(') < prepend.index('@py_tls_exc_swap_slot(')
    assert '@py_exc_set_implicit_context_slots(' in prepend
    assert '@pcc_thread_safepoint(' not in ir.replace('declare external void @pcc_thread_safepoint()', '')
    cache = body('user_py_exc_traceback__tb_cache_class')
    assert '@pcc_gc_scheduler_root_register_handle(' in cache
    allocation = re.search(r'(%[\w.]+) = call ptr[^\n]*@py_class_new\([^\n]*\)\n([^\n]+)', cache)
    assert allocation and 'store ptr ' + allocation.group(1) in allocation.group(2)
    constructor = body('user_py_exc_traceback__tb_new_instance')
    # The class stays owned by its registered slot: the one collector takes
    # no lease around the allocation, and the NEW instance is published at once.
    assert '@pcc_gc_foreign_lease_acquire(' not in constructor
    assert '@py_cleanup_one_lease_preserving_exception(' not in constructor
    instance = re.search(r'(%[\w.]+) = call ptr[^\n]*@py_instance_new\([^\n]*\)\n([^\n]+)', constructor)
    assert instance and 'store ptr ' + instance.group(1) in instance.group(2)
    disposal = body('user_py_exc_traceback__tb_discard_class')
    locked = disposal.index('@pcc_py_gc_minor_graph_lock(')
    cleared = disposal.index('atomicrmw and')
    reads = disposal[locked:cleared]
    pointer = re.search(r'(%[\w.]+) = (?:load ptr, ptr [^\n]+|call ptr[^\n]*@pcc_gc_load_ptr\([^\n]*%candidate\))', reads)
    assert pointer and re.search(r'getelementptr i8, ptr ' + re.escape(pointer[1]) + r', i64 12', reads)
    assert disposal.index('atomicrmw and') < disposal.index('@pcc_py_gc_minor_graph_unlock(')
    assert disposal.index('@pcc_py_gc_minor_graph_unlock(') < disposal.index('@py_cleanup_one_root_preserving_exception(')


@pytest.mark.integration
def test_native_traceback_cache_owns_module_attribute(tmp_path, pcc_runtime_archive):
    # Exercise the same production cache entry as the model. Inspect the
    # actual namespace dict rather than type.__module__'s builtin fallback.
    import os
    import subprocess
    from tests.owned_runtime_c_fixture import link_c_harness_bounded

    source = tmp_path / "traceback-cache.c"
    binary = tmp_path / "traceback-cache"
    source.write_text(r'''
#include "py_runtime.h"
#include <stdint.h>
extern PyObject *py_traceback_object_type(int64_t);
extern PyObject *py_class_attrs_dict(PyObject *, int64_t);

static int valid_module(PyObject *value) {
    if (!value) return 0;
    pcc_thread_no_park_enter();
    PyObjectHeader *header = (PyObjectHeader *)value;
    int ok = header->type_tag == PY_TYPE_STR && header->refcount == 2 &&
             !(header->flags & PCC_TEST_IMMORTAL_MASK) && py_str_byte_len(value) == 8;
    if (ok) {
        const char *bytes = py_str_utf8(value);
        const char *expected = "builtins";
        if (!bytes) ok = 0;
        else for (int i = 0; i < 8; i++) if (bytes[i] != expected[i]) ok = 0;
    }
    pcc_thread_no_park_exit();
    return ok;
}

static int valid_class(PyObject *value) {
    if (!value) return 0;
    pcc_thread_no_park_enter();
    PyObjectHeader *header = (PyObjectHeader *)value;
    int ok = header->type_tag == PY_TYPE_CLASS && header->refcount == 2 &&
             (header->flags & PCC_TEST_TRACKED_MASK) && !(header->flags & PCC_TEST_IMMORTAL_MASK);
    pcc_thread_no_park_exit();
    return ok;
}

static int check(int64_t frame) {
    PyObject *roots[3] = {0,0,0};
    void *handles[3];
    for (int i = 0; i < 3; i++) {
        handles[i] = pcc_gc_scheduler_root_register_handle(&roots[i]);
        if (!handles[i]) return 1;
    }
    int64_t before = pcc_gc_scheduler_root_count();
    roots[0] = py_traceback_object_type(frame);
    if (!valid_class(roots[0]) || pcc_gc_scheduler_root_count() != before + 1) return 2;
    roots[1] = py_str_new("__module__", 10);
    if (!roots[1]) return 3;
    PyObject *attrs = py_class_attrs_dict(roots[0], 0);
    if (!attrs) return 4;
    roots[2] = py_dict_get(attrs, roots[1]);
    if (!valid_module(roots[2])) return 5;
    uintptr_t cls = (uintptr_t)roots[0], value = (uintptr_t)roots[2];
    pcc_gc_store_root(&roots[2], 0);
    pcc_gc_store_root(&roots[0], 0);
    py_gc_collect();
    roots[0] = py_traceback_object_type(frame);
    if ((uintptr_t)roots[0] != cls || !valid_class(roots[0]) ||
        pcc_gc_scheduler_root_count() != before + 1) return 6;
    attrs = py_class_attrs_dict(roots[0], 0);
    if (!attrs) return 7;
    roots[2] = py_dict_get(attrs, roots[1]);
    if ((uintptr_t)roots[2] != value || !valid_module(roots[2])) return 8;
    for (int i = 0; i < 3; i++) {
        pcc_gc_store_root(&roots[i], 0);
        pcc_gc_scheduler_root_unregister_handle(handles[i]);
    }
    /* Remove three local handles; the cache retains exactly its own. */
    return pcc_gc_scheduler_root_count() == before + 1 - 3 ? 0 : 9;
}

int main(void) {
    py_gc_init();
    int status = check(0); if (status) return 50 + status;
    status = check(1); if (status) return 70 + status;
    return 42;
}
'''.replace('PCC_TEST_IMMORTAL_MASK', str(abi.PY_FLAG_IMMORTAL))
       .replace('PCC_TEST_TRACKED_MASK', str(abi.PY_FLAG_GC_TRACKED)))
    linked = link_c_harness_bounded(source, binary, runtime_archive=pcc_runtime_archive)
    assert linked.returncode == 0, (linked.stdout, linked.stderr)
    result = subprocess.run([str(binary)], env=dict(os.environ, PATH=""), capture_output=True, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (42, b"", b"")
