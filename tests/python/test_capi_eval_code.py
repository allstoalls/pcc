"""Execute reusable source code through the stable C API and the owned parser."""
import os
from pathlib import Path

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#define Py_LIMITED_API 0x030e0000
#include <Python.h>
#include <compile.h>
#include <pythonrun.h>
#include <ceval.h>
#include <traceback.h>

static PyObject *build_code(PyObject *module, PyObject *args) {
    const char *source, *filename;
    int start;
    PyObject *(*compile)(const char *, const char *, int) = Py_CompileString;
    if (!PyArg_ParseTuple(args, "ssi", &source, &filename, &start)) return NULL;
    return compile(source, filename, start);
}

static PyObject *run_code(PyObject *module, PyObject *args) {
    PyObject *code, *globals, *locals;
    PyObject *(*evaluate)(PyObject *, PyObject *, PyObject *) = PyEval_EvalCode;
    if (!PyArg_ParseTuple(args, "OOO", &code, &globals, &locals)) return NULL;
    return evaluate(code, globals, locals == Py_None ? NULL : locals);
}

static PyObject *frame_reader(PyObject *module, PyObject *ignored) {
    PyObject *reader;
    PyErr_SetString(PyExc_ValueError, "outer");
    reader = PySys_GetObject("_getframe");
    if (!PyErr_ExceptionMatches(PyExc_ValueError)) {
        PyErr_SetString(PyExc_AssertionError, "lookup lost pending error");
        return NULL;
    }
    PyErr_Clear();
    if (reader == NULL) {
        PyErr_SetString(PyExc_AssertionError, "missing frame reader");
        return NULL;
    }
    return Py_NewRef(reader);
}

static PyObject *record(PyObject *module, PyObject *args) {
    PyObject *error, *frame;
    if (!PyArg_ParseTuple(args, "OO", &error, &frame)) return NULL;
    PyErr_SetRaisedException(Py_NewRef(error));
    if (PyTraceBack_Here((PyFrameObject *)frame) < 0) return NULL;
    return PyErr_GetRaisedException();
}

static PyMethodDef methods[] = {
    {"compile", build_code, METH_VARARGS, NULL},
    {"evaluate", run_code, METH_VARARGS, NULL},
    {"frame_reader", frame_reader, METH_NOARGS, NULL},
    {"record", record, METH_VARARGS, NULL},
    {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "ownedcode", NULL, -1, methods};
PyMODINIT_FUNC PyInit_ownedcode(void) { return PyModule_Create(&module); }
"""

PROGRAM = r"""
import gc
import ownedcode

def main():
    values = {"x": 6, "y": 100}
    local = {"y": 4}
    expr = ownedcode.compile("x * y + len([x])", "math.py", 258)
    print(ownedcode.evaluate(expr, values, local))
    local["y"] = 7
    print(ownedcode.evaluate(expr, values, local), ownedcode.evaluate(expr, values, None))
    write = ownedcode.compile("answer = x + y", "write.py", 257)
    print(ownedcode.evaluate(write, values, local), local["answer"], sorted(values))
    try:
        ownedcode.evaluate(expr, {}, {})
    except NameError:
        print("missing")
    try:
        ownedcode.compile("1 +", "bad.py", 258)
    except SyntaxError:
        print("syntax")
    reader = ownedcode.frame_reader()
    gc.collect()
    print(reader is ownedcode.frame_reader())
    base = ownedcode.compile("capture()", "demo.pyx", 258)
    code = base.replace(co_firstlineno=731, co_name="handler")
    print(base.co_name, base.co_firstlineno, code.co_qualname)
    def compute():
        gc.collect()
        return 19
    print(ownedcode.evaluate(code, {}, {"capture": compute}))
    namespace = {"capture": reader}
    frame = ownedcode.evaluate(code, values, namespace)
    gc.collect()
    print(frame.f_code is code, frame.f_globals is values, frame.f_locals is namespace)
    error = ValueError("raised")
    print(ownedcode.record(error, frame) is error)
    tb = error.__traceback__
    print(tb.tb_frame is frame, tb.tb_next is None, tb.tb_lineno)
    print(tb.tb_frame.f_code.co_filename, tb.tb_frame.f_code.co_name)

main()
"""

EXPECTED = """25
43 601
None 13 ['x', 'y']
missing
syntax
True
<module> 1 <module>
19
True True True
True
True True 731
demo.pyx handler
"""


@pytest.mark.parametrize(("tokens", "expected"), (
    (b"Py_CompileString", 1),
    (b"_PyEval_EvalCode", 1),
    (b"_Py_CompileString\0PyEval_EvalCode", 1),
    (b"_PySys_GetObject\0_getframe", 1),
    (b"PySys_GetObject\0flags", 0),
    (b"Py_CompileStringExFlags\0PyEval_EvalCodeEx", 0),
))
def test_capi_eval_dependencies(tmp_path, monkeypatch, tokens, expected):
    from pcc.frontends.python import pipeline

    entry = tmp_path / "entry.py"
    entry.write_text("import ownedcode\n")
    (tmp_path / "ownedcode.pcc_native-test.so").write_bytes(b"\0" + tokens + b"\0")
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(tmp_path))
    _, modules = pipeline._collect_multi_source_relative_closure([str(entry)], ["entry"])
    assert modules.count("_pcc_eval") == expected
    # The next pass expands mandatory parser providers, even for a
    # nonrecursive build. The import scan above only selects the port.
    _, modules = pipeline._prepare_multi_source_compile_closure(
        [str(entry)], ["entry"], recursive_stdlib=False, ir_scaffold_mode="on",
    )
    assert modules.count("_pcc_eval") == expected
    assert modules.count("pcc.frontends.python.py_parse") == expected


def test_installed_compile_and_eval_prototypes(tmp_path):
    from pcc import build
    from pcc.package.build_exec import _materialize_pcc_capi_include, _pcc_runtime_include_dir

    include = _materialize_pcc_capi_include(tmp_path, execute=True)
    source = tmp_path / "ownedcode.c"
    source.write_text(EXTENSION)
    artifact = build(source, kind="object", backend="self", use_compile_cache=False,
                     out_dir=tmp_path / "obj", include_dirs=[include, _pcc_runtime_include_dir()])
    assert Path(artifact.output_path).stat().st_size > 0


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_compile_and_eval_reference(tmp_path):
    run_reference(tmp_path, "ownedcode", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_compile_and_eval(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "ownedcode", EXTENSION, PROGRAM, EXPECTED, {
        "_Py_CompileString", "_PyEval_EvalCode", "_PySys_GetObject", "_PyTraceBack_Here",
    }, pcc_runtime_archive, monkeypatch)
