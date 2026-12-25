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
