"""The limited API prepends the supplied frame to the pending exception."""

import os
from pathlib import Path

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#define Py_LIMITED_API 0x030e0000
#include <Python.h>
#include <traceback.h>

static PyObject *prepend(PyObject *module, PyObject *args) {
    PyObject *exc, *frame;
    int (*append)(PyFrameObject *) = PyTraceBack_Here;
    if (!PyArg_ParseTuple(args, "OO", &exc, &frame)) return NULL;
    PyErr_SetRaisedException(Py_NewRef(exc));
    if (append((PyFrameObject *)frame) < 0) return NULL;
    if (!PyErr_Occurred()) {
        PyErr_SetString(PyExc_AssertionError, "lost raised exception");
        return NULL;
    }
    return PyErr_GetRaisedException();
}

static PyMethodDef methods[] = {
    {"prepend", prepend, METH_VARARGS, NULL},
    {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "recordframe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_recordframe(void) { return PyModule_Create(&module); }
"""

PROGRAM = """
import gc
import recordframe
import sys

class CustomError(Exception):
    pass

def original():
    raise ValueError("original")

def main():
    try:
        original()
    except ValueError as caught:
        old = caught.__traceback__
        frame = old.tb_next.tb_frame
        result = recordframe.prepend(caught, frame)
        gc.collect()
        head = caught.__traceback__
        print(result is caught, sys.exception() is caught, caught.__context__ is None)
        print(head.tb_next is old, head.tb_frame is frame, head.tb_lineno == frame.f_lineno)
        print(head.tb_lasti == frame.f_lasti, head.tb_frame.f_code.co_name)
        fresh = CustomError("fresh")
        returned = recordframe.prepend(fresh, frame)
        first = returned.__traceback__
        print(returned is fresh, first.tb_frame is frame, first.tb_next is None)
        second = recordframe.prepend(fresh, frame).__traceback__
        gc.collect()
        print(second is not first, second.tb_next is first, second.tb_frame is frame)
        print(sys.exception() is caught, fresh.__context__ is None)

main()
"""

EXPECTED = """True True True
True True True
True original
True True True
True True True
True True
"""


def test_installed_traceback_here_prototype(tmp_path):
    from pcc import build
    from pcc.package.build_exec import _materialize_pcc_capi_include, _pcc_runtime_include_dir

    include = _materialize_pcc_capi_include(tmp_path, execute=True)
    source = tmp_path / "recordframe.c"
    source.write_text(EXTENSION)
    artifact = build(source, kind="object", backend="self", use_compile_cache=False,
                     out_dir=tmp_path / "obj", include_dirs=[include, _pcc_runtime_include_dir()])
    assert Path(artifact.output_path).stat().st_size > 0


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_traceback_here_reference(tmp_path):
    run_reference(tmp_path, "recordframe", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_traceback_here(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "recordframe", EXTENSION, PROGRAM, EXPECTED,
               {"_PyTraceBack_Here"}, pcc_runtime_archive, monkeypatch)
