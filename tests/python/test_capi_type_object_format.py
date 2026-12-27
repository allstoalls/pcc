"""format() of a C extension's type uses type's __format__, not the one of its instances.

``f"{numpy.float32}"`` called numpy.generic.__format__ without an instance and
raised TypeError.
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference

EXTENSION = r"""
#include <Python.h>

static PyObject *format(PyObject *self, PyObject *spec) {
    return PyUnicode_FromFormat("instance %U", spec);
}

static PyMethodDef type_methods[] = {{"__format__", format, METH_O, NULL}, {NULL, NULL, 0, NULL}};
static PyTypeObject with_format = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "typeformat.With", .tp_basicsize = sizeof(PyObject),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
    .tp_methods = type_methods, .tp_new = PyType_GenericNew,
};
static PyTypeObject without = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "typeformat.Without", .tp_basicsize = sizeof(PyObject), .tp_flags = Py_TPFLAGS_DEFAULT,
    .tp_new = PyType_GenericNew,
};
static PyModuleDef definition = {PyModuleDef_HEAD_INIT, "typeformat", NULL, -1, NULL};
PyMODINIT_FUNC PyInit_typeformat(void) {
    PyObject *module = PyModule_Create(&definition);
    if (module == NULL || PyModule_AddType(module, &with_format) < 0 || PyModule_AddType(module, &without) < 0)
        return NULL;
    return module;
}
"""
PROGRAM = '''from typeformat import With, Without


class Derived(With):
    pass


for cls in (With, Without, Derived):
    print(f"{cls}", format(cls), "{}".format(cls), "{!r}".format(cls), "%s" % cls)
    try:
        print(format(cls, ">40"))
    except TypeError as error:
        print(error)
print(format(With(), ">4"), f"{With()}", f"{Derived():x}")
print(f"{None}", f"{int}", f"{type}")
'''
EXPECTED = """<class 'typeformat.With'> <class 'typeformat.With'> <class 'typeformat.With'> <class 'typeformat.With'> <class 'typeformat.With'>
unsupported format string passed to type.__format__
<class 'typeformat.Without'> <class 'typeformat.Without'> <class 'typeformat.Without'> <class 'typeformat.Without'> <class 'typeformat.Without'>
unsupported format string passed to type.__format__
<class '__main__.Derived'> <class '__main__.Derived'> <class '__main__.Derived'> <class '__main__.Derived'> <class '__main__.Derived'>
unsupported format string passed to type.__format__
instance >4 instance  instance x
None <class 'int'> <class 'type'>
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_formats_a_type_object(tmp_path):
    run_reference(tmp_path, "typeformat", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_formats_a_type_object(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "typeformat", EXTENSION, PROGRAM, EXPECTED, {"_PyModule_AddType"},
               pcc_runtime_archive, monkeypatch)
