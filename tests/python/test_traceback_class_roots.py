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
        self.error = None
        self.construct_hook = None
        self.fail_registration = False
        self.fail_allocation = False
        self.fail_lock = False
        self.moves = 0
        self.collections = 0
        self.ns = dict(
            C_POINTER_SIZE=abi.C_POINTER_SIZE, PY_FLAG_IMMORTAL=abi.PY_FLAG_IMMORTAL, _TB_VALUE=8,
            stack_alloc=lambda size: self.alloc(),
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
            pcc_class_new_cache_candidate=self.construct,
            pcc_class_publish_cache_candidate=self.publish_candidate,
            atomic_store_i64=lambda a,o,v,order:self.store(a,o,v),
            atomic_load_i64=lambda a,o,order:self.load(a,o),
            ptr_to_int=lambda x:x,int_to_ptr=lambda x:x,
            atomic_rmw_i32=self.atomic,
            py_cleanup_one_root_preserving_exception=self.clear,
            pcc_gc_foreign_lease_acquire=self.acquire,
            py_cleanup_one_lease_preserving_exception=self.release,
            py_instance_new=self.instance, py_instance_setattr=self.setattr,
        )
        _functions(SOURCE, {
            '_tb_error', '_tb_adopt', '_tb_cache_class',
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
        # py_class_new_builtin makes a static type, which is immortal.
        if immortal is None:
            immortal = kind in ("None", "class")
        value = self.alloc()
        self.objects[value] = (kind, len(self.constructed))
        self.memory[value + abi.PYOBJECTHEADER_REFCOUNT_OFFSET] = 1
        self.memory[value + abi.PYOBJECTHEADER_FLAGS_OFFSET] = abi.PY_FLAG_IMMORTAL if immortal else 0
        if kind == "class":
            self.memory[value + abi.PYOBJECTHEADER_TYPE_TAG_OFFSET] = abi.PY_TYPE_CLASS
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
        assert bases == n_bases == 0
        expected = {
            'frame': ('f_code', 'f_lineno', 'f_lasti', 'f_globals', 'f_locals', 'f_generator', 'f_back'),
            'traceback': ('tb_frame', 'tb_lineno', 'tb_lasti', '_pcc_source', '_pcc_carets', 'tb_next'),
        }
        assert tuple(self.load(fields, i * abi.C_POINTER_SIZE) for i in range(n_fields)) == expected[name]
        self.move()
        if self.construct_hook:
            hook, self.construct_hook = self.construct_hook, None
            hook()
        if self.fail_allocation:
            self.fail_allocation = False
            return 0
        value = self.object(immortal=False)
        self.constructed.append(self.objects[value])
        return value

    def publish_candidate(self, value):
        assert self.mutex and self.depth > 0
        self.check(value)
        assert not self.load(value, abi.PYOBJECTHEADER_FLAGS_OFFSET) & abi.PY_FLAG_IMMORTAL
        self.store(value, abi.PYOBJECTHEADER_FLAGS_OFFSET, abi.PY_FLAG_IMMORTAL)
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
        self.destroyed.append(self.objects.pop(value))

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

    def assert_cache_class(self, cached):
        cls = self.load(cached)
        assert self.load(cls, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET) == abi.PY_TYPE_CLASS
        assert self.load(cls, abi.PYOBJECTHEADER_FLAGS_OFFSET) & abi.PY_FLAG_IMMORTAL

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


def test_cached_frame_declares_its_own_fields_and_registers_clear():
    m = Model()
    installed = []
    m.ns.update(global_addr=lambda key: 700 if key == "py_frame_class_cache" else key,
                _frame_class_add_clear=lambda cls: installed.append(cls) or 0)
    destination, candidate = m.root(), m.root()
    assert m.ns['_tb_cache_class'](700, 800, 'frame', destination, candidate) == 0
    assert installed == [m.load(destination)] == [m.load(700)]
    assert not m.mutex and not m.depth


def test_cache_survives_collection_and_registers_once():
    m = Model()
    destination, candidate = m.root(), m.root()
    assert m.cache(700, 800, destination, candidate) == 0
    winner = m.objects[m.load(destination)]
    m.clear(destination)
    m.move()
    assert m.cache(700, 800, destination, candidate) == 0
    assert m.objects[m.load(destination)] == winner
    assert m.load(destination) == m.load(700)
    assert m.registrations == {700: 1}
    assert len(m.constructed) == 1 and not m.destroyed
    m.assert_cache_class(700)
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
    m.assert_cache_class(700)
    m.clear(outer)
    m.clear(nested)
    m.assert_cache_class(700)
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
    m.assert_cache_class(700)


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
    assert not m.mutex and m.depth == 0
    assert m.cache(700, 800, destination, candidate) == 0
    m.assert_cache_class(700)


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
    allocation = re.search(r'(%[\w.]+) = call ptr[^\n]*@pcc_class_new_cache_candidate\([^\n]*\)\n([^\n]+)', cache)
    assert allocation and 'store ptr ' + allocation.group(1) in allocation.group(2)
    constructor = body('user_py_exc_traceback__tb_new_instance')
    # The class stays owned by its registered slot: the one collector takes
    # no lease around the allocation, and the NEW instance is published at once.
    assert '@pcc_gc_foreign_lease_acquire(' not in constructor
    assert '@py_cleanup_one_lease_preserving_exception(' not in constructor
    instance = re.search(r'(%[\w.]+) = call ptr[^\n]*@py_instance_new\([^\n]*\)\n([^\n]+)', constructor)
    assert instance and 'store ptr ' + instance.group(1) in instance.group(2)
    # Losers are never immortal in the first place. The public cache
    # publication invokes the private candidate gate, uses a release store
    # and returns the graph lease before disposing the losing root.
    assert '@pcc_class_publish_cache_candidate(' in cache
    assert 'store atomic i64' in cache and 'release' in cache
    assert 'atomicrmw and' not in cache
    assert '@pcc_py_gc_minor_graph_unlock(' in cache
    assert '@py_cleanup_one_root_preserving_exception(' in cache


@pytest.mark.integration
def test_native_traceback_cache_is_one_static_type(tmp_path, pcc_runtime_archive):
    # Exercise the same production cache entry as the model.
    import os
    import subprocess
    from tests.owned_runtime_c_fixture import link_c_harness_bounded

    source = tmp_path / "traceback-cache.c"
    binary = tmp_path / "traceback-cache"
    source.write_text(r'''
#include "py_runtime.h"
#include <stdint.h>
extern PyObject *py_traceback_object_type(int64_t);

static int valid_module(PyObject *value) {
    if (!value) return 0;
    pcc_thread_no_park_enter();
    PyObjectHeader *header = (PyObjectHeader *)value;
    int ok = header->type_tag == PY_TYPE_STR && py_str_byte_len(value) == 8;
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
    int ok = header->type_tag == PY_TYPE_CLASS && (header->flags & PCC_TEST_IMMORTAL_MASK);
    pcc_thread_no_park_exit();
    return ok;
}

static int check(int64_t frame) {
    PyObject *roots[2] = {0,0};
    void *handles[2];
    for (int i = 0; i < 2; i++) {
        handles[i] = pcc_gc_scheduler_root_register_handle(&roots[i]);
        if (!handles[i]) return 1;
    }
    int64_t before = pcc_gc_scheduler_root_count();
    roots[0] = py_traceback_object_type(frame);
    if (!valid_class(roots[0]) || pcc_gc_scheduler_root_count() != before + 1) return 2;
    roots[1] = py_obj_getattr(roots[0], "__module__");
    if (!valid_module(roots[1])) return 3;
    uintptr_t cls = (uintptr_t)roots[0];
    pcc_gc_store_root(&roots[1], 0);
    pcc_gc_store_root(&roots[0], 0);
    py_gc_collect();
    /* The first collection may register roots of its own. */
    int64_t settled = pcc_gc_scheduler_root_count();
    roots[0] = py_traceback_object_type(frame);
    if ((uintptr_t)roots[0] != cls) return 4;
    if (!valid_class(roots[0])) return 5;
    if (pcc_gc_scheduler_root_count() != settled) return 6;
    for (int i = 0; i < 2; i++) {
        pcc_gc_store_root(&roots[i], 0);
        pcc_gc_scheduler_root_unregister_handle(handles[i]);
    }
    /* Remove two local handles; the cache retains exactly its own. */
    return pcc_gc_scheduler_root_count() == settled - 2 ? 0 : 7;
}

int main(void) {
    py_gc_init();
    int status = check(0); if (status) return 50 + status;
    status = check(1); if (status) return 70 + status;
    return 42;
}
'''.replace('PCC_TEST_IMMORTAL_MASK', str(abi.PY_FLAG_IMMORTAL)))
    linked = link_c_harness_bounded(source, binary, runtime_archive=pcc_runtime_archive)
    assert linked.returncode == 0, (linked.stdout, linked.stderr)
    result = subprocess.run([str(binary)], env=dict(os.environ, PATH=""), capture_output=True, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (42, b"", b"")
