"""Counted result-slot handoff for raw and managed special-call callbacks."""
import subprocess

import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded


PROBE = r'''#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>

extern PyClassObject *py_class_new(const char *, PyClassObject **, int32_t,
                                  const char **, int32_t);
extern void py_class_add_method(PyClassObject *, const char *, void *);
extern int64_t py_class_setattr(PyClassObject *, const char *, PyObject *);
extern PyObject *py_instance_new(PyClassObject *);
extern PyObject *py_func_new(void *, PyObject *);
static PyClassObject *result_type;
static int finalized;
static void finalize(PyObject *value) { finalized++; }
static PyObject *new_result(void) {
    py_gc_collect();
    return py_instance_new(result_type);
}
static PyObject *raw(PyObject *self) { return new_result(); }
static PyObject *managed(PyObject *captures, PyObject *args) { return new_result(); }

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    PyObject *roots[4] = {0};
    int32_t map[] = {4};
    pcc_gc_frame_enter_lifo(map, roots);
    PyClassObject *cls = py_class_new("Caller", NULL, 0, NULL, 0);
    result_type = py_class_new("Result", NULL, 0, NULL, 0);
    if (!cls || !result_type) return 2;
    roots[0] = (PyObject *)cls;
    roots[1] = (PyObject *)result_type;
    py_class_add_method(result_type, "__del__", (void *)finalize);
    if (strcmp(argv[1], "raw") == 0) {
        py_class_add_method(cls, "__call__", (void *)raw);
    } else {
        PyObject *fn = py_func_new((void *)managed, NULL);
        if (!fn || py_class_setattr(cls, "__call__", fn) != 0) return 3;
        py_decref(fn);
    }
    roots[2] = py_instance_new(cls);
    int64_t handled = 0;
    if (!roots[2] || py_obj_special_call_slots(&roots[2], "__call__", NULL,
            NULL, &roots[3], &handled) != 0 || !handled || py_err_occurred()) return 4;
    if (!roots[3] || pcc_refcount_load(roots[3]) != 1) return 5;
    py_gc_collect();
    if (finalized || pcc_refcount_load(roots[3]) != 1) return 6;
    pcc_gc_store_root(&roots[3], NULL);
    if (finalized != 1) return 7;
    py_gc_collect();
    if (finalized != 1) return 8;
    for (int i = 2; i >= 0; --i) pcc_gc_store_root(&roots[i], NULL);
    pcc_gc_frame_leave_lifo(roots);
    puts("SPECIAL_CALL_RESULT_OK");
    return 0;
}
'''


@pytest.mark.integration
@pytest.mark.parametrize("mode", ["raw", "managed"])
def test_special_call_result_handoff(tmp_path, threaded_pcc_runtime_archive, mode):
    source = tmp_path / "special.c"
    binary = tmp_path / "special"
    source.write_text(PROBE)
    build = link_c_harness_bounded(source, binary, runtime_archive=threaded_pcc_runtime_archive)
    assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run([binary, mode], capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout.strip(), run.stderr) == (0, "SPECIAL_CALL_RESULT_OK", "")
