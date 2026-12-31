"""PySys_GetObject gives a C extension every attribute of sys.

The program links sys.py because the extension writes one of its names; the
Python source does not import sys.

https://docs.python.org/3.15/c-api/sys.html#c.PySys_GetObject
"""
import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

static PyObject *value(PyObject *module, PyObject *name) {
    static const char *names[] = {
        "path", "modules", "argv", "stdout", "__stdout__", "version_info", "flags", "maxsize", "displayhook",
        "get_asyncgen_hooks", "set_asyncgen_hooks", "meta_path", "no_such_name", "__class__", NULL};
    const char *wanted = PyUnicode_AsUTF8(name);
    if (wanted == NULL) return NULL;
    for (int i = 0; names[i] != NULL; i++) {
        if (strcmp(names[i], wanted) != 0) continue;
        PyObject *found = PySys_GetObject(names[i]);  /* borrowed */
        if (PyErr_Occurred()) return NULL;
        return Py_NewRef(found == NULL ? Py_NotImplemented : found);
    }
    PyErr_SetString(PyExc_LookupError, "not in the table");
    return NULL;
}

/* The lookup neither raises nor clears an exception. */
static PyObject *pending(PyObject *module, PyObject *ignored) {
    int found = 0;
    PyErr_SetString(PyExc_ValueError, "outer");
    found += PySys_GetObject("no_such_name") != NULL;
    found += PySys_GetObject("get_asyncgen_hooks") != NULL;
    found += PySys_GetObject("path") != NULL;
    if (!PyErr_ExceptionMatches(PyExc_ValueError)) return NULL;
    PyErr_Clear();
    return PyLong_FromLong(found);
}

/* A borrowed reference stays one however often it is read. */
static PyObject *count(PyObject *module, PyObject *ignored) {
    PyObject *path = PySys_GetObject("path");
    Py_ssize_t before = Py_REFCNT(path);
    for (int i = 0; i < 1000; i++)
        if (PySys_GetObject("path") != path) return NULL;
    return PyLong_FromSsize_t(Py_REFCNT(path) - before);
}

static PyMethodDef methods[] = {
    {"value", value, METH_O, NULL},
    {"pending", pending, METH_NOARGS, NULL},
    {"count", count, METH_NOARGS, NULL},
    {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "sysvalues", NULL, -1, methods};
PyMODINIT_FUNC PyInit_sysvalues(void) { return PyModule_Create(&module); }
"""

PROGRAM = r"""
import sysvalues
from sysvalues import value


def hook(generator):
    print("first", type(generator).__name__)


async def numbers():
    yield 1


def main():
    print([type(value(name)).__name__ for name in ("path", "modules", "argv", "maxsize", "meta_path")])
    print(value("version_info")[:2], value("flags").optimize, value("flags").utf8_mode, value("maxsize") > 2 ** 40)
    print(value("no_such_name"), value("__class__"), value("stdout") is value("__stdout__"))
    print(value("modules")["sysvalues"] is sysvalues)
    value("stdout").write("written\n")
    value("displayhook")([1])
    print(tuple(value("get_asyncgen_hooks")()))
    value("set_asyncgen_hooks")(hook)
    print(value("get_asyncgen_hooks")().firstiter is hook)
    step = numbers().__anext__()
    try:
        step.send(None)
    except StopIteration as stop:
        print(stop.value)
    print(sysvalues.pending(), sysvalues.count())


main()
"""

EXPECTED = """['list', 'dict', 'list', 'int', 'list']
(3, 15) 0 1 True
NotImplemented NotImplemented True
True
written
[1]
(None, None)
True
first async_generator
1
2 0
"""


@pytest.mark.parametrize(("tokens", "expected"), (
    (b"PySys_GetObject\0version_info", ["sys"]),
    (b"_PySys_GetObject\0get_asyncgen_hooks", ["sys", "_sys_tools"]),
    (b"_PySys_GetObject\0meta_path\0modules", ["sys", "_imp"]),
    (b"PySys_GetObject\0other", []),
    (b"PyErr_Clear\0get_asyncgen_hooks", []),
), ids=("module", "tools", "import-system", "other-name", "other-function"))
def test_an_extension_that_names_a_sys_attribute_links_it(tmp_path, monkeypatch, tokens, expected):
    from pcc.frontends.python import pipeline

    entry = tmp_path / "entry.py"
    entry.write_text("import sysvalues\n")
    (tmp_path / "sysvalues.pcc_native-test.so").write_bytes(b"\0" + tokens + b"\0")
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(tmp_path))
    _, modules = pipeline._collect_multi_source_relative_closure([str(entry)], ["entry"])
    assert [name for name in modules if name in ("sys", "_sys_tools", "_imp")] == expected


@pytest.mark.integration
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "sysvalues", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_program(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "sysvalues", EXTENSION, PROGRAM, EXPECTED, {"_PySys_GetObject"},
               pcc_runtime_archive, monkeypatch)
