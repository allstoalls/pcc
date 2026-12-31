"""Several bases for a type made from a PyType_Spec.

``tp_base`` is the base whose storage the instances extend, wherever it stands
in the tuple, and the type's MRO is the C3 order of all of them.

https://docs.python.org/3.15/c-api/type.html#c.PyType_FromSpecWithBases
"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
typedef struct { PyObject_HEAD long left; } Left;
typedef struct { PyObject_HEAD long right; } Right;
static PyObject *left(PyObject *o, PyObject *u) { return PyLong_FromLong(((Left *)o)->left++); }
static PyObject *right(PyObject *o, PyObject *u) { return PyLong_FromLong(((Right *)o)->right++); }
static PyObject *who(PyObject *o, PyObject *u) { return PyUnicode_FromString("mixin"); }
static PyMethodDef left_methods[] = {{"left", left, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyMethodDef right_methods[] = {{"right", right, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyMethodDef mixin_methods[] = {{"who", who, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyType_Slot left_slots[] = {{Py_tp_methods, left_methods}, {0, NULL}};
static PyType_Slot right_slots[] = {{Py_tp_methods, right_methods}, {0, NULL}};
static PyType_Slot mixin_slots[] = {{Py_tp_methods, mixin_methods}, {0, NULL}};
static PyType_Slot none[] = {{0, NULL}};
#define FLAGS (Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE)
static PyType_Spec left_spec = {"bases.Left", sizeof(Left), 0, FLAGS, left_slots};
static PyType_Spec right_spec = {"bases.Right", sizeof(Right), 0, FLAGS, right_slots};
static PyType_Spec mixin_spec = {"bases.Mixin", sizeof(PyObject), 0, FLAGS, mixin_slots};
static PyObject *join(PyObject *module, PyObject *bases) {
    PyType_Spec spec = {"bases.Joined", 0, 0, FLAGS, none};
    return PyType_FromSpecWithBases(&spec, bases);
}
static PyMethodDef methods[] = {{"join", join, METH_O, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "bases", NULL, -1, methods};
PyMODINIT_FUNC PyInit_bases(void) {
    PyObject *m = PyModule_Create(&module);
    if (!m) return NULL;
    if (PyModule_AddObject(m, "Left", PyType_FromSpec(&left_spec)) < 0
        || PyModule_AddObject(m, "Right", PyType_FromSpec(&right_spec)) < 0
        || PyModule_AddObject(m, "Mixin", PyType_FromSpec(&mixin_spec)) < 0) { Py_DECREF(m); return NULL; }
    return m;
}
"""
PROGRAM = """
from bases import Left, Right, Mixin, join

for bases in ((Mixin, Left), (Left, Mixin), (Right,), (Mixin, KeyError, ValueError), (OSError, Mixin)):
    made = join(bases)
    print([base.__name__ for base in made.__mro__], made.__bases__ == bases, made.__base__.__name__)
both = join((Mixin, Left))()
print(both.who(), both.left(), both.left(), isinstance(both, Left), isinstance(both, Mixin))
for bases in ((Left, Right), (int, Left), (KeyError, OSError), (Mixin, 3), (object, Mixin)):
    try:
        print(join(bases).__mro__)
    except TypeError as error:
        print("TypeError", error)
class Low(join((Mixin, Left))):
    pass
print(Low().who(), Low().left(), [base.__name__ for base in Low.__mro__])
"""
EXPECTED = """
['Joined', 'Mixin', 'Left', 'object'] True Left
['Joined', 'Left', 'Mixin', 'object'] True Left
['Joined', 'Right', 'object'] True Right
['Joined', 'Mixin', 'KeyError', 'LookupError', 'ValueError', 'Exception', 'BaseException', 'object'] True KeyError
['Joined', 'OSError', 'Exception', 'BaseException', 'Mixin', 'object'] True OSError
mixin 0 1 True True
TypeError multiple bases have instance lay-out conflict
TypeError multiple bases have instance lay-out conflict
(<class 'bases.Joined'>, <class 'KeyError'>, <class 'LookupError'>, <class 'OSError'>, <class 'Exception'>, <class 'BaseException'>, <class 'object'>)
TypeError bases must be types; got 'int'
TypeError Cannot create a consistent method resolution order (MRO) for bases object, Mixin
mixin 0 ['Low', 'Joined', 'Mixin', 'Left', 'object']
""".lstrip()


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "bases", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "bases", EXTENSION, PROGRAM, EXPECTED, {"_PyType_FromSpecWithBases"},
               pcc_runtime_archive, monkeypatch)
