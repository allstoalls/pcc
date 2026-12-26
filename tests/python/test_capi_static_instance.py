"""Static extension instances have an immortal header and an exact GC identity.

https://docs.python.org/3.15/c-api/structures.html#c.PyObject_HEAD_INIT
https://docs.python.org/3.15/c-api/refcounting.html#c.Py_INCREF
"""
import os
import subprocess

from tests.owned_c_execution import compile_owned_c_with_runtime


PROBE = r'''
#include <Python.h>
#include <stdio.h>
#include <string.h>

typedef struct { PyObject_HEAD int payload; } Item;
static PyTypeObject First = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "example.First", .tp_basicsize = sizeof(Item),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, .tp_new = PyType_GenericNew,
};
static PyTypeObject Second = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "example.Second", .tp_basicsize = sizeof(Item), .tp_base = &First,
    .tp_flags = Py_TPFLAGS_DEFAULT, .tp_new = PyType_GenericNew,
};
static Item instances[] = {
    { PyObject_HEAD_INIT(&First) 11 },
    { PyObject_HEAD_INIT(&First) 12 },
    { PyObject_HEAD_INIT(&First) 13 },
};

int main(int argc, char **argv) {
    if (PyType_Ready(&Second) < 0 || PyType_Ready(&First) < 0) return 1;
    if (argc > 1) {
        /* Identical bytes outside the source image do not prove identity. */
        Item copy;
        memcpy(&copy, &instances[0], sizeof(Item));
        if (pcc_gc_pointer_is_managed((PyObject *)&copy)) return 2;
        if (argv[1][0] == 'c') Py_INCREF((PyObject *)&copy);
        else py_incref((PyObject *)&copy);
        if (pcc_gc_pointer_is_managed((PyObject *)&copy)) return 3;
        return 0;
    }
    for (int i = 0; i < 3; ++i) {
        PyObject *o = (PyObject *)&instances[i];
        if (i == 1 && Py_TYPE(o) != &First) return 4;
        if (i == 2) Py_SET_TYPE(o, &Second);
        Py_ssize_t before = Py_REFCNT(o);
        Py_INCREF(o);
        if (Py_REFCNT(o) != before) return 5;
        if (!pcc_gc_pointer_is_managed(o)) return 6;
        if (Py_TYPE(o) != (i == 2 ? &Second : &First)) return 7;
        Py_SET_TYPE(o, &Second);
        Py_DECREF(o);
        if (Py_TYPE(o) != &Second || Py_REFCNT(o) != before) return 8;
        if (instances[i].payload != 11+i) return 9;
    }
    PyObject *heap = PyType_GenericNew(&First, NULL, NULL);
    if (!heap || Py_REFCNT(heap) != 1) return 10;
    Py_INCREF(heap);
    if (Py_REFCNT(heap) != 2) return 11;
    Py_DECREF(heap);
    Py_DECREF(heap);
    PyType_Slot slots[] = {{0, NULL}};
    PyType_Spec spec = {"example.Heap", sizeof(Item), 0, Py_TPFLAGS_DEFAULT, slots};
    PyObject *from_spec = PyType_FromSpec(&spec);
    if (!from_spec || !pcc_gc_pointer_is_managed(from_spec)) return 12;
    Py_DECREF(from_spec);

    /* A failure before the type tag is assigned must retire only the
       address that this call inserted, leaving no stale heap entry. */
    PyTypeObject invalid = {0};
    invalid.tp_flags = Py_TPFLAGS_HEAPTYPE;
    invalid.tp_name = "example.Invalid";
    PyObject *wrong = PyLong_FromLong(7);
    invalid.tp_bases = PyTuple_Pack(1, wrong);
    Py_DECREF(wrong);
    if (PyType_Ready(&invalid) >= 0 || !PyErr_Occurred()) return 13;
    PyErr_Clear();
    if (pcc_gc_pointer_is_managed((PyObject *)&invalid)) return 14;
    if (pcc_gc_pointer_register((PyObject *)&invalid) != 1) return 15;
    if (PyType_Ready(&invalid) >= 0 || !PyErr_Occurred()) return 16;
    PyErr_Clear();
    if (!pcc_gc_pointer_is_managed((PyObject *)&invalid)) return 17;
    pcc_gc_pointer_unregister((PyObject *)&invalid);
    Py_DECREF(invalid.tp_bases);
    puts("static and heap");
    return 0;
}
'''


def test_static_instance_identity_before_type_lookup(tmp_path, pcc_runtime_archive):
    source = tmp_path / "instances.c"
    source.write_text(PROBE)
    binary = compile_owned_c_with_runtime(source, tmp_path / "instances", runtime_archive=pcc_runtime_archive)
    for mode in ("2", "0"):
        env = dict(os.environ, PCC_GC_REFCOUNT_PROVENANCE_PROBE=mode, PATH="/nonexistent")
        run = subprocess.run([str(binary)], env=env, capture_output=True, text=True, timeout=20)
        assert (run.returncode, run.stdout, run.stderr) == (0, "static and heap\n", ""), mode
    env["PCC_GC_REFCOUNT_PROVENANCE_PROBE"] = "2"
    for method in ("capi", "raw"):
        fake = subprocess.run([str(binary), method], env=env, capture_output=True, text=True, timeout=20)
        assert fake.returncode == 0 and not fake.stdout
        assert "refcount operation on an unmanaged pointer" in fake.stderr
