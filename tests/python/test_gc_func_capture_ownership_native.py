"""Positive public API observation of the ordinary supplied-capture retain.

A live caller owns an ordinary nonempty scalar tuple. The real constructor
uses the selected retaining store and its ordinary callback sees that same
value. The caller still owns its tuple when the function is normally dropped.
Only the retaining-store/edge boundary is the source-bound formal theorem;
this is not proof of construction, tracking, collection or terminal release.
No object is observed after its owning reference is relinquished.
"""
import os
import platform
import subprocess
import sys

import pytest


C_SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>

extern int64_t py_sys_getrefcount(PyObject *);
extern int32_t pcc_gc_refcount_atomic;
extern int32_t pcc_gc_config_initialized;
extern int32_t pcc_gc_backend_selected;
extern int32_t pcc_diagnostics_runtime_log_fast_state;
extern int64_t pcc_diagnostics_runtime_log_enabled(const char *);
extern void pcc_gc_fix_backend(void);
extern int64_t pcc_gc_backend(void);

static PyObject *entry(PyObject *captures, PyObject *args) {
    (void)args;
    return py_tuple_get(captures,0);
}

static int consume_value(PyObject *result) {
    if(!result || py_err_occurred())return 0;
    int overflow=0;
    int64_t value=py_int_to_i64(result,&overflow);
    py_decref(result);
    return !overflow && value==42;
}

int main(void) {
    py_gc_init();
    py_gc_disable();
    if(pcc_current_thread_id()<=0)return 10;
    pcc_gc_fix_backend();
    if(pcc_gc_backend()!=0 || pcc_gc_config_initialized!=1 ||
       pcc_gc_backend_selected!=0 || pcc_gc_refcount_atomic!=1 ||
       pcc_diagnostics_runtime_log_enabled("gc")!=0 ||
       pcc_diagnostics_runtime_log_fast_state!=0)return 11;
    PyObject *captures=py_tuple_new(1),*args=py_tuple_new(0);
    PyObject *value=py_int_from_i64(42);
    if(!captures || !args || !value || py_err_occurred())return 12;
    py_tuple_set_item(captures,0,value);
    py_decref(value);
    value=0;
    if(py_sys_getrefcount(captures)!=1)return 13;
    /* The ordinary supplied tuple path of the real constructor retains
       its capture field exactly once. Neither object has been released. */
    PyObject *fn=py_func_new((void*)entry,captures);
    if(!fn || py_err_occurred())return 14;
    if(py_sys_getrefcount(captures)!=2 || py_sys_getrefcount(fn)!=1)return 15;
    if(!consume_value(py_func_call(fn,args)))return 16;
    if(py_sys_getrefcount(captures)!=2 || py_sys_getrefcount(fn)!=1)return 17;
    /* Ordinary release is supplementary behavior, not part of the
       retaining-store theorem. The original tuple owner is still live. */
    py_decref(fn);
    fn=0;
    if(py_sys_getrefcount(captures)!=1 || !consume_value(py_tuple_get(captures,0)))return 18;
    py_decref(captures);
    captures=0;
    py_decref(args);
    args=0;
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if sys.platform=="linux" and platform.machine().lower() in ("x86_64","amd64") else "requires native Linux x86-64")
def test_actual_ordinary_supplied_capture_owner(tmp_path,pcc_runtime_archive):
    from tests.owned_runtime_c_fixture import link_c_harness_bounded
    source=tmp_path/"supplied-capture.c"
    binary=tmp_path/"supplied-capture"
    source.write_text(C_SOURCE)
    built=link_c_harness_bounded(source,binary,runtime_archive=pcc_runtime_archive)
    assert built.returncode==0,(built.stdout,built.stderr)
    env=dict(os.environ,PCC_GC_BACKEND="0",PCC_LOG="",PCC_GC_REFCOUNT_PROVENANCE_PROBE="0")
    env.pop("PCC_DEBUG_RUNTIME",None)
    result=subprocess.run([str(binary)],env=env,capture_output=True,timeout=30)
    assert (result.returncode,result.stdout,result.stderr)==(42,b"",b""),(
        result.returncode,result.stdout,result.stderr)


