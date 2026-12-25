"""Real ordinary empty root handoff and collection on a valid rooted list.

The caller's counted owner moves into the registered empty slot. Two
separate ordinary roots remain present. The rooted self-reference is
observed through a normal collection and list API, then cleared normally.
No native counterexamples, invalid input or after-release object reads.
"""
import os
import platform
import subprocess
import sys

import pytest


C_SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
extern void pcc_gc_fix_backend(void);
extern int64_t pcc_gc_backend(void);
extern int32_t pcc_gc_config_initialized;
extern int32_t pcc_gc_backend_selected;
extern int32_t pcc_diagnostics_runtime_log_fast_state;
extern int64_t pcc_diagnostics_runtime_log_enabled(const char *);
extern int64_t pcc_gc_slot_is_runtime_root(PyObject **);

static PyObject *left,*target,*right;

static int64_t count(PyObject *owner) {
    pcc_thread_no_park_enter();
    int64_t value=((PyObjectHeader*)owner)->refcount;
    pcc_thread_no_park_exit();
    return value;
}

int main(void) {
    py_gc_init();
    py_gc_disable();
    if(pcc_current_thread_id()<=0)return 10;
    pcc_gc_fix_backend();
    if(pcc_gc_backend()!=0||pcc_gc_config_initialized!=1||
       pcc_gc_backend_selected!=0||
       pcc_diagnostics_runtime_log_enabled("gc")!=0||
       pcc_diagnostics_runtime_log_fast_state!=0)return 11;
    int64_t baseline=pcc_gc_scheduler_root_count();
    void *r=pcc_gc_scheduler_root_register_handle(&right);
    void *t=pcc_gc_scheduler_root_register_handle(&target);
    void *l=pcc_gc_scheduler_root_register_handle(&left);
    if(!r||!t||!l||left||right||target)return 12;
    if(pcc_gc_scheduler_root_count()!=baseline+3||
       !pcc_gc_slot_is_runtime_root(&left)||!pcc_gc_slot_is_runtime_root(&target)||
       !pcc_gc_slot_is_runtime_root(&right))return 13;
    PyObject *a=py_list_new(0),*b=py_list_new(0);
    if(!a||!b)return 14;
    pcc_gc_store_root_take(&left,a);
    pcc_gc_store_root_take(&right,b);
    a=0;
    b=0;
    PyObject *fresh=py_list_new(0);
    if(!fresh||target||count(fresh)!=1)return 15;
    pcc_gc_store_root_take(&target,fresh);
    if(target!=fresh||count(target)!=1)return 16;
    fresh=0;
    if(pcc_gc_scheduler_root_count()!=baseline+3||count(left)!=1||
       count(right)!=1||py_list_len(left)||py_list_len(right))return 17;
    /* A normal tracked self-containing object. It remains available via
       its counted root through a real cycle collection. */
    py_list_append(target,target);
    if(py_err_occurred()||!py_gc_is_tracked(target)||count(target)!=2)return 18;
    if(py_gc_collect()<0||py_err_occurred()||count(target)!=2||
       py_list_len(target)!=1)return 19;
    PyObject *child=py_list_get(target,0);
    if(child!=target)return 20;
    py_decref(child);
    child=0;
    if(count(target)!=2||count(left)!=1||count(right)!=1||
       py_list_len(left)||py_list_len(right))return 21;
    py_list_clear(target);
    if(py_err_occurred()||py_list_len(target)||count(target)!=1)return 22;
    pcc_gc_store_root(&target,0);
    pcc_gc_store_root(&left,0);
    pcc_gc_store_root(&right,0);
    if(target||left||right)return 23;
    pcc_gc_scheduler_root_unregister_handle(t);
    pcc_gc_scheduler_root_unregister_handle(l);
    pcc_gc_scheduler_root_unregister_handle(r);
    if(pcc_gc_scheduler_root_count()!=baseline)return 24;
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if sys.platform=='linux' and platform.machine().lower() in ('x86_64','amd64') else 'requires native Linux x86-64')
def test_real_counted_root_handoff_and_collection(tmp_path,pcc_runtime_archive):
    from tests.owned_runtime_c_fixture import link_c_harness_bounded
    source=tmp_path/'counted-handoff.c'
    binary=tmp_path/'counted-handoff'
    source.write_text(C_SOURCE)
    built=link_c_harness_bounded(source,binary,runtime_archive=pcc_runtime_archive)
    assert built.returncode==0,(built.stdout,built.stderr)
    env=dict(os.environ,PCC_GC_BACKEND='0',PCC_LOG='',PCC_GC_REFCOUNT_PROVENANCE_PROBE='0')
    env.pop('PCC_DEBUG_RUNTIME',None)
    result=subprocess.run([str(binary)],env=env,capture_output=True,timeout=30)
    assert (result.returncode,result.stdout,result.stderr)==(42,b'',b''),(
        result.returncode,result.stdout,result.stderr)
