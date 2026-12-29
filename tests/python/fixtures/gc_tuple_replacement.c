#include "Python.h"
#include <stdio.h>
extern int32_t PyTuple_SetItem(PyObject *,int64_t,PyObject *);
extern int64_t pcc_capi_refcnt(PyObject *);
static PyObject *callback_tuple,*callback_child;
static int called,callback_failed;
static void probe_dealloc(PyObject *self) {
    (void)self;
    ++called;
    PyObject *seen=py_tuple_get(callback_tuple,0);
    if(seen!=callback_child || !py_gc_is_tracked(callback_tuple)) callback_failed=1;
    py_decref(seen);
    if(pcc_thread_owns_stopped_world() || pcc_thread_no_park_depth() || py_gc_collect()!=0)
        callback_failed=1;
    seen=py_tuple_get(callback_tuple,0);
    if(seen!=callback_child) callback_failed=1;
    py_decref(seen);
}
static PyTypeObject ProbeType={
    PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.TupleDisplaced",
    .tp_basicsize=sizeof(PyObject),
    .tp_flags=Py_TPFLAGS_DEFAULT|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_dealloc=probe_dealloc,
    .tp_new=PyType_GenericNew,
};
int main(void) {
    py_gc_init(); py_gc_disable();
    PyObject *r[1]={0}; int32_t map=1; pcc_gc_frame_enter(&map,r);
    r[0]=py_tuple_new(1);
    PyObject *old=py_list_new(0),*replacement=py_list_new(0);
    if (!r[0]||!old||!replacement) return 1;
    if (PyTuple_SetItem(r[0],0,old)||PyTuple_SetItem(r[0],0,replacement)) return 2;
    if (pcc_gc_pointer_is_managed(old)) { puts("old-owner-leaked"); return 3; }
    if (pcc_capi_refcnt(replacement)!=1) return 4;
    py_incref(replacement);
    if (PyTuple_SetItem(r[0],0,replacement)||pcc_capi_refcnt(replacement)!=1) return 5;
    PyObject *err=py_list_new(0); py_incref(err);
    if (PyTuple_SetItem(r[0],1,err)!=-1||pcc_capi_refcnt(err)!=1||!py_err_occurred()) return 6;
    py_clear_exception(); py_decref(err);
    err=py_list_new(0); py_incref(err); py_incref(r[0]);
    if (PyTuple_SetItem(r[0],0,err)!=-1||pcc_capi_refcnt(err)!=1||!py_err_occurred()) return 7;
    py_clear_exception(); py_decref(err); py_decref(r[0]);
    err=py_list_new(0); py_incref(err);
    if (PyTuple_SetItem(replacement,0,err)!=-1||pcc_capi_refcnt(err)!=1||!py_err_occurred()) return 8;
    py_clear_exception(); py_decref(err);
    PyObject *observed=py_tuple_get(r[0],0);
    if (observed!=replacement) return 9;
    py_decref(observed);
    PyObject *cycle=py_list_new(0); py_list_append(cycle,cycle);
    if (PyTuple_SetItem(r[0],0,cycle)||pcc_gc_pointer_is_managed(replacement)) return 10;
    PyObject *last=py_list_new(0);
    if (PyTuple_SetItem(r[0],0,last)) return 11;
    long long collected=py_gc_collect();
    if (collected!=1||pcc_gc_pointer_is_managed(cycle)) return 12;
    pcc_gc_store_root(&r[0],NULL);
    if (pcc_gc_pointer_is_managed(last)||py_gc_collect()!=0) return 13;
    if(PyType_Ready(&ProbeType)!=0) return 14;
    r[0]=py_tuple_new(1);
    callback_tuple=r[0];
    PyObject *probe=PyType_GenericAlloc(&ProbeType,0);
    callback_child=py_list_new(0);
    if(!probe||!callback_child||!callback_tuple) return 15;
    py_list_append(callback_child,callback_child);
    if(PyTuple_SetItem(r[0],0,probe)||PyTuple_SetItem(r[0],0,callback_child)) return 16;
    if(called!=1||callback_failed||!pcc_gc_pointer_is_managed(callback_child)) return 17;
    pcc_gc_store_root(&r[0],NULL);
    if(py_gc_collect()!=1||py_gc_collect()!=0) return 18;
    pcc_gc_frame_leave(r);
    puts("replacement, alias, rejected steals, cycle: correct"); return 0;
}
