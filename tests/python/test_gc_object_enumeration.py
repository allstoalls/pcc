"""Enumerate live GC objects by header flag, without tracked lists.

pcc_allocator_object_cells_enumerate walks the allocator's object slabs and
pcc_gc_managed_pointer_index_enumerate the per-object registrations of large
objects. Together they are the collection-time source of tracked candidates
that replaces per-object list maintenance (design: GC0-3 flag-only tracking).
The probe creates small and large containers, tracks, untracks and frees
some, and checks that the walk reports exactly the objects whose header
carries the tracked flag, each once, on every collector.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess

import pytest

from tests.owned_c_execution import compile_owned_c_with_runtime


C_PROGRAM = r"""
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

extern void py_gc_track(PyObject *o);
extern void py_gc_untrack(PyObject *o);
extern int64_t pcc_allocator_object_cells_enumerate(PyObject **out, int64_t capacity, int64_t required_flags);
extern int64_t pcc_gc_managed_pointer_index_enumerate(PyObject **out, int64_t capacity, int64_t required_flags);
extern int64_t pcc_gc_managed_pointer_index_enumerate_slice(PyObject **out, int64_t capacity,
    int64_t required_flags, int64_t excluded_flags, int64_t *cursor, int64_t budget);

#define TRACKED 2

static int32_t flags_of(PyObject *o) { return *(int32_t *)((char *)o + 12); }

/* Count and fill without changing table storage while holding the stop and
 * the same table lock as the collector. Static storage avoids raw allocation
 * or hash resize between the count and the fill. */
extern void pcc_gc_default_table_lock(void);
extern void pcc_gc_default_table_unlock(void);
extern int64_t pcc_thread_world_stop_epoch_held(void);

#define LIMIT 8192
static PyObject *small_found[LIMIT + 1];
static PyObject *large_found[LIMIT + 1];

static int walk_stream(int64_t (*enumerate)(PyObject **, int64_t, int64_t),
                       PyObject **found, const uintptr_t *objects, int n, int *seen,
                       PyObject *canary) {
    int64_t count = enumerate(NULL, 0, TRACKED);
    if (count < 0 || count > LIMIT) return -1;
    found[count] = canary;
    if (enumerate(found, count, TRACKED) != count || found[count] != canary) return -2;
    PyObject *short_fill[2] = {canary, canary};
    if (enumerate(short_fill, 1, TRACKED) != count || short_fill[1] != canary) return -3;
    if (count > 0 && short_fill[0] != found[0]) return -4;
    if (count == 0 && short_fill[0] != canary) return -5;
    for (int i = 0; i < n; i++) seen[i] = 0;
    for (int64_t k = 0; k < count; k++) {
        if ((flags_of(found[k]) & TRACKED) == 0) return -6;
        for (int i = 0; i < n; i++) if ((uintptr_t)found[k] == objects[i]) seen[i]++;
        found[k] = NULL;
    }
    found[count] = NULL;
    return 0;
}

/* All reads stay in the same stopped-world epoch. Compare the actual
 * bounded scan with the stable full scan, including output canaries. */
static int walk_large_slices(PyObject *canary) {
    int64_t count = pcc_gc_managed_pointer_index_enumerate(large_found, LIMIT, TRACKED);
    if (count < 0 || count > LIMIT) return -11;
    for (int mode = 0; mode < 3; ++mode) {
        int64_t cursor[3] = {0, 0, 0};
        int64_t expected = 0;
        int64_t budget = mode == 0 ? 1 : (mode == 1 ? 7 : 512);
        int64_t capacity = mode == 0 ? 1 : 3;
        for (int step = 0; !cursor[2]; ++step) {
            if (step > 100000) return -12;
            PyObject *out[4] = {canary, canary, canary, canary};
            int64_t prior = cursor[1];
            int64_t n = pcc_gc_managed_pointer_index_enumerate_slice(
                out, capacity, TRACKED, 0, cursor, budget);
            if (n < 0 || n > capacity || cursor[1] < prior ||
                cursor[1] - prior > budget || (!cursor[2] && cursor[1] == prior)) return -13;
            for (int64_t k = 0; k < n; ++k) {
                if (expected >= count || out[k] != large_found[expected++]) return -14;
            }
            for (int64_t k = n; k < 4; ++k) if (out[k] != canary) return -15;
        }
        if (expected != count) return -16;
    }
    /* An excluded bit identical to the required bit admits no object. */
    int64_t cursor[3] = {0, 0, 0};
    for (int step = 0; !cursor[2]; ++step) {
        if (step > 100000) return -17;
        PyObject *out = canary;
        if (pcc_gc_managed_pointer_index_enumerate_slice(&out, 1, TRACKED, TRACKED, cursor, 7) ||
            out != canary) return -18;
    }
    for (int64_t k = 0; k < count; ++k) large_found[k] = NULL;
    return 0;
}

