"""A C extension raises and matches the same builtin classes as Python code.

pcc's PyExc_* are addresses that the runtime maps to its classes. The map sent
SystemError, RecursionError, FloatingPointError, BufferError and the warnings
to a base class, so ``except RuntimeError`` caught a SystemError from C.
"""
from __future__ import annotations

import builtins
import os
from pathlib import Path
import re
import subprocess

import pytest

from tests.python.capi_extension_probe import NO_EXTENSION_LOADER

ROOT = Path(__file__).resolve().parents[2]
HEADER = (ROOT / "utils/fake_libc_include/Python.h").read_text(encoding="utf-8")
NAMES = sorted(set(re.findall(r"\bPyExc_(\w+)\s*;", HEADER)))
# They take more arguments than the text that PyErr_SetString passes on.
TEXT_ONLY = [name for name in NAMES if name not in ("UnicodeDecodeError", "UnicodeEncodeError", "UnicodeTranslateError")]

EXTENSION = r"""
#define PY_SSIZE_T_CLEAN
#include <Python.h>

static PyObject **classes[] = { %s NULL };

/* raised(i): raise class i with the text "message" */
static PyObject *raised(PyObject *self, PyObject *args) {
    long index;
    if (!PyArg_ParseTuple(args, "l", &index)) return NULL;
    PyErr_SetString(*classes[index], "message");
    return NULL;
}

/* matched(i): one character for each class that a raised class i matches */
static PyObject *matched(PyObject *self, PyObject *args) {
    long index;
    char result[128];
    int count = 0;
    if (!PyArg_ParseTuple(args, "l", &index)) return NULL;
    PyErr_SetString(*classes[index], "message");
    for (; classes[count] != NULL; count++)
        result[count] = PyErr_ExceptionMatches(*classes[count]) ? '1' : '0';
    PyErr_Clear();
    return PyUnicode_FromStringAndSize(result, count);
}

static PyMethodDef Methods[] = {
    {"raised", raised, METH_VARARGS, NULL}, {"matched", matched, METH_VARARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "excapi", NULL, -1, Methods};
PyMODINIT_FUNC PyInit_excapi(void) { return PyModule_Create(&module); }
""" % "".join("&PyExc_%s, " % name for name in TEXT_ONLY)

PROGRAM = """
import excapi

for index in range(%d):
    try:
        excapi.raised(index)
    except BaseException as error:
        print(type(error).__name__, error, excapi.matched(index))
""" % len(TEXT_ONLY)


def test_the_header_names_the_classes_that_were_mapped_to_a_base_class():
    assert {"SystemError", "RecursionError", "FloatingPointError", "BufferError", "Warning", "UserWarning",
            "DeprecationWarning", "RuntimeWarning", "FutureWarning", "ImportWarning"} <= set(TEXT_ONLY)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_EXTENSION_LOADER)
def test_extension_raises_and_matches_the_exact_builtin_classes(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python
    from tests.python.test_pcc_native_extension_loader import _compile_extension

    classes = [getattr(builtins, name) for name in TEXT_ONLY]
    expected = [
        "%s %s %s" % (cls.__name__, cls("message"), "".join(str(int(issubclass(cls, other))) for other in classes))
        for cls in classes]
    site = _compile_extension(tmp_path, "excapi", EXTENSION)
    main = tmp_path / "main.py"
    main.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / "main"
    environment = dict(os.environ, PCC_PACKAGE_SITE=str(site))
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PCC_PACKAGE_SITE", str(site))
        compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, env=environment)
    assert (run.returncode, run.stderr) == (0, "")
    assert run.stdout.splitlines() == expected
