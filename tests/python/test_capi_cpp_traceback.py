"""Read an exception's frames from a C++ extension while a second error is pending."""
import pytest

from tests.python.capi_extension_probe import NO_EXTENSION_LOADER, extension_library, run_probe


EXTENSION = r"""
#include <Python.h>
#include <frameobject.h>

static PyObject *inspect_trace(PyObject *self, PyObject *value) {
    PyTracebackObject *tb = reinterpret_cast<PyTracebackObject *>(value);
    if (!PyTraceBack_Check(value)) return PyErr_Format(PyExc_TypeError, "expected a traceback");
    PyErr_SetString(PyExc_KeyError, "pending");
    PyObject *pending = PyErr_Occurred();
    while (tb->tb_next) tb = tb->tb_next;
    PyFrameObject *frame = tb->tb_frame;
    PyCodeObject *code = PyFrame_GetCode(frame);
    if (code == NULL) return NULL;
    int line = PyFrame_GetLineNumber(frame);
    PyObject *filename = code->co_filename;
    PyObject *name = code->co_name;
    int arguments = code->co_argcount;
    if (PyErr_Occurred() != pending) {
        Py_DECREF(code);
        return PyErr_Format(PyExc_ValueError, "lost the pending exception");
    }
    PyErr_Clear();
    PyObject *result = Py_BuildValue("OOii", filename, name, line, arguments);
    Py_DECREF(code);
    return result;
}
static PyMethodDef methods[] = {
    {"inspect_trace", inspect_trace, METH_O, NULL},
    {NULL, NULL, 0, NULL}
};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "traceview", NULL, -1, methods};
PyMODINIT_FUNC PyInit_traceview() { return PyModule_Create(&module); }
"""

PROGRAM = """import traceview
def failure(reason):
    raise ValueError(reason)
try:
    failure("deliberate")
except ValueError as error:
    trace = error.__traceback__
    assert trace.tb_next is not None
    while trace.tb_next is not None:
        trace = trace.tb_next
    frame = trace.tb_frame
    expected = (frame.f_code.co_filename, "failure", frame.f_lineno, frame.f_code.co_argcount)
    for i in range(3):
        actual = traceview.inspect_trace(error.__traceback__)
        assert actual == expected, (actual, expected)
    print("trace read")
"""


def make_extension(tmp_path, pcc_runtime_archive):
    source = tmp_path / "traceview.cpp"
    source.write_text(EXTENSION)
    return extension_library(source, "traceview", {"_PyFrame_GetCode", "_PyObject_GetAttrString"},
                             pcc_runtime_archive, tmp_path)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_EXTENSION_LOADER)
def test_read_cpp_traceback(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    site = tmp_path / "site"
    site.mkdir()
    (site / "traceview.so").write_bytes(make_extension(tmp_path, pcc_runtime_archive))
    main, binary = tmp_path / "main.py", tmp_path / "main"
    main.write_text(PROGRAM)
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(site))
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run_probe([str(binary)], tmp_path, "trace read\n")