# Separate ordinary public count observation; not a proof of the private
# tracking-note branch, candidate log, census, or a complete collector.
PUBLIC_COUNT_SOURCE = r'''#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

static PyObject *entry(PyObject *captures, PyObject *args) {
    (void)args;
    return py_tuple_get(captures, 0);
}

/* Positive ordinary public API observation only, not a private-counter probe. */
int main(void) {
    py_gc_init();
    py_gc_disable();
    PyObject *captures = py_tuple_new(1);
    PyObject *args = py_tuple_new(0);
    PyObject *value = py_int_from_i64(42);
    if (!captures || !args || !value || py_err_occurred())
        return 10;
    py_tuple_set_item(captures, 0, value);
    py_decref(value);

    /* Captures/args already exist. The public scalar read allocates no tuple. */
    int64_t before0 = py_gc_get_count(0);
    int64_t before1 = py_gc_get_count(0);
    if (before0 != before1) {
        printf("unstable ordinary baseline %lld %lld\n",
               (long long)before0, (long long)before1);
        py_decref(captures);
        py_decref(args);
        py_gc_enable();
        return 11;
    }

    PyObject *fn = py_func_new((void *)entry, captures);
    if (!fn || py_err_occurred())
        return 12;
    int64_t after = py_gc_get_count(0);
    int64_t tracked = py_gc_is_tracked(fn);
    if (after != before1 + 1 || tracked != 1) {
        printf("ordinary constructor observation %lld %lld %lld %lld\n",
               (long long)before0, (long long)before1,
               (long long)after, (long long)tracked);
        py_decref(fn);
        py_decref(captures);
        py_decref(args);
        py_gc_enable();
        return 13;
    }

    PyObject *answer = py_func_call(fn, args);
    if (!answer || py_err_occurred())
        return 14;
    int overflow = 0;
    int64_t result = py_int_to_i64(answer, &overflow);
    py_decref(answer);
    /* Printing is after the count interval; all observed objects still live. */
    printf("ordinary-public-count %lld %lld %lld %lld %lld\n",
           (long long)before0, (long long)before1, (long long)after,
           (long long)tracked, (long long)result);
    py_decref(fn);
    py_decref(captures);
    py_decref(args);
    py_gc_enable();
    return (!overflow && result == 42) ? 42 : 15;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if sys.platform=="linux" and platform.machine().lower() in ("x86_64","amd64") else "requires native Linux x86-64")
@pytest.mark.parametrize("named", [False, True], ids=["unnamed", "named"])
def test_actual_ordinary_supplied_capture_public_count(tmp_path, pcc_runtime_archive, named):
    """Observe public aggregate +1 with a live function and ordinary callback."""
    from tests.owned_runtime_c_fixture import link_c_harness_bounded

    source = tmp_path / "ordinary-public-count.c"
    binary = tmp_path / "ordinary-public-count"
    program = PUBLIC_COUNT_SOURCE
    if named:
        # Use the same live supplied-capture path through the public named
        # constructor, with a non-null name and no bound receiver.
        call = "py_func_new((void *)entry, captures)"
        assert program.count(call) == 1
        program = program.replace(call, 'py_func_new_named((void *)entry, captures, "ordinary_probe")')
    source.write_bytes(program.encode("utf-8"))
    built = link_c_harness_bounded(source, binary, runtime_archive=pcc_runtime_archive)
    assert built.returncode == 0, (built.stdout, built.stderr)
    env = dict(os.environ, PCC_GC_BACKEND="0", PCC_LOG="", PCC_GC_REFCOUNT_PROVENANCE_PROBE="0")
    env.pop("PCC_DEBUG_RUNTIME", None)
    result = subprocess.run([str(binary)], env=env, capture_output=True, timeout=30)
    assert (result.returncode, result.stderr) == (42, b""), (result.returncode, result.stdout, result.stderr)
    label, *values = result.stdout.decode("utf-8").strip().split()
    assert label == "ordinary-public-count"
    assert len(values) == 5
    before0, before1, after, tracked, answer = map(int, values)
    assert before0 == before1 and after == before1 + 1
    assert (tracked, answer) == (1, 42)
