"""Counted root replacement and same-value transfer on native runtime."""
import os
from pathlib import Path
import subprocess
import pytest
from tests.owned_c_execution import compile_owned_c_with_runtime

SOURCE=r'''
#include "py_internal.h"
#include <stdio.h>
#include <stdint.h>
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern void pcc_thread_safepoint(void);
extern void pcc_thread_safepoint_turn(void);
extern int32_t pcc_gc_counts_alone(void);
static int ready,finish;
static void *peer(void *unused) {
    (void)unused;
    __atomic_store_n(&ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&finish,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    return NULL;
}
static int64_t count(PyObject *p) { return __atomic_load_n(&((PyObjectHeader *)p)->refcount,__ATOMIC_RELAXED); }
static int check(void) {
    PyObject *a=py_list_new(0), *b=py_list_new(0), *root=0;
    if (!a || !b) return 1;
    int64_t ca=count(a), cb=count(b);
    pcc_gc_store_root(&root,a);
    if (root!=a || count(a)!=ca+1) return 2;
    pcc_gc_store_root(&root,a);
    if (count(a)!=ca+1) return 3;
    py_incref(a);
    pcc_gc_store_root_take(&root,a);
    if (root!=a || count(a)!=ca+1) return 4;
    py_incref(b);
    pcc_gc_store_root_take(&root,b);
    if (root!=b || count(a)!=ca || count(b)!=cb+1) return 5;
    pcc_gc_store_root(&root,0);
    if (root || count(b)!=cb) return 6;
    py_decref(a); py_decref(b);
    return 0;
}
int main(void) {
    py_gc_init(); py_gc_disable();
    if(check()) return 10;
    void *thread=NULL;
    if(pcc_thread_start(&thread,peer,NULL)) return 11;
    while(!__atomic_load_n(&ready,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    if(pcc_gc_counts_alone()!=0 || check()) return 12;
    __atomic_store_n(&finish,1,__ATOMIC_RELEASE);
    if(pcc_thread_join(thread,NULL))return 13;
    puts("ROOT_OWNERS_OK");
    return 0;
}
'''

@pytest.mark.integration
def test_counted_root_moves_native(tmp_path,pcc_runtime_archive):
    source=tmp_path/"root_moves.c"
    binary=tmp_path/"root_moves"
    source.write_text(SOURCE)
    compile_owned_c_with_runtime(source,binary,runtime_archive=Path(pcc_runtime_archive),
        cpp_args=('-I',str(Path(__file__).resolve().parents[2]/'pcc/runtime/src')))
    r=subprocess.run([str(binary)],capture_output=True,text=True,timeout=20,env=dict(os.environ,PATH='/nonexistent'))
    assert (r.returncode,r.stdout,r.stderr)==(0,"ROOT_OWNERS_OK\n",""),r
