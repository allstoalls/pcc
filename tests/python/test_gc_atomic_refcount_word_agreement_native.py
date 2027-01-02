"""Ordinary atomic retain/drop keeps the real header and live owner in sync."""
import os
import subprocess
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE
from tests.owned_runtime_c_fixture import link_c_harness_bounded

SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern int32_t pcc_gc_counts_alone(void);
extern int32_t pcc_gc_refcount_atomic;
extern int32_t pcc_diagnostics_runtime_log_fast_state;
static PyObject *obj;
static int ready,go;
static int64_t count(PyObject *p) {
    return __atomic_load_n(&((PyObjectHeader*)p)->refcount,__ATOMIC_RELAXED);
}
static int writes(void) {
    if(pcc_gc_counts_alone()!=0||!pcc_gc_refcount_atomic||pcc_diagnostics_runtime_log_fast_state!=0)
        return 1;
    for(int i=0;i<5000;i++){
        py_incref(obj);
        // Main's counted owner plus this thread's retained credit, and
        // possibly the peer's credit. No collection or third owner here.
        int64_t rc=count(obj);
        if(rc<2||rc>3)return 2;
        py_decref(obj);
        if((i&63)==0)pcc_thread_safepoint();
    }
    return 0;
}
static void *peer(void *unused) {
    (void)unused;
    __atomic_store_n(&ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&go,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    return (void*)(intptr_t)writes();
}
int main(void) {
    py_gc_init();py_gc_disable();
    obj=py_list_new(0);
    if(!obj||count(obj)!=1)return 10;
    void *thread=0,*result=0;
    if(pcc_thread_start(&thread,peer,0)||!thread)return 11;
    while(!__atomic_load_n(&ready,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    __atomic_store_n(&go,1,__ATOMIC_RELEASE);
    int err=writes();
    if(pcc_thread_join(thread,&result)||result||err)return 12+err+(intptr_t)result;
    if(count(obj)!=1||py_gc_collect()!=0||count(obj)!=1)return 20;
    py_decref(obj);obj=0;
    puts("atomic counted owner and header agree");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_atomic_retain_and_nonterminal_drop_balance(tmp_path, pcc_runtime_archive):
    source = tmp_path / "atomic-count-words.c"
    exe = tmp_path / "atomic-count-words"
    source.write_text(SOURCE)
    built = link_c_harness_bounded(source, exe, runtime_archive=pcc_runtime_archive)
    assert built.returncode == 0, (built.stdout, built.stderr)
    env = dict(os.environ, PCC_GC_REFCOUNT_PROVENANCE_PROBE="0", PCC_LOG="")
    env.pop("PCC_DEBUG_RUNTIME", None)
    for _ in range(5):
        run = subprocess.run([str(exe)], capture_output=True, timeout=30, env=env)
        assert (run.returncode, run.stdout, run.stderr) == (
            42, b"atomic counted owner and header agree\n", b""
        ), (run.returncode, run.stdout, run.stderr)
