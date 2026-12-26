"""Positive tracked-index witness with two live owned FUNC objects.

The world is stopped and its tracked table held for the lifetime of the
materialized view. The test uses admitted ordinary managed allocations,
never manufactured object headers or a released node.
"""
import os
import platform
import subprocess
import sys

import pytest


SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern void pcc_gc_default_table_lock(void);
extern void pcc_gc_default_table_unlock(void);
extern void *pcc_allocator_object_side_slot(void *, int64_t);
extern void *py_gc_index_find(PyObject *);
extern int64_t py_gc_index_insert(PyObject *, void *);
extern int64_t pcc_gc_tracked_materialize(void);
extern void pcc_gc_tracked_dematerialize(int64_t);
extern int32_t pcc_gc_tracking_flag_mode;
extern int32_t pcc_gc_tracking_materialized;

static PyObject *entry(PyObject *captures, PyObject *args) {
    (void)args;
    return py_tuple_get(captures, 0);
}

int main(void) {
    py_gc_init();
    py_gc_disable();
    int32_t map = 4;
    PyObject *roots[4] = {0,0,0,0};
    pcc_gc_frame_enter(&map, roots);
    pcc_gc_store_root_take(&roots[0], py_tuple_new(1));
    if (!roots[0]) return 10;
    PyObject *value = py_int_from_i64(42);
    if (!value) return 11;
    py_tuple_set_item(roots[0], 0, value);
    py_decref(value);
    pcc_gc_store_root_take(&roots[1], py_func_new_named((void *)entry, roots[0], "first"));
    pcc_gc_store_root_take(&roots[2], py_func_new_named((void *)entry, roots[0], "second"));
    pcc_gc_store_root_take(&roots[3], py_tuple_new(0));
    if (!roots[1] || !roots[2] || !roots[3] || py_err_occurred()) return 12;
    if (!py_gc_is_tracked(roots[1]) || !py_gc_is_tracked(roots[2])) return 13;
    if (pcc_stop_the_world() != 0) return 14;
    pcc_gc_default_table_lock();
    int status = 0;
    int acquired = 0;
    int64_t count_before = py_gc_get_count(0);
    if (!pcc_thread_owns_stopped_world() || !pcc_gc_tracking_flag_mode ||
        pcc_gc_tracking_materialized || py_gc_index_find(roots[1]) ||
        py_gc_index_find(roots[2])) { status = 15; goto release_view; }

    int64_t count = pcc_gc_tracked_materialize();
    if (count < 0) { status = 16; goto release_view; }
    acquired = 1;
    if (count != count_before || !pcc_gc_tracking_materialized) {
        status = 17; goto release_view;
    }
    void *first = py_gc_index_find(roots[1]);
    void *second = py_gc_index_find(roots[2]);
    void *first_side = pcc_allocator_object_side_slot(roots[1], 0);
    void *second_side = pcc_allocator_object_side_slot(roots[2], 0);
    if (!first || !second || first == second || !first_side || !second_side ||
        first_side == second_side) { status = 18; goto release_view; }

    /* A lookup resolves through the actual side array; a duplicate insert
       of the same live mapping must preserve both existing nodes. */
    if (py_gc_index_insert(roots[1], first) != 0 ||
        py_gc_index_find(roots[1]) != first || py_gc_index_find(roots[2]) != second) {
        status = 19; goto release_view;
    }

release_view:
    pcc_gc_tracked_dematerialize(acquired);
    if (!status && (pcc_gc_tracking_materialized ||
        py_gc_index_find(roots[1]) || py_gc_index_find(roots[2]))) status = 20;
    pcc_gc_default_table_unlock();
    pcc_resume_world();
    if (!status) {
        for (int i = 1; i <= 2; ++i) {
            PyObject *answer = py_func_call(roots[i], roots[3]);
            if (!answer || py_err_occurred()) { status = 21; break; }
            int overflow = 0;
            int64_t result = py_int_to_i64(answer, &overflow);
            py_decref(answer);
            if (overflow || result != 42) { status = 22; break; }
        }
    }
    for (int i = 0; i < 4; ++i) pcc_gc_store_root(&roots[i], 0);
    pcc_gc_frame_leave(roots);
    if (status) return status;
    printf("side-index-materialized-ok\n");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if sys.platform == "linux" and platform.machine().lower() in ("x86_64", "amd64") else "requires native Linux x86-64")
def test_named_func_primary_side_index(tmp_path, pcc_runtime_archive):
    from tests.owned_runtime_c_fixture import link_c_harness_bounded

    source = tmp_path / "primary-side-index.c"
    executable = tmp_path / "primary-side-index"
    source.write_bytes(SOURCE.encode("utf-8"))
    built = link_c_harness_bounded(source, executable, runtime_archive=pcc_runtime_archive)
    assert built.returncode == 0, (built.stdout, built.stderr)
    env = dict(os.environ, PCC_GC_BACKEND="0", PCC_LOG="", PCC_GC_REFCOUNT_PROVENANCE_PROBE="0")
    env.pop("PCC_DEBUG_RUNTIME", None)
    run = subprocess.run([str(executable)], capture_output=True, timeout=30, env=env)
    assert (run.returncode, run.stdout, run.stderr) == (42, b"side-index-materialized-ok\n", b""), (
        run.returncode, run.stdout, run.stderr)
