"""Integers as bytes and digits, frozendicts, and the names of modules in the C API.
https://docs.python.org/3.15/c-api/long.html
https://docs.python.org/3.15/c-api/dict.html
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
#include <string.h>
static PyObject *native(PyObject *m, PyObject *args) {
    PyObject *v; int n, flags; unsigned char b[64];
    if (!PyArg_ParseTuple(args, "Oii", &v, &n, &flags)) return NULL;
    memset(b, 0xAA, sizeof b);
    Py_ssize_t r = PyLong_AsNativeBytes(v, n < 0 ? NULL : b, n < 0 ? 0 : n, flags);
    if (r < 0) return NULL;
    return Py_BuildValue("ny#", r, b, (Py_ssize_t)(n < 0 ? 0 : n + 1));
}
static PyObject *fromnative(PyObject *m, PyObject *args) {
    const char *b; Py_ssize_t n; int flags, uns;
    if (!PyArg_ParseTuple(args, "y#ii", &b, &n, &flags, &uns)) return NULL;
    return uns ? PyLong_FromUnsignedNativeBytes(b, n, flags) : PyLong_FromNativeBytes(b, n, flags);
}
static PyObject *bytearr(PyObject *m, PyObject *args) {
    PyObject *v; int n, little, sign, exc; unsigned char b[64];
    if (!PyArg_ParseTuple(args, "Oiiii", &v, &n, &little, &sign, &exc)) return NULL;
    memset(b, 0xAA, sizeof b);
    int r = _PyLong_AsByteArray((PyLongObject *)v, b, n, little, sign, exc);
    if (PyErr_Occurred()) return NULL;
    PyObject *back = r == 0 ? _PyLong_FromByteArray(b, n, little, sign) : Py_NewRef(Py_None);
    return Py_BuildValue("iN", r, back);
}
static PyObject *export(PyObject *m, PyObject *v) {
    PyLongExport e;
    if (PyLong_Export(v, &e) < 0) return NULL;
    if (!e.digits) { PyLong_FreeExport(&e); return Py_BuildValue("L", (long long)e.value); }
    void *digits; PyLongWriter *w = PyLongWriter_Create(e.negative, e.ndigits + 2, &digits);
    PyObject *list = PyList_New(0);
    const unsigned *from = e.digits;
    for (Py_ssize_t i = 0; i < e.ndigits + 2; i++) {
        unsigned d = i < e.ndigits ? from[i] : 0;
        ((unsigned *)digits)[i] = d;
        if (i < e.ndigits) { PyObject *o = PyLong_FromUnsignedLong(d); PyList_Append(list, o); Py_DECREF(o); }
    }
    int neg = e.negative; PyLong_FreeExport(&e);
    PyObject *back = PyLongWriter_Finish(w);
    PyObject *same = PyObject_RichCompare(back, v, Py_EQ);
    return Py_BuildValue("iNNN", neg, list, back, same);
}
static PyObject *writer(PyObject *m, PyObject *args) {
    int neg, n; void *d;
    if (!PyArg_ParseTuple(args, "ii", &neg, &n)) return NULL;
    PyLongWriter *w = PyLongWriter_Create(neg, n, &d);
    if (!w) { if (d) return NULL; return NULL; }
    for (int i = 0; i < n; i++) ((unsigned *)d)[i] = i == 0 ? 5 : 0;
    PyLongWriter *x = PyLongWriter_Create(0, 3, &d); PyLongWriter_Discard(x); PyLongWriter_Discard(NULL);
    return PyLongWriter_Finish(w);
}
static PyObject *layout(PyObject *m, PyObject *a) {
    const PyLongLayout *l = PyLong_GetNativeLayout();
    return Py_BuildValue("iiii", l->bits_per_digit, l->digit_size, l->digits_order, l->digit_endianness);
}
static PyObject *lslice(PyObject *m, PyObject *args) {
    PyObject *v; Py_ssize_t a, b;
    if (!PyArg_ParseTuple(args, "Onn", &v, &a, &b)) return NULL;
    return PyList_GetSlice(v, a, b);
}
static PyObject *dir(PyObject *m, PyObject *v) { return PyObject_Dir(v); }
static PyObject *names(PyObject *m, PyObject *v) {
    PyObject *a = PyModule_GetNameObject(v); if (!a) return NULL;
    const char *n = PyModule_GetName(v);
    return Py_BuildValue("Nz", a, n);
}
static PyObject *file(PyObject *m, PyObject *v) {
    PyObject *a = PyModule_GetFilenameObject(v); if (!a) return NULL;
    const char *n = PyModule_GetFilename(v);
    PyObject *b = PyUnicode_FromString(n), *r = PyObject_RichCompare(a, b, Py_EQ);
    Py_DECREF(a); Py_DECREF(b); return r;
}
static PyObject *decode(PyObject *m, PyObject *args) {
    const char *enc, *b, *why; Py_ssize_t n, s, e;
    if (!PyArg_ParseTuple(args, "sy#nns", &enc, &b, &n, &s, &e, &why)) return NULL;
    return PyUnicodeDecodeError_Create(enc, b, n, s, e, why);
}
static PyObject *group(PyObject *m, PyObject *args) {
    PyObject *g = PyObject_Call(PyExc_BaseExceptionGroup, args, NULL);
    if (!g) return NULL;
    int is = PyErr_GivenExceptionMatches(g, PyExc_BaseExceptionGroup), ex = PyErr_GivenExceptionMatches(g, PyExc_Exception);
    PyErr_SetObject((PyObject *)Py_TYPE(g), g);
    int m1 = PyErr_ExceptionMatches(PyExc_BaseExceptionGroup);
    PyErr_Clear();
    return Py_BuildValue("Niii", g, is, ex, m1);
}
static PyObject *frozen(PyObject *m, PyObject *v) { return PyFrozenDict_New(v == Py_None ? NULL : v); }
static PyObject *readfd(PyObject *m, PyObject *args) {
    PyObject *d, *k;
    if (!PyArg_ParseTuple(args, "OO", &d, &k)) return NULL;
    PyObject *out = PyList_New(0), *key, *value; Py_ssize_t pos = 0;
    while (PyDict_Next(d, &pos, &key, &value)) { PyObject *t = PyTuple_Pack(2, key, value); PyList_Append(out, t); Py_DECREF(t); }
    PyObject *got = NULL; int r = PyDict_GetItemRef(d, k, &got); if (r < 0) return NULL;
    if (!got) got = Py_NewRef(Py_None);
    int c = PyDict_Contains(d, k); PyObject *w = PyDict_GetItemWithError(d, k), *g = PyDict_GetItem(d, k);
    if (!w) w = Py_None; if (!g) g = Py_None;
    PyObject *copy = PyDict_Copy(d); if (!copy) { if (PyDict_Check(d)) return NULL; PyErr_Clear(); copy = PyUnicode_FromString("refused"); }
    PyObject *upd = PyDict_New(); if (PyDict_Update(upd, d) < 0) return NULL;
    return Py_BuildValue("nNiNiOONNNNN", PyDict_Size(d), out, r, got, c, w, g, PyDict_Keys(d), PyDict_Values(d), PyDict_Items(d), copy, upd);
}
static PyObject *checks(PyObject *m, PyObject *v) {
    return Py_BuildValue("iiiiiii", PyFrozenDict_Check(v), PyFrozenDict_CheckExact(v), PyAnyDict_Check(v), PyAnyDict_CheckExact(v),
        PyDict_Check(v), (PyTypeObject *)PyObject_Type(v) == &PyFrozenDict_Type, PyType_IsSubtype(Py_TYPE(v), &PyFrozenDict_Type));
}
static PyObject *ftype(PyObject *m, PyObject *a) { return Py_NewRef((PyObject *)&PyFrozenDict_Type); }
static PyObject *write_fd(PyObject *m, PyObject *v) { int r = PyDict_SetItemString(v, "x", v); if (r < 0) { int s = PyErr_ExceptionMatches(PyExc_SystemError) || PyErr_ExceptionMatches(PyExc_TypeError); PyErr_Clear(); return PyBool_FromLong(s); } return PyLong_FromLong(r); }
static PyObject *dots(PyObject *m, PyObject *a) { return Py_NewRef(Py_Ellipsis); }
static PyMethodDef methods[] = {
    {"native", native, METH_VARARGS}, {"fromnative", fromnative, METH_VARARGS}, {"bytearr", bytearr, METH_VARARGS}, {"export", export, METH_O},
    {"writer", writer, METH_VARARGS}, {"layout", layout, METH_NOARGS}, {"lslice", lslice, METH_VARARGS}, {"dir", dir, METH_O},
    {"names", names, METH_O}, {"file", file, METH_O}, {"decode", decode, METH_VARARGS}, {"group", group, METH_VARARGS}, {"frozen", frozen, METH_O},
    {"readfd", readfd, METH_VARARGS}, {"checks", checks, METH_O}, {"ftype", ftype, METH_NOARGS}, {"write_fd", write_fd, METH_O}, {"dots", dots, METH_NOARGS}, {0}};
static struct PyModuleDef def = {PyModuleDef_HEAD_INIT, "intlayout", 0, -1, methods};
PyMODINIT_FUNC PyInit_intlayout(void) { return PyModule_Create(&def); }
"""
PROGRAM = r"""
import sys
import types

import intlayout


def tries(function, *arguments):
    try:
        return function(*arguments)
    except BaseException as error:
        return type(error).__name__, str(error)


class Index:
    def __init__(self, value):
        self.value = value

    def __index__(self):
        return self.value


class Sub(int):
    pass


VALUES = [0, 1, -1, 127, 128, -128, -129, 255, 256, -256, 65535, 65536]
for bits in (30, 31, 32, 60, 63, 64, 65, 90, 128, 150):
    VALUES += [(1 << bits) - 1, 1 << bits, -(1 << bits), -(1 << bits) - 1]

print("- native bytes")
for value in VALUES:
    print(value, [tries(intlayout.native, value, size, flags)[0] for size in (1, 4, 8, 16) for flags in (0, 1, 7)])
    for size in (8, 25):
        for flags, order in ((0, "big"), (1, "little")):
            needed, data = intlayout.native(value, size, flags)
            whole = value.to_bytes(32, order, signed=True)
            assert data[:size] == (whole[-size:] if order == "big" else whole[:size]) and data[size] == 0xAA
print(tries(intlayout.native, Index(300), 4, 16), tries(intlayout.native, Index(300), 4, 0), tries(intlayout.native, 1.5, 4, 16),
      tries(intlayout.native, "a", 4, 16), tries(intlayout.native, True, 2, 1), tries(intlayout.native, Sub(-7), 2, 1),
      tries(intlayout.native, -3, 4, 8), tries(intlayout.native, 5, -1, 1))
for data in (b"", b"\x80", b"\xff\xfe", b"\x80" + bytes(7), bytes(range(200, 220))):
    print([intlayout.fromnative(data, flags, unsigned) for flags in (0, 1, 5) for unsigned in (0, 1)])

print("- byte arrays")
for value in VALUES:
    print([tries(intlayout.bytearr, value, size, little, sign, 1) for size in (1, 8, 9) for little in (0, 1) for sign in (0, 1)])

print("- export and writer")
for value in VALUES + [Sub(9), Sub(1 << 70), True]:
    exported = intlayout.export(value)
    print(exported if isinstance(exported, int) else (exported[0], exported[2], exported[3]))
print(tries(intlayout.export, 1.0), tries(intlayout.writer, 0, 1), tries(intlayout.writer, 1, 3), tries(intlayout.writer, 0, 0))

print("- lists, names and errors")
items = [1, 2, 3, 4]
print([tries(intlayout.lslice, items, low, high) for low, high in ((0, 2), (-3, 2), (1, 99), (3, 1), (9, 10), (0, 0))])


class Object:
    x = 1

    def f(self):
        pass


class Named:
    def __dir__(self):
        return ["b", "a"]


class Failing:
    def __dir__(self):
        raise ValueError("no")


value = Object()
value.z = 3
print([n for n in intlayout.dir(value) if n[0] != "_"], [n for n in intlayout.dir(Object) if n[0] != "_"], intlayout.dir(Named()),
      tries(intlayout.dir, Failing()), intlayout.dir(sys) == dir(sys))
made = types.ModuleType("made")
print(intlayout.names(made), intlayout.names(sys), tries(intlayout.file, made))
made.__file__ = "a/b"
print(intlayout.file(made))
del made.__name__
print(tries(intlayout.names, made))
error = intlayout.decode("utf-8", b"ab\x00\xff", 3, 4, "bad byte")
print(type(error), error.args, error.object, error.start, error.end, error.reason, error)
print(tries(intlayout.group, "m", [ValueError(1), KeyError(2)]), tries(intlayout.group, "m", [KeyboardInterrupt()]))

print("- frozendict")


class Sorted(frozendict):
    pass


frozen = intlayout.frozen({"a": 1, "b": [2]})
print(frozen, type(frozen) is frozendict, intlayout.ftype() is frozendict, intlayout.frozen(None), intlayout.frozen([(1, 2)]),
      tries(intlayout.frozen, 5), intlayout.frozen(frozen) is frozen)
for checked in (frozen, {"a": 1}, Sorted(a=3), 5, None):
    print(intlayout.checks(checked))
print(intlayout.readfd(frozen, "a"), intlayout.readfd(frozen, "zz"), intlayout.readfd(Sorted(q=9), "q"), intlayout.write_fd(frozen))
"""
OUTPUT = """\
- native bytes
0 [1, 1, 1, 4, 4, 4, 8, 8, 8, 8, 8, 8]
1 [1, 1, 1, 4, 4, 4, 8, 8, 8, 8, 8, 8]
-1 [1, 1, 1, 4, 4, 4, 8, 8, 8, 8, 8, 8]
127 [1, 1, 1, 4, 4, 4, 8, 8, 8, 8, 8, 8]
128 [2, 2, 1, 4, 4, 4, 8, 8, 8, 8, 8, 8]
-128 [1, 1, 1, 4, 4, 4, 8, 8, 8, 8, 8, 8]
-129 [8, 8, 8, 4, 4, 4, 8, 8, 8, 8, 8, 8]
255 [2, 2, 1, 4, 4, 4, 8, 8, 8, 8, 8, 8]
256 [8, 8, 8, 4, 4, 4, 8, 8, 8, 8, 8, 8]
-256 [8, 8, 8, 4, 4, 4, 8, 8, 8, 8, 8, 8]
65535 [8, 8, 8, 4, 4, 4, 8, 8, 8, 8, 8, 8]
65536 [8, 8, 8, 4, 4, 4, 8, 8, 8, 8, 8, 8]
1073741823 [8, 8, 8, 4, 4, 4, 8, 8, 8, 8, 8, 8]
1073741824 [4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4]
-1073741824 [4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4]
-1073741825 [4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4]
2147483647 [4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4]
2147483648 [5, 5, 5, 5, 5, 4, 5, 5, 5, 5, 5, 5]
-2147483648 [5, 5, 5, 4, 4, 4, 5, 5, 5, 5, 5, 5]
-2147483649 [5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5]
4294967295 [5, 5, 5, 5, 5, 4, 5, 5, 5, 5, 5, 5]
4294967296 [5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5]
-4294967296 [5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5]
-4294967297 [5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5]
1152921504606846975 [8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8]
1152921504606846976 [8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8]
-1152921504606846976 [8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8]
-1152921504606846977 [8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8]
9223372036854775807 [8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8]
9223372036854775808 [9, 9, 9, 9, 9, 9, 9, 9, 8, 9, 9, 9]
-9223372036854775808 [9, 9, 9, 9, 9, 9, 8, 8, 8, 9, 9, 9]
-9223372036854775809 [9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9]
18446744073709551615 [9, 9, 9, 9, 9, 9, 9, 9, 8, 9, 9, 9]
18446744073709551616 [9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9]
-18446744073709551616 [9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9]
-18446744073709551617 [9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9]
36893488147419103231 [9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9]
36893488147419103232 [9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9]
-36893488147419103232 [9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9]
-36893488147419103233 [9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9]
1237940039285380274899124223 [12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12]
1237940039285380274899124224 [12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12]
-1237940039285380274899124224 [12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12]
-1237940039285380274899124225 [12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12]
340282366920938463463374607431768211455 [17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 16]
340282366920938463463374607431768211456 [17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 17]
-340282366920938463463374607431768211456 [17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 17]
-340282366920938463463374607431768211457 [17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 17, 17]
1427247692705959881058285969449495136382746623 [19, 19, 19, 19, 19, 19, 19, 19, 19, 19, 19, 19]
1427247692705959881058285969449495136382746624 [19, 19, 19, 19, 19, 19, 19, 19, 19, 19, 19, 19]
-1427247692705959881058285969449495136382746624 [19, 19, 19, 19, 19, 19, 19, 19, 19, 19, 19, 19]
-1427247692705959881058285969449495136382746625 [19, 19, 19, 19, 19, 19, 19, 19, 19, 19, 19, 19]
(4, b'\\x00\\x00\\x01,\\xaa') ('TypeError', 'expect int, got Index') ('TypeError', "'float' object cannot be interpreted as an integer") ('TypeError', "'str' object cannot be interpreted as an integer") (2, b'\\x01\\x00\\xaa') (2, b'\\xf9\\xff\\xaa') ('ValueError', 'Cannot convert negative int') (8, b'')
[0, 0, 0, 0, 0, 0]
[-128, 128, -128, 128, 128, 128]
[-2, 65534, -257, 65279, 65279, 65279]
[-9223372036854775808, 9223372036854775808, 128, 128, 128, 128]
[-315203367349920530947919663114389128299189511461, 1146298269980982387255765169601893891356743031515, -206352118913264432018885512482402066950574650936, 1255149518417638486184799320233880952705357892040, 1255149518417638486184799320233880952705357892040, 1255149518417638486184799320233880952705357892040]
- byte arrays
[(0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0)]
[(0, 1), (0, 1), (0, 1), (0, 1), (0, 1), (0, 1), (0, 1), (0, 1), (0, 1), (0, 1), (0, 1), (0, 1)]
[('OverflowError', "can't convert negative int to unsigned"), (0, -1), ('OverflowError', "can't convert negative int to unsigned"), (0, -1), ('OverflowError', "can't convert negative int to unsigned"), (0, -1), ('OverflowError', "can't convert negative int to unsigned"), (0, -1), ('OverflowError', "can't convert negative int to unsigned"), (0, -1), ('OverflowError', "can't convert negative int to unsigned"), (0, -1)]
[(0, 127), (0, 127), (0, 127), (0, 127), (0, 127), (0, 127), (0, 127), (0, 127), (0, 127), (0, 127), (0, 127), (0, 127)]
[(0, 128), ('OverflowError', 'int too big to convert'), (0, 128), ('OverflowError', 'int too big to convert'), (0, 128), (0, 128), (0, 128), (0, 128), (0, 128), (0, 128), (0, 128), (0, 128)]
[('OverflowError', "can't convert negative int to unsigned"), (0, -128), ('OverflowError', "can't convert negative int to unsigned"), (0, -128), ('OverflowError', "can't convert negative int to unsigned"), (0, -128), ('OverflowError', "can't convert negative int to unsigned"), (0, -128), ('OverflowError', "can't convert negative int to unsigned"), (0, -128), ('OverflowError', "can't convert negative int to unsigned"), (0, -128)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -129), ('OverflowError', "can't convert negative int to unsigned"), (0, -129), ('OverflowError', "can't convert negative int to unsigned"), (0, -129), ('OverflowError', "can't convert negative int to unsigned"), (0, -129)]
[(0, 255), ('OverflowError', 'int too big to convert'), (0, 255), ('OverflowError', 'int too big to convert'), (0, 255), (0, 255), (0, 255), (0, 255), (0, 255), (0, 255), (0, 255), (0, 255)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 256), (0, 256), (0, 256), (0, 256), (0, 256), (0, 256), (0, 256), (0, 256)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -256), ('OverflowError', "can't convert negative int to unsigned"), (0, -256), ('OverflowError', "can't convert negative int to unsigned"), (0, -256), ('OverflowError', "can't convert negative int to unsigned"), (0, -256)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 65535), (0, 65535), (0, 65535), (0, 65535), (0, 65535), (0, 65535), (0, 65535), (0, 65535)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 65536), (0, 65536), (0, 65536), (0, 65536), (0, 65536), (0, 65536), (0, 65536), (0, 65536)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 1073741823), (0, 1073741823), (0, 1073741823), (0, 1073741823), (0, 1073741823), (0, 1073741823), (0, 1073741823), (0, 1073741823)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 1073741824), (0, 1073741824), (0, 1073741824), (0, 1073741824), (0, 1073741824), (0, 1073741824), (0, 1073741824), (0, 1073741824)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -1073741824), ('OverflowError', "can't convert negative int to unsigned"), (0, -1073741824), ('OverflowError', "can't convert negative int to unsigned"), (0, -1073741824), ('OverflowError', "can't convert negative int to unsigned"), (0, -1073741824)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -1073741825), ('OverflowError', "can't convert negative int to unsigned"), (0, -1073741825), ('OverflowError', "can't convert negative int to unsigned"), (0, -1073741825), ('OverflowError', "can't convert negative int to unsigned"), (0, -1073741825)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 2147483647), (0, 2147483647), (0, 2147483647), (0, 2147483647), (0, 2147483647), (0, 2147483647), (0, 2147483647), (0, 2147483647)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 2147483648), (0, 2147483648), (0, 2147483648), (0, 2147483648), (0, 2147483648), (0, 2147483648), (0, 2147483648), (0, 2147483648)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -2147483648), ('OverflowError', "can't convert negative int to unsigned"), (0, -2147483648), ('OverflowError', "can't convert negative int to unsigned"), (0, -2147483648), ('OverflowError', "can't convert negative int to unsigned"), (0, -2147483648)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -2147483649), ('OverflowError', "can't convert negative int to unsigned"), (0, -2147483649), ('OverflowError', "can't convert negative int to unsigned"), (0, -2147483649), ('OverflowError', "can't convert negative int to unsigned"), (0, -2147483649)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 4294967295), (0, 4294967295), (0, 4294967295), (0, 4294967295), (0, 4294967295), (0, 4294967295), (0, 4294967295), (0, 4294967295)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 4294967296), (0, 4294967296), (0, 4294967296), (0, 4294967296), (0, 4294967296), (0, 4294967296), (0, 4294967296), (0, 4294967296)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -4294967296), ('OverflowError', "can't convert negative int to unsigned"), (0, -4294967296), ('OverflowError', "can't convert negative int to unsigned"), (0, -4294967296), ('OverflowError', "can't convert negative int to unsigned"), (0, -4294967296)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -4294967297), ('OverflowError', "can't convert negative int to unsigned"), (0, -4294967297), ('OverflowError', "can't convert negative int to unsigned"), (0, -4294967297), ('OverflowError', "can't convert negative int to unsigned"), (0, -4294967297)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 1152921504606846975), (0, 1152921504606846975), (0, 1152921504606846975), (0, 1152921504606846975), (0, 1152921504606846975), (0, 1152921504606846975), (0, 1152921504606846975), (0, 1152921504606846975)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 1152921504606846976), (0, 1152921504606846976), (0, 1152921504606846976), (0, 1152921504606846976), (0, 1152921504606846976), (0, 1152921504606846976), (0, 1152921504606846976), (0, 1152921504606846976)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -1152921504606846976), ('OverflowError', "can't convert negative int to unsigned"), (0, -1152921504606846976), ('OverflowError', "can't convert negative int to unsigned"), (0, -1152921504606846976), ('OverflowError', "can't convert negative int to unsigned"), (0, -1152921504606846976)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -1152921504606846977), ('OverflowError', "can't convert negative int to unsigned"), (0, -1152921504606846977), ('OverflowError', "can't convert negative int to unsigned"), (0, -1152921504606846977), ('OverflowError', "can't convert negative int to unsigned"), (0, -1152921504606846977)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 9223372036854775807), (0, 9223372036854775807), (0, 9223372036854775807), (0, 9223372036854775807), (0, 9223372036854775807), (0, 9223372036854775807), (0, 9223372036854775807), (0, 9223372036854775807)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 9223372036854775808), ('OverflowError', 'int too big to convert'), (0, 9223372036854775808), ('OverflowError', 'int too big to convert'), (0, 9223372036854775808), (0, 9223372036854775808), (0, 9223372036854775808), (0, 9223372036854775808)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -9223372036854775808), ('OverflowError', "can't convert negative int to unsigned"), (0, -9223372036854775808), ('OverflowError', "can't convert negative int to unsigned"), (0, -9223372036854775808), ('OverflowError', "can't convert negative int to unsigned"), (0, -9223372036854775808)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -9223372036854775809), ('OverflowError', "can't convert negative int to unsigned"), (0, -9223372036854775809)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 18446744073709551615), ('OverflowError', 'int too big to convert'), (0, 18446744073709551615), ('OverflowError', 'int too big to convert'), (0, 18446744073709551615), (0, 18446744073709551615), (0, 18446744073709551615), (0, 18446744073709551615)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 18446744073709551616), (0, 18446744073709551616), (0, 18446744073709551616), (0, 18446744073709551616)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -18446744073709551616), ('OverflowError', "can't convert negative int to unsigned"), (0, -18446744073709551616)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -18446744073709551617), ('OverflowError', "can't convert negative int to unsigned"), (0, -18446744073709551617)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 36893488147419103231), (0, 36893488147419103231), (0, 36893488147419103231), (0, 36893488147419103231)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), (0, 36893488147419103232), (0, 36893488147419103232), (0, 36893488147419103232), (0, 36893488147419103232)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -36893488147419103232), ('OverflowError', "can't convert negative int to unsigned"), (0, -36893488147419103232)]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), (0, -36893488147419103233), ('OverflowError', "can't convert negative int to unsigned"), (0, -36893488147419103233)]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert')]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert')]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert')]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert')]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert')]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert')]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert')]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert')]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert')]
[('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert'), ('OverflowError', 'int too big to convert')]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert')]
[('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert'), ('OverflowError', "can't convert negative int to unsigned"), ('OverflowError', 'int too big to convert')]
- export and writer
0
1
-1
127
128
-128
-129
255
256
-256
65535
65536
1073741823
1073741824
-1073741824
-1073741825
2147483647
2147483648
-2147483648
-2147483649
4294967295
4294967296
-4294967296
-4294967297
1152921504606846975
1152921504606846976
-1152921504606846976
-1152921504606846977
9223372036854775807
(0, 9223372036854775808, True)
-9223372036854775808
(1, -9223372036854775809, True)
(0, 18446744073709551615, True)
(0, 18446744073709551616, True)
(1, -18446744073709551616, True)
(1, -18446744073709551617, True)
(0, 36893488147419103231, True)
(0, 36893488147419103232, True)
(1, -36893488147419103232, True)
(1, -36893488147419103233, True)
(0, 1237940039285380274899124223, True)
(0, 1237940039285380274899124224, True)
(1, -1237940039285380274899124224, True)
(1, -1237940039285380274899124225, True)
(0, 340282366920938463463374607431768211455, True)
(0, 340282366920938463463374607431768211456, True)
(1, -340282366920938463463374607431768211456, True)
(1, -340282366920938463463374607431768211457, True)
(0, 1427247692705959881058285969449495136382746623, True)
(0, 1427247692705959881058285969449495136382746624, True)
(1, -1427247692705959881058285969449495136382746624, True)
(1, -1427247692705959881058285969449495136382746625, True)
9
(0, 1180591620717411303424, True)
1
('TypeError', 'expect int, got float') 5 -5 ('ValueError', 'ndigits must be positive')
- lists, names and errors
[[1, 2], [1, 2], [2, 3, 4], [], [], []]
['f', 'x', 'z'] ['f', 'x'] ['a', 'b'] ('ValueError', 'no') True
('made', 'made') ('sys', 'sys') ('SystemError', 'module filename missing')
True
('SystemError', 'nameless module')
<class 'UnicodeDecodeError'> ('utf-8', b'ab\\x00\\xff', 3, 4, 'bad byte') b'ab\\x00\\xff' 3 4 bad byte 'utf-8' codec can't decode byte 0xff in position 3: bad byte
(ExceptionGroup('m', [ValueError(1), KeyError(2)]), 1, 1, 1) (BaseExceptionGroup('m', [KeyboardInterrupt()]), 1, 0, 1)
- frozendict
frozendict({'a': 1, 'b': [2]}) True True frozendict() frozendict({1: 2}) ('TypeError', "'int' object is not iterable") True
(1, 1, 1, 1, 0, 1, 1)
(0, 0, 1, 1, 1, 0, 0)
(1, 0, 1, 0, 0, 0, 1)
(0, 0, 0, 0, 0, 0, 0)
(0, 0, 0, 0, 0, 0, 0)
(2, [('a', 1), ('b', [2])], 1, 1, 1, 1, 1, ['a', 'b'], [1, [2]], [('a', 1), ('b', [2])], 'refused', {'a': 1, 'b': [2]}) (2, [('a', 1), ('b', [2])], 0, None, 0, None, None, ['a', 'b'], [1, [2]], [('a', 1), ('b', [2])], 'refused', {'a': 1, 'b': [2]}) (1, [('q', 9)], 1, 9, 1, 9, 9, ['q'], [9], [('q', 9)], 'refused', {'q': 9}) True
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a C compiler driver")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "intlayout", EXTENSION, PROGRAM, OUTPUT)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "intlayout", EXTENSION, PROGRAM, OUTPUT, {"_PyFrozenDict_New", "_PyLongWriter_Create", "_PyLong_AsNativeBytes", "_PyLong_Export", "_PyLong_FromNativeBytes", "_PyObject_Dir"},
               pcc_runtime_archive, monkeypatch)
