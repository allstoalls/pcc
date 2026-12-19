"""PyErr_WarnEx and PyErr_WarnFormat share compiled warnings filters.

https://docs.python.org/3.15/c-api/exceptions.html#c.PyErr_WarnEx
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

static PyObject *emit(PyObject *self, PyObject *args) {
    if (PyErr_WarnEx(PyExc_RuntimeWarning, "invalid value", 1) < 0) return NULL;
    if (PyErr_WarnFormat(PyExc_FutureWarning, 1, "axis %d: %s", 3, "deprecated") < 0) return NULL;
    if (PyErr_WarnEx(NULL, "default category", 1) < 0) return NULL;
    return PyLong_FromLong(42);
}

static PyMethodDef methods[] = {
    {"emit", emit, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "warnprobe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_warnprobe(void) { return PyModule_Create(&module); }
"""
PROGRAM = """
import warnings
import warnprobe

with warnings.catch_warnings(record=True) as log:
    warnings.simplefilter("always")
    print(warnprobe.emit())
    print(len(log))
    for record in log:
        print(record.category.__name__, str(record.message))
    warnings.simplefilter("ignore", RuntimeWarning)
    warnings.simplefilter("error", FutureWarning)
    try:
        warnprobe.emit()
    except FutureWarning as exc:
        print("raised", str(exc))
    print(len(log))
with warnings.catch_warnings(record=True) as second:
    warnings.simplefilter("ignore")
    print(warnprobe.emit(), len(second))
"""
EXPECTED = """42
3
RuntimeWarning invalid value
FutureWarning axis 3: deprecated
RuntimeWarning default category
raised axis 3: deprecated
3
42 0
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_warning_reference(tmp_path):
    run_reference(tmp_path, "warnprobe", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_warning_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "warnprobe", EXTENSION, PROGRAM, EXPECTED,
               {"_PyErr_WarnEx", "_PyErr_WarnFormat"}, pcc_runtime_archive, monkeypatch)