static int walk(const uintptr_t *objects, int n, int *seen, int *small_seen,
                int *large_seen, PyObject *canary) {
    if (pcc_stop_the_world() != 0) return -7;
    pcc_gc_default_table_lock();
    int64_t epoch = pcc_thread_world_stop_epoch_held();
    int status = -8;
    if (epoch >= 0 && pcc_thread_owns_stopped_world()) {
        status = walk_stream(pcc_allocator_object_cells_enumerate,
                             small_found, objects, n, small_seen, canary);
        if (status == 0)
            status = walk_stream(pcc_gc_managed_pointer_index_enumerate,
                                 large_found, objects, n, large_seen, canary);
        if (status == 0)
            status = walk_large_slices(canary);
        if (status == 0)
            for (int i = 0; i < n; i++) seen[i] = small_seen[i] + large_seen[i];
        if (pcc_thread_world_stop_epoch_held() != epoch) status = -9;
    }
    pcc_gc_default_table_unlock();
    if (pcc_resume_world() != 0) return -10;
    return status;
}

int main(void) {
    py_gc_init();
    py_gc_disable();
    PyObject *list = py_list_new(0);
    PyObject *dict = py_dict_new();
    PyObject *small = py_tuple_new(3);
    PyObject *big = py_tuple_new(4096);          /* 32 KiB of items: no slab class */
    PyObject *text = py_str_new("leaf", 4);
    if (!list || !dict || !small || !big || !text) return 3;
    for (int i = 0; i < 3; i++) py_tuple_set_item(small, i, py_int_from_i64(i));
    for (int i = 0; i < 4096; i++) py_tuple_set_item(big, i, py_int_from_i64(i));
    py_gc_track(list);
    py_gc_track(dict);
    py_gc_track(big);
    py_gc_track(small);
    py_gc_untrack(small);
    PyObject *objects[5] = {list, dict, small, big, text};
    uintptr_t identities[5];
    for (int i = 0; i < 5; i++) identities[i] = (uintptr_t)objects[i];
    int seen[5], small_seen[5], large_seen[5];
    int status = walk(identities, 5, seen, small_seen, large_seen, text);
    if (status != 0) return 10 - status;
    /* Exactly the flagged objects, each once. Large objects are walked from
     * GC0's managed pointer set; tracing collectors index every object in
     * their own object index instead, outside this walk. */
    for (int i = 0; i < 5; i++) {
        int flagged = (flags_of(objects[i]) & TRACKED) != 0;
        if (seen[i] != flagged) return 20 + i;
    }
    if (small_seen[0] != 1 || small_seen[1] != 1 || small_seen[2] != 0 ||
        small_seen[3] != 0 || large_seen[0] != 0 || large_seen[1] != 0 ||
        large_seen[2] != 0 || large_seen[3] != 1) return 26;
    int big_seen = seen[3];
    printf("%d %d %d %d", seen[0], seen[1], seen[2], big_seen);
    /* A dead object leaves the walk with its cell. */
    py_decref(dict);
    status = walk(identities, 2, seen, small_seen, large_seen, text);
    if (status != 0) return 30 - status;
    if (seen[1] != 0) return 33;
    printf(" %d\n", seen[0]);
    py_decref(list);
    py_decref(small);
    py_decref(big);
    py_decref(text);
    py_gc_enable();
    return 0;
}
"""


@pytest.mark.integration
def test_tracked_object_walk_reports_exactly_flagged_live_objects(tmp_path, pcc_runtime_archive):
    source = tmp_path / "gc_object_walk.c"
    source.write_text(C_PROGRAM, encoding="utf-8")
    binary = tmp_path / "gc_object_walk"
    compile_owned_c_with_runtime(source, binary, runtime_archive=Path(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60,
                         env=dict(os.environ, PATH="/nonexistent"))
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, "1 1 0 1 1\n", "")
