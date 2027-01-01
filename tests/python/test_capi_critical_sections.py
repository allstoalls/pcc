"""Critical sections and mutexes guard the data of an extension without a GIL.
https://docs.python.org/3.15/c-api/synchronization.html
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

static PyMutex shared;
static long counter;

/* The first object's section guards the counter; so does one of both objects,
 * which two threads may name in any order. */
static PyObject *nested(PyObject *module, PyObject *args) {
    PyObject *one, *two; long count;
    if (!PyArg_ParseTuple(args, "OOl", &one, &two, &count)) return NULL;
    for (long at = 0; at < count; at++) {
        Py_BEGIN_CRITICAL_SECTION(one);
        Py_BEGIN_CRITICAL_SECTION(two);
        Py_END_CRITICAL_SECTION();
        counter = counter + 1;
        Py_END_CRITICAL_SECTION();
    }
    Py_RETURN_NONE;
}
static PyObject *both(PyObject *module, PyObject *args) {
    PyObject *one, *two; long count;
    if (!PyArg_ParseTuple(args, "OOl", &one, &two, &count)) return NULL;
    for (long at = 0; at < count; at++) {
        Py_BEGIN_CRITICAL_SECTION2(one, two);
        counter = counter + 1;
        Py_END_CRITICAL_SECTION2();
    }
    Py_RETURN_NONE;
}
static PyObject *locked(PyObject *module, PyObject *count) {
    for (long at = PyLong_AsLong(count); at > 0; at--) {
        PyMutex_Lock(&shared);
        counter = counter + 1;
        PyMutex_Unlock(&shared);
    }
    Py_RETURN_NONE;
}
static PyObject *total(PyObject *module, PyObject *unused) { return PyLong_FromLong(counter); }
static PyObject *constants(PyObject *module, PyObject *value) {
    return Py_BuildValue("iiiiO", Py_IsNone(value), Py_IsTrue(value), Py_IsFalse(value), Py_Is(value, module), Py_GetConstantBorrowed(Py_CONSTANT_NONE));
}
static PyObject *new_exception(PyObject *module, PyObject *unused) {
    return PyErr_NewExceptionWithDoc("sections.Bad", "What went wrong.", PyExc_KeyError, NULL);
}
static PyMethodDef methods[] = {
    {"nested", nested, METH_VARARGS, NULL}, {"both", both, METH_VARARGS, NULL}, {"locked", locked, METH_O, NULL}, {"total", total, METH_NOARGS, NULL},
    {"constants", constants, METH_O, NULL}, {"new_exception", new_exception, METH_NOARGS, NULL}, {NULL}};
static PyModuleDef_Slot slots[] = {{Py_mod_gil, Py_MOD_GIL_NOT_USED}, {0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "sections", NULL, 0, methods, slots};
PyMODINIT_FUNC PyInit_sections(void) { return PyModuleDef_Init(&module); }
"""
PROGRAM = """
import threading
import sections

left, right = [], []


def together(functions):
    threads = [threading.Thread(target=function) for function in functions]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


COUNT = 40000
together([lambda: sections.nested(left, right, COUNT), lambda: sections.both(right, left, COUNT),
          lambda: sections.nested(left, right, COUNT), lambda: sections.both(left, right, COUNT)])
print(sections.total())
together([lambda: sections.locked(COUNT)] * 4)
print(sections.total())
print(sections.constants(None), sections.constants(True), sections.constants(False), sections.constants(sections))
Bad = sections.new_exception()
print(Bad, Bad.__doc__, Bad.__mro__[1], repr(Bad(1)))
"""
OUTPUT = """\
160000
320000
(1, 0, 0, 0, None) (0, 1, 0, 0, None) (0, 0, 1, 0, None) (0, 0, 0, 1, None)
<class 'sections.Bad'> What went wrong. <class 'KeyError'> Bad(1)
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a C compiler driver")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "sections", EXTENSION, PROGRAM, OUTPUT)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "sections", EXTENSION, PROGRAM, OUTPUT, {"_PyCriticalSection2_Begin", "_PyCriticalSection_Begin", "_PyErr_NewExceptionWithDoc", "_PyMutex_Lock"},
               pcc_runtime_archive, monkeypatch)
