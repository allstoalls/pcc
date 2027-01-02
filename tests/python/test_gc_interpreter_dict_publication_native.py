"""Cold concurrent publication of the interpreter-owned dictionary and TLS states."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "Python.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern void pcc_thread_safepoint(void);
extern void pcc_thread_safepoint_turn(void);
extern PyObject *pcc_capi_interpreter_dict;
#define N 8
static int ready,go;
static PyObject *dicts[N];
static void *states[N];
static void *worker(void *arg) {
    int i=(int)(intptr_t)arg;
    __atomic_add_fetch(&ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&go,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    states[i]=PyThreadState_GetUnchecked();
    dicts[i]=PyInterpreterState_GetDict(PyInterpreterState_Main());
    return (!states[i]||!dicts[i])?(void*)1:NULL;
}
int main(void) {
    py_gc_init();py_gc_disable();
    if(pcc_capi_interpreter_dict)return 10;
    void *threads[N]={0};
    void *main_state=PyThreadState_GetUnchecked();
    if(!main_state)return 11;
    for(int i=0;i<N;i++)if(pcc_thread_start(&threads[i],worker,(void*)(intptr_t)i))return 12;
    while(__atomic_load_n(&ready,__ATOMIC_ACQUIRE)!=N)pcc_thread_safepoint_turn();
    __atomic_store_n(&go,1,__ATOMIC_RELEASE);
    for(int i=0;i<N;i++){
        void *result=NULL;
        if(pcc_thread_join(threads[i],&result)||result||states[i]==main_state)return 13;
        for(int j=0;j<i;j++)if(states[i]==states[j])return 14;
    }
    PyObject *dict=PyInterpreterState_GetDict(PyInterpreterState_Main());
    if(!dict||dict!=pcc_capi_interpreter_dict||Py_REFCNT(dict)!=1)return 15;
    for(int i=0;i<N;i++)if(dicts[i]!=dict)return 16;
    PyObject *key=PyLong_FromLong(123);
    if(!key||PyDict_SetItem(dict,key,dict)||Py_REFCNT(dict)!=2)return 17;
    if(py_gc_collect()!=0||PyDict_GetItem(dict,key)!=dict||Py_REFCNT(dict)!=2)return 18;
    if(PyDict_DelItem(dict,key)||Py_REFCNT(dict)!=1)return 19;
    Py_DECREF(key);
    puts("one interpreter credit and distinct thread states");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_cold_interpreter_dict_publication(tmp_path,pcc_runtime_archive):
    for _ in range(10):
        assert run_witness(tmp_path,"interpreter-dict-publication",SOURCE,pcc_runtime_archive)==(
            b"one interpreter credit and distinct thread states\n")
