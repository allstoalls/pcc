"""_PyBytes_Resize, _Py_SetImmortal and the frame functions, as in CPython.

NumPy's objects name these five functions through the inline functions of the
pythoncapi_compat.h it bundles. One extension calls them, and one program
prints what it sees; CPython and a native binary must print the same.
"""
from __future__ import annotations

import os
from pathlib import Path
import platform
import subprocess
import sys
import sysconfig
import textwrap

import pytest

from tests.python.capi_extension_probe import NO_EXTENSION_LOADER

EXTENSION = r"""
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <frameobject.h>
PyAPI_FUNC(void) _Py_SetImmortal(PyObject *op);

/* new_bytes(old, new): a private bytes object, resized; new bytes are '.' */
static PyObject *new_bytes(PyObject *self, PyObject *args) {
    Py_ssize_t old, size;
    if (!PyArg_ParseTuple(args, "nn", &old, &size)) return NULL;
    PyObject *value = PyBytes_FromStringAndSize(NULL, old);
    if (value == NULL) return NULL;
    for (Py_ssize_t i = 0; i < old; i++) PyBytes_AsString(value)[i] = (char)('a' + i % 26);
    PyObject *before = value;
    if (_PyBytes_Resize(&value, size) < 0) return NULL;
    if (old == size && value != before) return PyErr_Format(PyExc_AssertionError, "moved");
    if (PyBytes_AsString(value)[size] != 0) return PyErr_Format(PyExc_AssertionError, "no NUL");
    for (Py_ssize_t i = old; i < size; i++) PyBytes_AsString(value)[i] = '.';
    return value;
}

/* resized(obj, new): resize a bytes object that the caller still holds */
static PyObject *resized(PyObject *self, PyObject *args) {
    PyObject *value;
    Py_ssize_t size;
    if (!PyArg_ParseTuple(args, "On", &value, &size)) return NULL;
    Py_INCREF(value);
    if (_PyBytes_Resize(&value, size) < 0) return NULL;
    return value;
}

/* failed(obj, new): the exception of a refused resize; the slot must be NULL */
static PyObject *failed(PyObject *self, PyObject *args) {
    PyObject *value, *type, *detail, *trace;
    Py_ssize_t size;
    if (!PyArg_ParseTuple(args, "On", &value, &size)) return NULL;
    Py_INCREF(value);
    int status = _PyBytes_Resize(&value, size);
    if (status != -1 || value != NULL) return PyErr_Format(PyExc_AssertionError, "not refused");
    PyErr_Fetch(&type, &detail, &trace);
    Py_XDECREF(detail);
    Py_XDECREF(trace);
    return type;
}

/* frames(): the co_name of each active Python frame, innermost first. An
   exception that is already set must survive the walk. */
static PyObject *frames(PyObject *self, PyObject *args) {
    PyObject *names = PyList_New(0);
    PyErr_SetString(PyExc_KeyError, "pending");
    PyFrameObject *frame = PyThreadState_GetFrame(PyThreadState_Get());
    while (frame != NULL) {
        PyCodeObject *code = PyFrame_GetCode(frame);
        PyFrameObject *back = PyFrame_GetBack(frame);
        if (!PyErr_ExceptionMatches(PyExc_KeyError)) return NULL;
        PyErr_Clear();
        PyObject *name = PyObject_GetAttrString((PyObject *)code, "co_name");
        if (name == NULL || PyList_Append(names, name) < 0) return NULL;
        Py_DECREF(name);
        Py_DECREF(code);
        Py_DECREF(frame);
        frame = back;
        PyErr_SetString(PyExc_KeyError, "pending");
    }
    if (!PyErr_ExceptionMatches(PyExc_KeyError)) return NULL;
    PyErr_Clear();
    return names;
}

static PyObject *kept;  /* a borrowed pointer, which only immortality makes safe */

static PyObject *keep(PyObject *self, PyObject *value) {
    _Py_SetImmortal(value);
    kept = value;
    return PyLong_FromLong(PyUnstable_Object_IsUniquelyReferenced(value));
}

static PyObject *get_kept(PyObject *self, PyObject *args) {
    return Py_NewRef(kept);
}

static PyMethodDef Methods[] = {
    {"new_bytes", new_bytes, METH_VARARGS, NULL}, {"resized", resized, METH_VARARGS, NULL},
    {"failed", failed, METH_VARARGS, NULL},
    {"frames", frames, METH_NOARGS, NULL}, {"keep", keep, METH_O, NULL},
    {"get_kept", get_kept, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "fiveapi", NULL, -1, Methods};
PyMODINIT_FUNC PyInit_fiveapi(void) { return PyModule_Create(&module); }
"""

