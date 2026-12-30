"""PyExc_* values passed to PyDict_SetItemString keep their Python identity.

https://docs.python.org/3.15/c-api/exceptions.html#standard-exceptions
"""

import os
from pathlib import Path
import re

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


HEADER = Path(__file__).resolve().parents[2] / "utils/fake_libc_include/Python.h"
NAMES = sorted(set(re.findall(r"\bPyExc_(\w+)\s*;", HEADER.read_text())))


def _cases():
    # NumPy publishes Exception as "error". Also check the two aliases of
    # OSError and every other data symbol exposed by the PCC header.
    for name in NAMES:
        key = "error" if name == "Exception" else "export_" + name
        yield key, name, "OSError" if name in ("IOError", "EnvironmentError") else name


EXTENSION = r"""
#include <Python.h>
static struct PyModuleDef mod = {
    PyModuleDef_HEAD_INIT, "excexports", NULL, -1, NULL
};
PyMODINIT_FUNC PyInit_excexports(void) {
    PyObject *m = PyModule_Create(&mod);
    if (!m) return NULL;
    PyObject *d = PyModule_GetDict(m);
    if (!d) goto fail;
%s
    return m;
fail:
    Py_DECREF(m);
    return NULL;
}
""" % "\n".join(
    f'    if (PyDict_SetItemString(d, "{key}", PyExc_{name}) < 0 ||\n'
    f'        PyDict_GetItemString(d, "{key}") != PyExc_{canonical}) goto fail;'
    for key, name, canonical in _cases()
)
PROGRAM = "import excexports\n" + "".join(
    f"print('{name}', excexports.{key} is {canonical})\n" for key, name, canonical in _cases()
)
EXPECTED = "".join(f"{name} True\n" for name in NAMES)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_exception_exports(tmp_path):
    run_reference(tmp_path, "excexports", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_exception_exports(tmp_path, pcc_runtime_archive, monkeypatch):
    monkeypatch.setenv("PCC_GC_REFCOUNT_PROVENANCE_PROBE", "2")
    run_native(
        tmp_path, "excexports", EXTENSION, PROGRAM, EXPECTED,
        {"_PyDict_SetItemString", "_PyExc_Exception", "_PyExc_ValueError"},
        pcc_runtime_archive, monkeypatch,
    )
