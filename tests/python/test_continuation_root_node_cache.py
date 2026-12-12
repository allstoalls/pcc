"""Continuation root nodes are reused per thread without the list word.

``py_obj_call_slots`` and ``py_obj_special_call_slots`` register a
continuation root node for their scratch slots on every call. Each
registration allocated and zeroed a node and took the process-wide list word
to link it; each unregistration took the word again to unlink and free it.
With eight threads constructing objects, waiting for that word was about a
quarter of all samples (``pcc_gc_continuation_root_list_acquire``).

A thread whose exit unregisters it (``pcc_thread_start``) now keeps up to 64
unregistered nodes linked, emptied, and reuses one whose capacity fits the
next registration, as scheduler roots already do. Every walker skips an empty
node: the collector walks the list with the world stopped and skips a null
frame map, introspection counts no slot for it, and an unregistration by
slots never matches its null slots. At exit the thread unlinks and frees its
cached nodes. Only container mode, where writers hold the list word alone,
caches; outside it writers keep the graph-lock protocol.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from tests.python.runtime_body_model import load_functions


RUNTIME = Path(__file__).resolve().parents[2] / "pcc" / "runtime" / "py"
SPIN = "pcc_py_gc_continuation_root_spin"
HEAD = "pcc_gc_continuation_root_head"
CACHE = "pcc_gc_continuation_root_tls_cache"
CACHE_COUNT = "pcc_gc_continuation_root_tls_cache_count"
# PccGcContinuationRootNode words (freestanding_gc_root_registry.py).
FRAME_MAP, SLOTS, NEXT, ROOT_COUNT, CAPACITY, PREV, CACHE_NEXT = 0, 8, 16, 24, 36, 48, 56


class ContinuationState:
    def __init__(self, exit_unregisters=1, container_mode=1):
        self.memory = {}
        self.address = 4096
        self.graph_depth = 0
        self.graph_entries = 0
        self.list_entries = 0
        self.allocations = []
        self.freed = []
        self.store("pcc_gc_list_container_mode", 0, container_mode)
        ns = {
            "i64": int, "c_ptr": int,
            "global_addr": lambda name: name,
            "global_load_ptr": lambda name: self.read(name, 0),
            "global_store_ptr": lambda name, value: self.store(name, 0, value),
            "load_i32": self.read, "load_i64": self.read, "load_ptr": self.read,
            "store_i32": self.store, "store_i64": self.store, "store_ptr": self.store,
            "atomic_load_i32": lambda base, offset, order: self.read(base, offset),
            "atomic_load_i64": lambda base, offset, order: self.read(base, offset),
            "atomic_store_i32": lambda base, offset, value, order: self.store(base, offset, value),
            "atomic_cas_i32": self.cas, "atomic_cas_i64": self.cas,
            "null": lambda: 0, "ptr_is_null": lambda ptr: int(ptr == 0),
            "ptr_eq": lambda left, right: int(left == right),
            "ptr_add": lambda base, offset: base + offset,
            "malloc": self.malloc, "free": self.free, "memset": self.memset,
            "gc_backend_current": lambda: 0,
            "pcc_py_gc_minor_graph_lock": self.graph_lock,
            "pcc_py_gc_minor_graph_unlock": self.graph_unlock,
            "pcc_thread_exit_unregisters": lambda: exit_unregisters,
        }
        self.ns = ns
        load_functions(RUNTIME / "freestanding_gc_root_registry.py", {
            "pcc_gc_register_continuation_root_node",
            "pcc_gc_unregister_continuation_root_node",
            "pcc_gc_unregister_continuation_root",
            "pcc_gc_continuation_root_tls_cache_drain",
            "_continuation_root_spin_acquire", "_continuation_root_spin_release",
        }, ns)
        ns["pcc_gc_continuation_root_list_acquire"] = ns["_continuation_root_spin_acquire"]
        ns["pcc_gc_continuation_root_list_release"] = ns["_continuation_root_spin_release"]
        load_functions(RUNTIME / "freestanding_gc_root_introspection.py",
                       {"pcc_gc_continuation_root_slot_count"}, ns)

    def read(self, base, offset):
        return self.memory.get((base, offset), 0)

    def store(self, base, offset, value):
        self.memory[base, offset] = value

    def cas(self, base, offset, expected, desired, success, failure):
        actual = self.read(base, offset)
        if actual == expected:
            if base == SPIN and desired == 1:
                self.list_entries += 1
            self.store(base, offset, desired)
        return actual

    def malloc(self, size):
        assert self.read(SPIN, 0) == 0, "allocation must not hold the list word"
        result = self.address
        self.address += max(size, 256)
        self.allocations.append((result, size))
        return result

    def free(self, pointer):
        assert self.read(SPIN, 0) == 0, "deallocation must not hold the list word"
        assert all(node != pointer for node in self.linked()), "freed a linked node"
        self.freed.append(pointer)

    def memset(self, base, value, size):
        assert value == 0
        for offset in range(0, size, 4):
            self.memory.pop((base, offset), None)

    def graph_lock(self):
        self.graph_depth += 1
        self.graph_entries += 1

    def graph_unlock(self):
        assert self.graph_depth > 0
        self.graph_depth -= 1

    def frame_map(self, count):
        """A borrowed frame map of ``count`` slots (negative count word)."""
        address = self.address
        self.address += 256
        self.store(address, 0, -count)
        return address

    def register(self, frame_map, slots):
        return self.ns["pcc_gc_register_continuation_root_node"](frame_map, slots)

    def unregister(self, node):
        self.ns["pcc_gc_unregister_continuation_root_node"](node)

    def slot_count(self):
        return self.ns["pcc_gc_continuation_root_slot_count"]()

    def linked(self):
        result = []
        previous = 0
        node = self.read(HEAD, 0)
        while node:
            assert node not in result, "cycle or duplicate node in the list"
            assert self.read(node, PREV) == previous
            result.append(node)
            previous, node = node, self.read(node, NEXT)
        return result

    def empty(self, node):
        return (self.read(node, FRAME_MAP), self.read(node, SLOTS), self.read(node, ROOT_COUNT)) == (0, 0, 0)


def test_started_thread_reuses_an_emptied_node_without_the_list_word():
    state = ContinuationState()
    two = state.frame_map(2)
    first = state.register(two, 0x20000)
    assert state.linked() == [first] and state.slot_count() == 2
    entries, graph, allocations = state.list_entries, state.graph_entries, len(state.allocations)
    state.unregister(first)
    # Still linked, emptied: every walker skips it.
    assert state.linked() == [first] and state.empty(first)
    assert state.read(CACHE, 0) == first and state.read(CACHE_COUNT, 0) == 1
    again = state.register(two, 0x20100)
    assert again == first
    assert (state.read(again, FRAME_MAP), state.read(again, SLOTS), state.read(again, ROOT_COUNT)) == (
        two, 0x20100, 2)
    assert state.read(again, 32) == 1  # borrowed map
    assert state.read(CACHE, 0) == 0 and state.read(CACHE_COUNT, 0) == 0
    # Neither change took the list word, the graph lock or the allocator.
    assert state.list_entries == entries and len(state.allocations) == allocations
    assert state.graph_entries == graph and state.freed == []
    state.unregister(again)
    assert state.slot_count() == 0 and state.linked() == [first]


def test_cached_node_serves_only_registrations_it_fits():
    state = ContinuationState()
    two, three = state.frame_map(2), state.frame_map(3)
    small = state.register(two, 0x20000)
    state.unregister(small)
    larger = state.register(three, 0x20000)
    assert larger != small and state.read(larger, CAPACITY) == 3
    assert state.read(CACHE, 0) == small
    state.unregister(larger)
    assert state.read(CACHE, 0) == larger and state.read(CACHE_COUNT, 0) == 2
    # A cached node larger than the map serves it; its capacity stays.
    reused = state.register(two, 0x20200)
    assert reused == larger and state.read(reused, ROOT_COUNT) == 2
    assert state.read(reused, CAPACITY) == 3
    assert state.slot_count() == 2
    state.unregister(reused)
    assert state.slot_count() == 0 and len(state.linked()) == 2


def test_started_thread_cache_holds_at_most_64_nodes_and_drains_at_exit():
    state = ContinuationState()
    two = state.frame_map(2)
    nodes = [state.register(two, 0x20000 + 16 * index) for index in range(65)]
    for node in nodes:
        state.unregister(node)
    assert state.read(CACHE_COUNT, 0) == 64
    # The 65th was unlinked and freed as before.
    assert state.freed == [nodes[-1]] and len(state.linked()) == 64
    assert all(state.empty(node) for node in state.linked())
    state.ns["pcc_gc_continuation_root_tls_cache_drain"]()
    assert state.linked() == [] and state.read(HEAD, 0) == 0
    assert state.read(CACHE, 0) == 0 and state.read(CACHE_COUNT, 0) == 0
    assert sorted(state.freed) == sorted(nodes)


def test_unregistration_by_slots_skips_cached_nodes():
    state = ContinuationState()
    two = state.frame_map(2)
    cached = state.register(two, 0x20000)
    state.unregister(cached)
    live = state.register(state.frame_map(3), 0x30000)
    state.ns["pcc_gc_unregister_continuation_root"](0x30000)
    assert state.linked() == [cached] and state.freed == [live]
    state.ns["pcc_gc_unregister_continuation_root"](0)
    assert state.linked() == [cached]


@pytest.mark.parametrize("exit_unregisters,container_mode", [(0, 1), (1, 0)])
def test_other_threads_and_modes_unlink_and_free(exit_unregisters, container_mode):
    # A thread whose exit does not unregister it (the main thread, an
    # admitted foreign thread) has no drain; outside container mode the
    # writers keep the graph lock around the list word.
    state = ContinuationState(exit_unregisters, container_mode)
    two = state.frame_map(2)
    node = state.register(two, 0x20000)
    state.unregister(node)
    assert state.linked() == [] and state.freed == [node]
    assert state.read(CACHE, 0) == 0 and state.read(CACHE_COUNT, 0) == 0
    assert state.list_entries == 2
    assert state.graph_entries == (2 if container_mode == 0 else 0)
    again = state.register(two, 0x20000)
    assert again != node


NATIVE_SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern int64_t pcc_thread_start(void **, void *(*)(void *), void *);
extern int64_t pcc_thread_join(void *, void **);
extern void *pcc_gc_register_continuation_root_node(void *, void *);
extern void pcc_gc_unregister_continuation_root_node(void *);
extern int64_t pcc_gc_continuation_root_slot_count(void);
extern int64_t pcc_gc_continuation_root_writers_need_graph(void);
extern void pcc_gc_continuation_root_list_acquire(void);
extern void pcc_gc_continuation_root_list_release(void);
extern void *pcc_gc_continuation_root_head;
extern void pcc_gc_fix_backend(void);

/* PccGcContinuationRootNode words (freestanding_gc_root_registry.py). */
enum { NODE_FRAME_MAP = 0, NODE_SLOTS = 8, NODE_NEXT = 16, NODE_ROOT_COUNT = 24 };
enum { THREADS = 4, ROUNDS = 4000, STOPS = 200, NESTED = 70, CACHE_LIMIT = 64 };

static int64_t failure, workers_done;
static int32_t two_map[1] = {-2};
static int32_t three_map[1] = {-3};
static void *nested_nodes[NESTED];

static void fail(int64_t code) {
    int64_t none = 0;
    __atomic_compare_exchange_n(&failure, &none, code, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
}
static void *word(void *node, int offset) { return *(void **)((char *)node + offset); }
static int64_t root_count(void *node) { return *(int64_t *)((char *)node + NODE_ROOT_COUNT); }
static int empty(void *node) {
    return !word(node, NODE_FRAME_MAP) && !word(node, NODE_SLOTS) && root_count(node) == 0;
}
static int whole(void *node) {
    return word(node, NODE_FRAME_MAP) && word(node, NODE_SLOTS) && root_count(node) > 0;
}
/* Whether node is linked; the caller holds the list word or a stop. */
static int linked_held(void *node) {
    for (void *cursor = pcc_gc_continuation_root_head; cursor; cursor = word(cursor, NODE_NEXT)) {
        if (cursor == node) return 1;
    }
    return 0;
}
static int linked(void *node) {
    pcc_gc_continuation_root_list_acquire();
    int found = linked_held(node);
    pcc_gc_continuation_root_list_release();
    return found;
}
static int64_t list_length(void) {
    int64_t length = 0;
    pcc_gc_continuation_root_list_acquire();
    for (void *cursor = pcc_gc_continuation_root_head; cursor; cursor = word(cursor, NODE_NEXT)) length++;
    pcc_gc_continuation_root_list_release();
    return length;
}

static void *churn(void *raw) {
    (void)raw;
    PyObject *slots[3] = {0, 0, 0};
    void *first = pcc_gc_register_continuation_root_node(two_map, slots);
    if (!first) { fail(10); return 0; }
    pcc_gc_unregister_continuation_root_node(first);
    if (!linked(first) || !empty(first)) { fail(11); return 0; }
    void *again = pcc_gc_register_continuation_root_node(two_map, slots);
    if (again != first) { fail(12); return 0; }
    if (word(again, NODE_FRAME_MAP) != two_map || word(again, NODE_SLOTS) != slots
            || root_count(again) != 2) { fail(13); return 0; }
    pcc_gc_unregister_continuation_root_node(again);
    void *larger = pcc_gc_register_continuation_root_node(three_map, slots);
    if (!larger || larger == first || root_count(larger) != 3) { fail(14); return 0; }
    pcc_gc_unregister_continuation_root_node(larger);
    for (int round = 0; round < ROUNDS; round++) {
        void *node = pcc_gc_register_continuation_root_node(two_map, slots);
        if (!node || (node != first && node != larger)) { fail(15); return 0; }
        if (pcc_gc_continuation_root_slot_count() < 2) { fail(16); return 0; }
        pcc_gc_unregister_continuation_root_node(node);
        pcc_thread_safepoint();
    }
    __atomic_add_fetch(&workers_done, 1, __ATOMIC_ACQ_REL);
    return 0;
}

/* Inside each stop every node is whole (registered) or empty (cached). */
static void *stopper(void *raw) {
    (void)raw;
    for (int stop = 0; stop < STOPS && __atomic_load_n(&workers_done, __ATOMIC_ACQUIRE) < THREADS; stop++) {
        if (pcc_stop_the_world() != 0) { fail(20); return 0; }
        for (void *cursor = pcc_gc_continuation_root_head; cursor; cursor = word(cursor, NODE_NEXT)) {
            if (!whole(cursor) && !empty(cursor)) { fail(21); break; }
        }
        if (pcc_resume_world() != 0) { fail(22); return 0; }
        pcc_thread_safepoint();
    }
    return 0;
}

static void *bounded(void *raw) {
    (void)raw;
    PyObject *slots[NESTED][2];
    for (int i = 0; i < NESTED; i++) {
        slots[i][0] = slots[i][1] = 0;
        nested_nodes[i] = pcc_gc_register_continuation_root_node(two_map, slots[i]);
        if (!nested_nodes[i]) { fail(30); return 0; }
    }
    for (int i = 0; i < NESTED; i++) pcc_gc_unregister_continuation_root_node(nested_nodes[i]);
    /* The cache keeps 64; the rest were unlinked (and freed). */
    if (list_length() != CACHE_LIMIT) { fail(31); return 0; }
    for (int i = 0; i < CACHE_LIMIT; i++) {
        if (!linked(nested_nodes[i]) || !empty(nested_nodes[i])) { fail(32); return 0; }
    }
    if (pcc_gc_continuation_root_slot_count() != 0) { fail(33); return 0; }
    return 0;
}

int main(void) {
    if (pcc_threads_enabled() != 1) return 1;
    pcc_current_thread_id();
    /* The first managed allocation fixes the collector and its mode. */
    pcc_gc_fix_backend();
    if (pcc_gc_continuation_root_writers_need_graph() != 0) return 2;
    /* The main thread's exit does not unregister it: no cache. */
    PyObject *main_slots[2] = {0, 0};
    void *main_node = pcc_gc_register_continuation_root_node(two_map, main_slots);
    if (!main_node || !linked(main_node)) return 3;
    pcc_gc_unregister_continuation_root_node(main_node);
    if (list_length() != 0) return 4;
    void *handles[THREADS + 1];
    for (int i = 0; i < THREADS; i++) {
        if (pcc_thread_start(&handles[i], churn, 0) != 0) return 5;
    }
    if (pcc_thread_start(&handles[THREADS], stopper, 0) != 0) return 6;
    for (int i = 0; i <= THREADS; i++) {
        void *result = 0;
        if (pcc_thread_join(handles[i], &result) != 0 || result) return 7;
    }
    if (__atomic_load_n(&failure, __ATOMIC_ACQUIRE)) return (int)failure;
    /* Every exited thread unlinked its cached nodes. */
    if (list_length() != 0 || pcc_gc_continuation_root_slot_count() != 0) return 8;
    void *bound = 0;
    if (pcc_thread_start(&bound, bounded, 0) != 0) return 9;
    void *result = 0;
    if (pcc_thread_join(bound, &result) != 0 || result) return 40;
    if (__atomic_load_n(&failure, __ATOMIC_ACQUIRE)) return (int)failure;
    if (list_length() != 0) return 41;
    printf("CONTINUATION_CACHE_OK threads=%d rounds=%d\n", THREADS, ROUNDS);
    return 0;
}
'''


@pytest.mark.integration
def test_native_threads_reuse_drain_and_stop_consistently(tmp_path, threaded_pcc_runtime_archive):
    from tests.owned_c_execution import compile_owned_c_with_runtime
    from tests.python.process_timeout import run_process_group_timeout

    source = tmp_path / "continuation_cache.c"
    source.write_text(NATIVE_SOURCE)
    binary = tmp_path / "continuation_cache"
    compile_owned_c_with_runtime(source, binary, runtime_archive=threaded_pcc_runtime_archive)
    result = run_process_group_timeout(
        [str(binary)], timeout=60,
        env=dict(os.environ, PCC_THREADS="1", PCC_REFCOUNT_KIND="atomic"),
    )
    receipt = {
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
        "returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr,
    }
    (tmp_path / "continuation-cache.json").write_text(json.dumps(receipt, indent=2) + "\n")
    assert (result.returncode, result.stdout, result.stderr) == (
        0, "CONTINUATION_CACHE_OK threads=4 rounds=4000\n", "",
    )
