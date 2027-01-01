"""What the C API returns when a method of the object raises or answers wrongly.
https://docs.python.org/3/c-api/object.html
https://docs.python.org/3/c-api/number.html
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
static PyObject *report(PyObject *list, const char *name, long long value) {
    PyObject *type = NULL, *entry;
    PyObject *error = PyErr_GetRaisedException();
    if (error) type = PyObject_GetAttrString((PyObject *)Py_TYPE(error), "__name__");
    entry = Py_BuildValue("(sLO)", name, value, type ? type : Py_None);
    PyList_Append(list, entry);
    Py_XDECREF(entry); Py_XDECREF(type); Py_XDECREF(error);
    return list;
}
#define R(call) report(list, #call, (long long)(call))
static PyObject *probe(PyObject *self, PyObject *args) {
    PyObject *o, *one = PyLong_FromLong(1), *list = PyList_New(0), *out = NULL;
    PyObject *dict = PyDict_New(), *set = PySet_New(NULL), *seq = PyList_New(0), *key = PyUnicode_FromString("k");
    if (!PyArg_ParseTuple(args, "O", &o)) return NULL;
    PyList_Append(seq, one); PyDict_SetItem(dict, one, one); PySet_Add(set, one);
    R(PyObject_Hash(o)); R(PyObject_Size(o)); R(PyObject_LengthHint(o, 5)); R(PyLong_AsUnsignedLongMask(o)); R(PyObject_ASCII(o)); { PyObject *seq = PyList_New(0); R(PyList_Extend(seq, o)); Py_DECREF(seq); } R(PyObject_IsTrue(o)); R(PyObject_Not(o));
    R(PyObject_RichCompareBool(o, one, Py_EQ)); R(PyObject_RichCompareBool(o, one, Py_LT)); R(PyObject_RichCompare(o, one, Py_EQ));
    R(PySequence_Contains(o, one)); R(PySequence_Contains(seq, o)); R(PySequence_Size(o)); R(PyMapping_Size(o));
    R(PyObject_IsInstance(one, o)); R(PyObject_IsSubclass((PyObject *)&PyLong_Type, o));
    R(PyNumber_AsSsize_t(o, NULL)); R(PyNumber_AsSsize_t(o, PyExc_OverflowError)); R(PyLong_AsLong(o)); R(PyLong_AsLongLong(o));
    R(PyLong_AsUnsignedLong(o)); R(PyLong_AsUnsignedLongLong(o)); R(PyLong_AsSsize_t(o)); R(PyLong_AsSize_t(o)); R(PyLong_AsDouble(o));
    R(PyFloat_AsDouble(o)); R(PyLong_AsUnsignedLongLongMask(o));
    R(PyObject_SetAttrString(o, "k", one)); R(PyObject_DelAttrString(o, "k")); R(PyObject_SetItem(o, one, one)); R(PyObject_DelItem(o, one));
    R(PyObject_HasAttrStringWithError(o, "k")); out = one; R(PyObject_GetOptionalAttr(o, key, &out)); R(out == NULL);
    out = one; R(PyMapping_GetOptionalItem(o, one, &out)); R(out == NULL);
    R(PyMapping_HasKeyWithError(o, one)); R(PyMapping_HasKeyStringWithError(o, "k"));
    R(PyDict_Contains(dict, o)); R(PyDict_SetItem(dict, o, one)); R(PyDict_DelItem(dict, o)); out = one; R(PyDict_GetItemRef(dict, o, &out)); R(out == NULL);
    R(PyDict_GetItemWithError(dict, o)); R(PyDict_Update(dict, o)); out = one; R(PyDict_SetDefaultRef(dict, o, one, &out)); R(out == NULL); out = one; R(PyDict_Pop(dict, o, &out)); R(out == NULL);
    R(PySet_Add(set, o)); R(PySet_Contains(set, o)); R(PySet_Discard(set, o));
    R(PyObject_GetIter(o)); R(PyObject_Str(o)); R(PyObject_Repr(o)); R(PyObject_GetItem(o, one)); R(PyObject_GetAttrString(o, "k"));
    R(PyNumber_Long(o)); R(PyNumber_Float(o)); R(PyNumber_Index(o)); R(PyNumber_Add(o, one)); R(PyNumber_Negative(o)); R(PyNumber_Power(o, one, Py_None));
    R(PySequence_List(o)); R(PySequence_Tuple(o)); R(PySequence_Fast(o, "no")); R(PySequence_GetItem(o, 0)); R(PySequence_SetItem(o, 0, one)); R(PySequence_DelItem(o, 0));
    R(PyObject_CallNoArgs(o)); R(PyCallable_Check(o)); R(PyObject_Bytes(o)); R(PyObject_Format(o, NULL));
    R(PyIter_Check(o)); out = one; R(PyObject_GetOptionalAttrString(o, "k", &out)); R(PyList_Size(seq)); R(PyDict_Size(dict)); R(PySet_Size(set));
    return list;
}
static PyMethodDef methods[] = {{"probe", probe, METH_VARARGS, NULL}, {NULL}};
static struct PyModuleDef module = {PyModuleDef_HEAD_INIT, "er", NULL, -1, methods};
PyMODINIT_FUNC PyInit_er(void) { return PyModule_Create(&module); }
"""
PROGRAM = """
import er
def bad(name):
    def method(self, *args):
        raise KeyError(name)
    return method
names = '''__hash__ __len__ __length_hint__ __bool__ __eq__ __lt__ __contains__ __instancecheck__ __subclasscheck__ __index__ __int__
__float__ __setattr__ __delattr__ __setitem__ __delitem__ __getattr__ __getitem__ __iter__ __str__ __repr__ __add__ __neg__ __pow__ __call__
__bytes__ __format__ keys'''.split()
All = type('All', (), {n: bad(n) for n in names})
for name, value, error in er.probe(All()):
    print(name, value if error is None or value in (0, -1) else 'value', error)
class Plain:
    pass
print('plain')
for name, value, error in er.probe(Plain()):
    print(name, value if -9 < value < 9 else 'value', error)
class NoHash:
    __hash__ = None
    def __len__(self): return -3
    def __bool__(self): return 3
    def __index__(self): return 'x'
    def __float__(self): return 1
    def __iter__(self): return 5
    def __str__(self): return 5
    def __repr__(self): return None
    def __length_hint__(self): return 'x'
    def __contains__(self, x): return []
print('wrong')
for name, value, error in er.probe(NoHash()):
    print(name, value if -9 < value < 9 else 'value', error)
"""
OUTPUT = """\
PyObject_Hash(o) -1 KeyError
PyObject_Size(o) -1 KeyError
PyObject_LengthHint(o, 5) -1 KeyError
PyLong_AsUnsignedLongMask(o) -1 KeyError
PyObject_ASCII(o) 0 KeyError
PyList_Extend(seq, o) -1 KeyError
PyObject_IsTrue(o) -1 KeyError
PyObject_Not(o) -1 KeyError
PyObject_RichCompareBool(o, one, Py_EQ) -1 KeyError
PyObject_RichCompareBool(o, one, Py_LT) -1 KeyError
PyObject_RichCompare(o, one, Py_EQ) 0 KeyError
PySequence_Contains(o, one) -1 KeyError
PySequence_Contains(seq, o) -1 KeyError
PySequence_Size(o) -1 KeyError
PyMapping_Size(o) -1 KeyError
PyObject_IsInstance(one, o) -1 KeyError
PyObject_IsSubclass((PyObject *)&PyLong_Type, o) -1 KeyError
PyNumber_AsSsize_t(o, NULL) -1 KeyError
PyNumber_AsSsize_t(o, PyExc_OverflowError) -1 KeyError
PyLong_AsLong(o) -1 KeyError
PyLong_AsLongLong(o) -1 KeyError
PyLong_AsUnsignedLong(o) -1 TypeError
PyLong_AsUnsignedLongLong(o) -1 TypeError
PyLong_AsSsize_t(o) -1 TypeError
PyLong_AsSize_t(o) -1 TypeError
PyLong_AsDouble(o) -1 TypeError
PyFloat_AsDouble(o) -1 KeyError
PyLong_AsUnsignedLongLongMask(o) -1 KeyError
PyObject_SetAttrString(o, "k", one) -1 KeyError
PyObject_DelAttrString(o, "k") -1 KeyError
PyObject_SetItem(o, one, one) -1 KeyError
PyObject_DelItem(o, one) -1 KeyError
PyObject_HasAttrStringWithError(o, "k") -1 KeyError
PyObject_GetOptionalAttr(o, key, &out) -1 KeyError
out == NULL 1 None
PyMapping_GetOptionalItem(o, one, &out) 0 None
out == NULL 1 None
PyMapping_HasKeyWithError(o, one) 0 None
PyMapping_HasKeyStringWithError(o, "k") 0 None
PyDict_Contains(dict, o) -1 KeyError
PyDict_SetItem(dict, o, one) -1 KeyError
PyDict_DelItem(dict, o) -1 KeyError
PyDict_GetItemRef(dict, o, &out) -1 KeyError
out == NULL 1 None
PyDict_GetItemWithError(dict, o) 0 KeyError
PyDict_Update(dict, o) -1 KeyError
PyDict_SetDefaultRef(dict, o, one, &out) -1 KeyError
out == NULL 1 None
PyDict_Pop(dict, o, &out) -1 KeyError
out == NULL 1 None
PySet_Add(set, o) -1 KeyError
PySet_Contains(set, o) -1 KeyError
PySet_Discard(set, o) -1 KeyError
PyObject_GetIter(o) 0 KeyError
PyObject_Str(o) 0 KeyError
PyObject_Repr(o) 0 KeyError
PyObject_GetItem(o, one) 0 KeyError
PyObject_GetAttrString(o, "k") 0 KeyError
PyNumber_Long(o) 0 KeyError
PyNumber_Float(o) 0 KeyError
PyNumber_Index(o) 0 KeyError
PyNumber_Add(o, one) 0 KeyError
PyNumber_Negative(o) 0 KeyError
PyNumber_Power(o, one, Py_None) 0 KeyError
PySequence_List(o) 0 KeyError
PySequence_Tuple(o) 0 KeyError
PySequence_Fast(o, "no") 0 KeyError
PySequence_GetItem(o, 0) 0 KeyError
PySequence_SetItem(o, 0, one) -1 KeyError
PySequence_DelItem(o, 0) -1 KeyError
PyObject_CallNoArgs(o) 0 KeyError
PyCallable_Check(o) 1 None
PyObject_Bytes(o) 0 KeyError
PyObject_Format(o, NULL) 0 KeyError
PyIter_Check(o) 0 None
PyObject_GetOptionalAttrString(o, "k", &out) -1 KeyError
PyList_Size(seq) 1 None
PyDict_Size(dict) 1 None
PySet_Size(set) 1 None
plain
PyObject_Hash(o) value None
PyObject_Size(o) -1 TypeError
PyObject_LengthHint(o, 5) 5 None
PyLong_AsUnsignedLongMask(o) -1 TypeError
PyObject_ASCII(o) value None
PyList_Extend(seq, o) -1 TypeError
PyObject_IsTrue(o) 1 None
PyObject_Not(o) 0 None
PyObject_RichCompareBool(o, one, Py_EQ) 0 None
PyObject_RichCompareBool(o, one, Py_LT) -1 TypeError
PyObject_RichCompare(o, one, Py_EQ) value None
PySequence_Contains(o, one) -1 TypeError
PySequence_Contains(seq, o) 0 None
PySequence_Size(o) -1 TypeError
PyMapping_Size(o) -1 TypeError
PyObject_IsInstance(one, o) -1 TypeError
PyObject_IsSubclass((PyObject *)&PyLong_Type, o) -1 TypeError
PyNumber_AsSsize_t(o, NULL) -1 TypeError
PyNumber_AsSsize_t(o, PyExc_OverflowError) -1 TypeError
PyLong_AsLong(o) -1 TypeError
PyLong_AsLongLong(o) -1 TypeError
PyLong_AsUnsignedLong(o) -1 TypeError
PyLong_AsUnsignedLongLong(o) -1 TypeError
PyLong_AsSsize_t(o) -1 TypeError
PyLong_AsSize_t(o) -1 TypeError
PyLong_AsDouble(o) -1 TypeError
PyFloat_AsDouble(o) -1 TypeError
PyLong_AsUnsignedLongLongMask(o) -1 TypeError
PyObject_SetAttrString(o, "k", one) 0 None
PyObject_DelAttrString(o, "k") 0 None
PyObject_SetItem(o, one, one) -1 TypeError
PyObject_DelItem(o, one) -1 TypeError
PyObject_HasAttrStringWithError(o, "k") 0 None
PyObject_GetOptionalAttr(o, key, &out) 0 None
out == NULL 1 None
PyMapping_GetOptionalItem(o, one, &out) -1 TypeError
out == NULL 1 None
PyMapping_HasKeyWithError(o, one) -1 TypeError
PyMapping_HasKeyStringWithError(o, "k") -1 TypeError
PyDict_Contains(dict, o) 0 None
PyDict_SetItem(dict, o, one) 0 None
PyDict_DelItem(dict, o) 0 None
PyDict_GetItemRef(dict, o, &out) 0 None
out == NULL 1 None
PyDict_GetItemWithError(dict, o) 0 None
PyDict_Update(dict, o) -1 AttributeError
PyDict_SetDefaultRef(dict, o, one, &out) 0 None
out == NULL 0 None
PyDict_Pop(dict, o, &out) 1 None
out == NULL 0 None
PySet_Add(set, o) 0 None
PySet_Contains(set, o) 1 None
PySet_Discard(set, o) 1 None
PyObject_GetIter(o) 0 TypeError
PyObject_Str(o) value None
PyObject_Repr(o) value None
PyObject_GetItem(o, one) 0 TypeError
PyObject_GetAttrString(o, "k") 0 AttributeError
PyNumber_Long(o) 0 TypeError
PyNumber_Float(o) 0 TypeError
PyNumber_Index(o) 0 TypeError
PyNumber_Add(o, one) 0 TypeError
PyNumber_Negative(o) 0 TypeError
PyNumber_Power(o, one, Py_None) 0 TypeError
PySequence_List(o) 0 TypeError
PySequence_Tuple(o) 0 TypeError
PySequence_Fast(o, "no") 0 TypeError
PySequence_GetItem(o, 0) 0 TypeError
PySequence_SetItem(o, 0, one) -1 TypeError
PySequence_DelItem(o, 0) -1 TypeError
PyObject_CallNoArgs(o) 0 TypeError
PyCallable_Check(o) 0 None
PyObject_Bytes(o) 0 TypeError
PyObject_Format(o, NULL) value None
PyIter_Check(o) 0 None
PyObject_GetOptionalAttrString(o, "k", &out) 0 None
PyList_Size(seq) 1 None
PyDict_Size(dict) 1 None
PySet_Size(set) 1 None
wrong
PyObject_Hash(o) -1 TypeError
PyObject_Size(o) -1 ValueError
PyObject_LengthHint(o, 5) -1 ValueError
PyLong_AsUnsignedLongMask(o) -1 TypeError
PyObject_ASCII(o) 0 TypeError
PyList_Extend(seq, o) -1 TypeError
PyObject_IsTrue(o) -1 TypeError
PyObject_Not(o) -1 TypeError
PyObject_RichCompareBool(o, one, Py_EQ) 0 None
PyObject_RichCompareBool(o, one, Py_LT) -1 TypeError
PyObject_RichCompare(o, one, Py_EQ) value None
PySequence_Contains(o, one) 0 None
PySequence_Contains(seq, o) 0 None
PySequence_Size(o) -1 ValueError
PyMapping_Size(o) -1 ValueError
PyObject_IsInstance(one, o) -1 TypeError
PyObject_IsSubclass((PyObject *)&PyLong_Type, o) -1 TypeError
PyNumber_AsSsize_t(o, NULL) -1 TypeError
PyNumber_AsSsize_t(o, PyExc_OverflowError) -1 TypeError
PyLong_AsLong(o) -1 TypeError
PyLong_AsLongLong(o) -1 TypeError
PyLong_AsUnsignedLong(o) -1 TypeError
PyLong_AsUnsignedLongLong(o) -1 TypeError
PyLong_AsSsize_t(o) -1 TypeError
PyLong_AsSize_t(o) -1 TypeError
PyLong_AsDouble(o) -1 TypeError
PyFloat_AsDouble(o) -1 TypeError
PyLong_AsUnsignedLongLongMask(o) -1 TypeError
PyObject_SetAttrString(o, "k", one) 0 None
PyObject_DelAttrString(o, "k") 0 None
PyObject_SetItem(o, one, one) -1 TypeError
PyObject_DelItem(o, one) -1 TypeError
PyObject_HasAttrStringWithError(o, "k") 0 None
PyObject_GetOptionalAttr(o, key, &out) 0 None
out == NULL 1 None
PyMapping_GetOptionalItem(o, one, &out) -1 TypeError
out == NULL 1 None
PyMapping_HasKeyWithError(o, one) -1 TypeError
PyMapping_HasKeyStringWithError(o, "k") -1 TypeError
PyDict_Contains(dict, o) -1 TypeError
PyDict_SetItem(dict, o, one) -1 TypeError
PyDict_DelItem(dict, o) -1 TypeError
PyDict_GetItemRef(dict, o, &out) -1 TypeError
out == NULL 1 None
PyDict_GetItemWithError(dict, o) 0 TypeError
PyDict_Update(dict, o) -1 AttributeError
PyDict_SetDefaultRef(dict, o, one, &out) -1 TypeError
out == NULL 1 None
PyDict_Pop(dict, o, &out) -1 TypeError
out == NULL 1 None
PySet_Add(set, o) -1 TypeError
PySet_Contains(set, o) -1 TypeError
PySet_Discard(set, o) -1 TypeError
PyObject_GetIter(o) 0 TypeError
PyObject_Str(o) 0 TypeError
PyObject_Repr(o) 0 TypeError
PyObject_GetItem(o, one) 0 TypeError
PyObject_GetAttrString(o, "k") 0 AttributeError
PyNumber_Long(o) 0 TypeError
PyNumber_Float(o) 0 TypeError
PyNumber_Index(o) 0 TypeError
PyNumber_Add(o, one) 0 TypeError
PyNumber_Negative(o) 0 TypeError
PyNumber_Power(o, one, Py_None) 0 TypeError
PySequence_List(o) 0 TypeError
PySequence_Tuple(o) 0 TypeError
PySequence_Fast(o, "no") 0 TypeError
PySequence_GetItem(o, 0) 0 TypeError
PySequence_SetItem(o, 0, one) -1 TypeError
PySequence_DelItem(o, 0) -1 TypeError
PyObject_CallNoArgs(o) 0 TypeError
PyCallable_Check(o) 0 None
PyObject_Bytes(o) 0 TypeError
PyObject_Format(o, NULL) 0 TypeError
PyIter_Check(o) 0 None
PyObject_GetOptionalAttrString(o, "k", &out) 0 None
PyList_Size(seq) 1 None
PyDict_Size(dict) 1 None
PySet_Size(set) 1 None
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a C compiler driver")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "er", EXTENSION, PROGRAM, OUTPUT)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "er", EXTENSION, PROGRAM, OUTPUT, {"_PyDict_SetDefaultRef", "_PyLong_AsUnsignedLongMask", "_PyObject_GetOptionalAttr", "_PyObject_LengthHint"},
               pcc_runtime_archive, monkeypatch)