PROGRAM = textwrap.dedent("""
    import gc
    import fiveapi


    class Canary:
        def __init__(self, name):
            self.name = name
            self.parts = [name, name + "!"]

        def __del__(self):
            print("finalized", self.name)


    def inner():
        return fiveapi.frames()


    class Holder:
        def method(self):
            return inner()


    def steps():
        yield fiveapi.frames()


    def make_garbage(name, immortal):
        canary = Canary(name)
        ring = [canary]
        ring.append(ring)
        canary.ring = ring
        if immortal:
            print("unique", fiveapi.keep(canary))


    print(fiveapi.new_bytes(4, 9), fiveapi.new_bytes(9, 4), fiveapi.new_bytes(3, 3))
    print(fiveapi.new_bytes(5, 0), fiveapi.new_bytes(0, 5), fiveapi.new_bytes(0, 0))
    print(len(fiveapi.new_bytes(10, 100000)), fiveapi.new_bytes(100000, 3))
    shared = b"shared bytes"
    print(fiveapi.resized(shared, 6), fiveapi.resized(shared, 14)[:12], shared)
    print(fiveapi.failed(shared, -1).__name__, fiveapi.failed("text", 2).__name__, shared)
    print(fiveapi.failed(shared, 2**63 - 1) in (MemoryError, OverflowError), shared)

    print(fiveapi.frames(), inner(), Holder().method(), next(steps()))

    make_garbage("mortal", False)
    gc.collect()
    make_garbage("immortal", True)
    for _ in range(3):
        gc.collect()
    junk = [[i] for i in range(2000)]  # reuses the memory of freed objects
    kept = fiveapi.get_kept()
    print("kept", kept.name, kept.parts, kept.ring[0] is kept, len(junk))
    del kept
    gc.collect()
    print("kept", fiveapi.get_kept().name)
""")

EXPECTED = textwrap.dedent("""\
    b'abcd.....' b'abcd' b'abc'
    b'' b'.....' b''
    100000 b'abc'
    b'shared' b'shared bytes' b'shared bytes'
    SystemError SystemError b'shared bytes'
    True b'shared bytes'
    ['<module>'] ['inner', '<module>'] ['inner', 'method', '<module>'] ['steps', '<module>']
    finalized mortal
    unique 0
    kept immortal ['immortal', 'immortal!'] True 2000
    kept immortal
    """)

ROOT = Path(__file__).resolve().parents[2]
_NO_SHARED_LINKER = (None if sys.platform == "darwin" and platform.machine() == "arm64"
                     else "pcc links shared libraries on macOS arm64 only")
_CPYTHON_INCLUDE = Path(sysconfig.get_paths()["include"])
_NO_HEADERS = None if (_CPYTHON_INCLUDE / "Python.h").exists() else "this Python has no C headers"


@pytest.mark.pcc_gate(unavailable=_NO_HEADERS)
def test_cpython_prints_the_expected_lines(tmp_path):
    source = tmp_path / "fiveapi.c"
    source.write_text(EXTENSION, encoding="utf-8")
    command = [os.environ.get("CC", "cc"), "-shared", "-fPIC", "-I", str(_CPYTHON_INCLUDE), str(source),
               "-o", str(tmp_path / "fiveapi.so")]
    if sys.platform == "darwin":
        command += ["-undefined", "dynamic_lookup"]
    subprocess.run(command, check=True, capture_output=True, text=True, timeout=60)
    main = tmp_path / "main.py"
    main.write_text(PROGRAM, encoding="utf-8")
    run = subprocess.run([sys.executable, str(main)], capture_output=True, text=True, timeout=60)
    assert (run.returncode, run.stdout, run.stderr) == (0, EXPECTED, "")


def _run_native(tmp_path, site, runtime):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "main.py"
    main.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / "main"
    environment = dict(os.environ, PCC_PACKAGE_SITE=str(site))
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PCC_PACKAGE_SITE", str(site))
        compile_python(str(main), str(binary), backend="self", runtime_archive=str(runtime))
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, env=environment)
    return run.returncode, run.stdout, run.stderr


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_EXTENSION_LOADER)
def test_native_binary_prints_the_expected_lines(tmp_path, pcc_runtime_archive):
    from tests.python.test_pcc_native_extension_loader import _compile_extension

    site = _compile_extension(tmp_path, "fiveapi", EXTENSION)
    assert _run_native(tmp_path, site, pcc_runtime_archive) == (0, EXPECTED, "")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=_NO_SHARED_LINKER)
def test_an_extension_that_pcc_compiles_and_links_prints_the_expected_lines(tmp_path, pcc_runtime_archive):
    """No other compiler or linker takes part: pcc makes the object, the
    shared library and the program that loads it."""
    from pcc.backend import macho_shared, macho_spec
    from pcc.backend.macho_exec import _libsystem_exports_symbol

    source = tmp_path / "fiveapi.c"
    source.write_text(EXTENSION, encoding="utf-8")
    product = tmp_path / "fiveapi.o"
    subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", "--no-cache", "--emit-obj", str(product),
         "--cpp-arg=-I%s" % (ROOT / "utils/fake_libc_include"), "--cpp-arg=-I%s" % (ROOT / "pcc/runtime/include"),
         str(source)], check=True, capture_output=True, text=True, timeout=120, cwd=ROOT)
    undefined = {symbol["name"] for symbol in macho_spec.parse_object(product.read_bytes()).symbols()
                 if symbol["n_type"] == macho_spec.N_EXT and symbol["n_value"] == 0}
    site = tmp_path / "site"
    site.mkdir()
    (site / "fiveapi.so").write_bytes(macho_shared.link_shared_library(
        [product.read_bytes()], target="arm64-apple-darwin", identity="fiveapi",
        host_import_symbols=sorted(name for name in undefined if not _libsystem_exports_symbol(name)),
        export_symbols=["_PyInit_fiveapi"]))
    assert _run_native(tmp_path, site, pcc_runtime_archive) == (0, EXPECTED, "")
