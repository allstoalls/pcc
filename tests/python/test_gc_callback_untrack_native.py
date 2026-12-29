"""Regression: an untracked resurrected object must release the GC's hold.

The same source against the old owned runtime observed 3 -> 2 and a
nonexpired weakref even after another collection. The fixed runtime
must behave like the unchanged-tracking control: 2 -> 1 -> reclaimed.
"""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
typedef struct PyInstanceObject PyInstanceObject;
extern PyClassObject *py_class_new(const char *, PyClassObject **, int32_t, const char **, int32_t);
extern void py_class_add_method(PyClassObject *, const char *, PyObject *);
extern PyObject *py_instance_new(PyClassObject *);
extern void py_instance_set_field(PyInstanceObject *, int32_t, PyObject *);
extern void py_gc_untrack(PyObject *);
static PyObject *saved;
static int mode, called, good;
static PyObject *finalize(PyObject *self) {
    called++;
    if(mode) {
        py_gc_untrack(self);
        if(py_gc_is_tracked(self)) good=0;
    }
    py_incref(self);
    saved=self;
    return py_None;
}
static int points(PyObject *wr,PyObject *target) {
    PyObject *seen=py_weakref_call(wr);
    int ok=seen==target;
    if(seen) py_decref(seen);
    return ok;
}
int main(void) {
    py_gc_init(); py_gc_disable();
    for(mode=0;mode<2;++mode) {
        called=0;good=1;saved=0;
        const char *fields[1]={"self"};
        PyClassObject *cls=py_class_new("UntrackHoldWitness",0,0,fields,1);
        if(!cls) return 2;
        py_class_add_method(cls,"__del__",(PyObject*)(uintptr_t)finalize);
        PyObject *item=py_instance_new(cls);
        if(!item) return 3;
        py_instance_set_field((PyInstanceObject*)item,0,item);
        PyObject *wr=py_weakref_new(item,0);
        if(!wr) return 4;
        py_decref(item);
        int64_t removed=py_gc_collect();
        if(!saved || called!=1 || !good || !points(wr,saved) || py_err_occurred()) return 5;
        PyObject *owned=saved; saved=0;
        int tracked=py_gc_is_tracked(owned);
        int64_t before=*(int64_t*)owned;
        py_instance_set_field((PyInstanceObject*)owned,0,py_None);
        int64_t after=*(int64_t*)owned;
        py_decref(owned);
        int dead=points(wr,py_None);
        int64_t extra=py_gc_collect();
        int dead_after=points(wr,py_None);
        printf("mode=%d finalized=%d removed=%lld tracked=%d rc-before=%lld rc-after-break=%lld expired=%d extra=%lld expired-after=%d\n",
            mode,called,(long long)removed,tracked,(long long)before,(long long)after,dead,(long long)extra,dead_after);
        if(py_err_occurred()) return 6;
        py_decref(wr);
        py_decref((PyObject*)cls);
    }
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_gc_hold_survives_untrack_and_releases_once(tmp_path, pcc_runtime_archive):
    result = run_witness(tmp_path, "callback-untrack-hold", SOURCE, pcc_runtime_archive)
    assert result == (
        b"mode=0 finalized=1 removed=0 tracked=1 rc-before=2 rc-after-break=1 expired=1 extra=0 expired-after=1\n"
        b"mode=1 finalized=1 removed=0 tracked=0 rc-before=2 rc-after-break=1 expired=1 extra=0 expired-after=1\n"
    )


MIXED_SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
typedef struct PyInstanceObject PyInstanceObject;
extern PyClassObject *py_class_new(const char *, PyClassObject **, int32_t, const char **, int32_t);
extern void py_class_add_method(PyClassObject *, const char *, PyObject *);
extern PyObject *py_instance_new(PyClassObject *);
extern void py_instance_set_field(PyInstanceObject *, int32_t, PyObject *);
extern void py_gc_untrack(PyObject *);
static PyObject *saved[2];
static uintptr_t ids[2];
static int calls[2], bad;
static PyObject *finalize(PyObject *self) {
    int i=(uintptr_t)self==ids[0]?0:1;
    if((uintptr_t)self!=ids[i] || saved[i]) bad=1;
    ++calls[i];
    if(i==1) py_gc_untrack(self);
    py_incref(self);
    saved[i]=self;
    return py_None;
}
static int expired(PyObject *wr) {
    PyObject *obj=py_weakref_call(wr);
    int ok=obj==py_None;
    if(obj) py_decref(obj);
    return ok;
}
int main(void) {
    py_gc_init(); py_gc_disable();
    const char *fields[1]={"self"};
    PyClassObject *cls=py_class_new("MixedCallbackHolds",0,0,fields,1);
    if(!cls) return 2;
    py_class_add_method(cls,"__del__",(PyObject*)(uintptr_t)finalize);
    PyObject *weak[2];
    for(int i=0;i<2;++i) {
        PyObject *obj=py_instance_new(cls);
        if(!obj) return 3;
        ids[i]=(uintptr_t)obj;
        py_instance_set_field((PyInstanceObject*)obj,0,obj);
        weak[i]=py_weakref_new(obj,0);
        if(!weak[i]) return 4;
        py_decref(obj);
    }
    if(py_gc_collect()!=0 || bad || calls[0]!=1 || calls[1]!=1 || !saved[0] || !saved[1]) return 5;
    for(int i=0;i<2;++i) {
        if(expired(weak[i]) || *(int64_t*)saved[i]!=2 || py_gc_is_tracked(saved[i])!=(i==0)) return 6;
        PyObject *owned=saved[i]; saved[i]=0;
        py_instance_set_field((PyInstanceObject*)owned,0,py_None);
        if(*(int64_t*)owned!=1) return 7;
        py_decref(owned);
        if(!expired(weak[i])) return 8;
        py_decref(weak[i]);
    }
    if(py_gc_collect()!=0 || py_err_occurred() || calls[0]!=1 || calls[1]!=1) return 9;
    py_decref((PyObject*)cls);
    printf("mixed-callback-holds both-released-once\n");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_validated_and_dropped_holds_share_one_release_array(tmp_path, pcc_runtime_archive):
    assert run_witness(tmp_path, "mixed-callback-holds", MIXED_SOURCE, pcc_runtime_archive) == (
        b"mixed-callback-holds both-released-once\n"
    )
