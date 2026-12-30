"""Waiter initialization must not consume uninitialized storage as an owner.

The external C harness calls the Python port's raw helper on deterministic
poisoned storage; public waiter reuse/cleanup is covered by the C/Python pool gate.
"""
import os
from pathlib import Path
import subprocess

SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
extern void user_py_threading__waiter_clear(void *node);
extern int64_t pcc_gc_unmanaged_refcount_ops;
int main(void) {
    /* A node has five words. The sixth must stay as it is. */
    uint64_t node[6]={UINT64_C(0xa5a5a5a5a5a5a5a4),1,2,3,4,5};
    int64_t before=pcc_gc_unmanaged_refcount_ops;
    user_py_threading__waiter_clear(node);
    if(node[0] || node[1] || node[2] || node[3] || node[4]) return 3;
    if(node[5]!=5) return 6;
    PyObject *keeper=py_list_new(0);
    py_incref(keeper);
    int64_t references=pcc_refcount_load(keeper);
    node[0]=(uintptr_t)keeper; /* Raw bits do not confer an owning reference. */
    user_py_threading__waiter_clear(node);
    if(pcc_refcount_load(keeper)!=references) return 5;
    py_decref(keeper); py_decref(keeper);
    printf("unmanaged_delta=%lld\n",(long long)(pcc_gc_unmanaged_refcount_ops-before));
    return pcc_gc_unmanaged_refcount_ops==before ? 0 : 4;
}
'''

def test_waiter_clear_does_not_release_raw_storage(tmp_path: Path, pcc_runtime_archive):
    source=tmp_path/"waiter_poison.c"
    source.write_text(SOURCE)
    binary=tmp_path/"waiter_poison"
    from tests.owned_runtime_c_fixture import link_c_harness
    link_c_harness(source, binary, runtime_archive=pcc_runtime_archive)
    for backend in (0,):
        ran=subprocess.run([str(binary),str(backend)],capture_output=True,text=True,timeout=10)
        assert ran.returncode==0,f"GC{backend}: "+ran.stdout+ran.stderr
        assert ran.stdout.strip()=="unmanaged_delta=0"
