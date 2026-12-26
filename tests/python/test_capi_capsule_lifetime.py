"""A C destructor is private to its capsule, even while Python examines the type.

https://docs.python.org/3.15/c-api/capsule.html#c.PyCapsule_New
"""

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native


EXTENSION = r"""
#include <Python.h>

static long item = 19;
static int drops = 0;

static void destroy(PyObject *capsule) {
    drops += PyCapsule_GetPointer(capsule, "owner.value") == &item ? 1 : 100;
}

static PyObject *make(PyObject *module, PyObject *unused) {
    PyObject *capsule = PyCapsule_New(&item, "owner.value", destroy);
    if (!capsule) return NULL;
    /* Materialize all extension slots before Python looks up attributes. */
    if (!Py_TYPE(capsule) || PyCapsule_GetDestructor(capsule) != destroy) {
        Py_DECREF(capsule);
        return NULL;
    }
    return capsule;
}

static PyObject *destroyed(PyObject *module, PyObject *unused) {
    return PyLong_FromLong(drops);
}

static PyMethodDef methods[] = {
    {"make", make, METH_NOARGS, NULL},
    {"destroyed", destroyed, METH_NOARGS, NULL},
    {NULL, NULL, 0, NULL}
};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "owners", NULL, -1, methods};
PyMODINIT_FUNC PyInit_owners(void) {
    return PyModule_Create(&module);
}
"""
PROGRAM = """
import owners
import gc


def inspect():
    value = owners.make()
    cls = type(value)
    print(cls.__name__, hasattr(value, "__del__"), hasattr(cls, "__del__"))
    print("__del__" in vars(cls), owners.destroyed())


class WithMethod:
    def __del__(self):
        pass


inspect()
gc.collect()
print(owners.destroyed())
print(WithMethod.__del__ is vars(WithMethod)["__del__"])
"""
EXPECTED = "PyCapsule False False\nFalse 0\n1\nTrue\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_callback_is_not_an_owned_class_value(tmp_path, pcc_runtime_archive, monkeypatch):
    monkeypatch.setenv("PCC_GC_REFCOUNT_PROVENANCE_PROBE", "2")
    run_native(tmp_path, "owners", EXTENSION, PROGRAM, EXPECTED,
               {"_PyCapsule_New", "_PyCapsule_GetDestructor", "_PyCapsule_GetPointer"},
               pcc_runtime_archive, monkeypatch)
