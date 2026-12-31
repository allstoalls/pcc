"""PyContext_*, PyList_Sort, PyList_Reverse and the functions for file names.

https://docs.python.org/3.15/c-api/contextvars.html
https://docs.python.org/3.15/c-api/list.html
https://docs.python.org/3.15/c-api/unicode.html#file-system-encoding
"""
import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference

EXTENSION = r"""
#include <Python.h>

static PyObject *status(int result) { return result < 0 ? NULL : PyLong_FromLong(result); }

static PyObject *new(PyObject *self, PyObject *unused) { return PyContext_New(); }
static PyObject *current(PyObject *self, PyObject *unused) { return PyContext_CopyCurrent(); }
static PyObject *copy(PyObject *self, PyObject *context) { return PyContext_Copy(context); }
static PyObject *enter(PyObject *self, PyObject *context) { return status(PyContext_Enter(context)); }
static PyObject *leave(PyObject *self, PyObject *context) { return status(PyContext_Exit(context)); }

static PyObject *sort(PyObject *self, PyObject *list) { return status(PyList_Sort(list)); }
static PyObject *reverse(PyObject *self, PyObject *list) { return status(PyList_Reverse(list)); }

static PyObject *encode(PyObject *self, PyObject *text) { return PyUnicode_EncodeFSDefault(text); }
static PyObject *decode(PyObject *self, PyObject *data) {
    return Py_BuildValue("NN", PyUnicode_DecodeFSDefault(PyBytes_AsString(data)),
                         PyUnicode_DecodeFSDefaultAndSize(PyBytes_AsString(data), PyBytes_Size(data)));
}
static PyObject *fspath(PyObject *self, PyObject *path) { return PyOS_FSPath(path); }

/* The second argument is an int: its failure cleans up the converted path. */
static PyObject *as_bytes(PyObject *self, PyObject *args) {
    PyObject *path;
    int number;
    if (!PyArg_ParseTuple(args, "O&i", PyUnicode_FSConverter, &path, &number)) return NULL;
    return path;
}
static PyObject *as_text(PyObject *self, PyObject *args) {
    PyObject *path;
    int number;
    if (!PyArg_ParseTuple(args, "O&i", PyUnicode_FSDecoder, &path, &number)) return NULL;
    return path;
}

static PyMethodDef methods[] = {
    {"new", new, METH_NOARGS, NULL}, {"current", current, METH_NOARGS, NULL}, {"copy", copy, METH_O, NULL},
    {"enter", enter, METH_O, NULL}, {"leave", leave, METH_O, NULL}, {"sort", sort, METH_O, NULL},
    {"reverse", reverse, METH_O, NULL}, {"encode", encode, METH_O, NULL}, {"decode", decode, METH_O, NULL},
    {"fspath", fspath, METH_O, NULL}, {"as_bytes", as_bytes, METH_VARARGS, NULL},
    {"as_text", as_text, METH_VARARGS, NULL}, {NULL, NULL, 0, NULL}
};
static PyModuleDef definition = {PyModuleDef_HEAD_INIT, "capinames", NULL, -1, methods};
PyMODINIT_FUNC PyInit_capinames(void) { return PyModule_Create(&definition); }
"""
PROGRAM = '''import contextvars
import pathlib
import re

import capinames as c


def attempt(function, *args):
    try:
        return function(*args)
    except Exception as error:
        # A context shows its address, and CPython's SystemError a line of its source.
        text = re.sub(r"0x[0-9a-f]+", "0x", str(error))
        return type(error).__name__ + ": " + re.sub(r"^\\S+\\.c:[0-9]+: ", "", text)


color = contextvars.ContextVar("color", default="none")
color.set("red")
first = c.current()
color.set("blue")
empty = c.new()
second = c.copy(first)
print(type(first) is contextvars.Context, len(empty), first[color], second[color], second is first)
print(c.enter(first), color.get(), c.enter(empty), color.get())
color.set("green")
print(attempt(c.enter, first), attempt(c.leave, first), attempt(c.leave, second))
print(c.leave(empty), color.get(), c.leave(first), color.get(), empty[color], first[color])
print(attempt(c.leave, first), attempt(c.enter, 5), attempt(c.leave, None), attempt(c.copy, "x"))
print(second.run(lambda: (color.get(), c.enter(empty), color.get(), c.leave(empty), color.get())), color.get())

values = [3, 1, 2]
print(c.sort(values), values)
print(c.reverse(values), values)
print(attempt(c.sort, (2, 1)), attempt(c.reverse, "ab"), attempt(c.sort, [1, "a"]))


class Names(list):
    pass


names = Names("cab")
print(c.sort(names), names)
print(c.reverse(names), names, type(names).__name__)

print(c.encode("a\\u00e9\\udcff"), attempt(c.encode, "\\ud800"), attempt(c.encode, b"x"))
print([ascii(text) for text in c.decode(b"a\\xc3\\xa9\\xff")], c.decode(b"a\\0b"))


class Path:
    def __init__(self, value):
        self.value = value

    def __fspath__(self):
        return self.value


for value in ("text", b"bytes", pathlib.PurePosixPath("/a/b"), Path(b"c"), Path(3), 4, "a\\0b", b"a\\0b"):
    print(attempt(c.fspath, value), attempt(c.as_bytes, value, 1), attempt(c.as_text, value, 1))
print(attempt(c.as_bytes, "text", "x"), attempt(c.as_text, b"text", "x"))
print(ascii(c.as_text(b"\\xff", 1)), c.as_bytes("\\udcff", 1))
'''
SYMBOLS = {"_PyContext_New", "_PyContext_CopyCurrent", "_PyContext_Copy", "_PyContext_Enter", "_PyContext_Exit",
           "_PyList_Sort", "_PyList_Reverse", "_PyUnicode_EncodeFSDefault", "_PyUnicode_DecodeFSDefault",
           "_PyUnicode_DecodeFSDefaultAndSize", "_PyUnicode_FSConverter", "_PyUnicode_FSDecoder", "_PyOS_FSPath"}
EXPECTED = r"""True 0 red red False
0 red 0 none
RuntimeError: cannot enter context: <_contextvars.Context object at 0x> is already entered RuntimeError: cannot exit context: thread state references a different context object RuntimeError: cannot exit context: <_contextvars.Context object at 0x> has not been entered
0 red 0 blue green red
RuntimeError: cannot exit context: <_contextvars.Context object at 0x> has not been entered TypeError: an instance of Context was expected TypeError: an instance of Context was expected TypeError: an instance of Context was expected
('red', 0, 'green', 0, 'red') blue
0 [1, 2, 3]
0 [3, 2, 1]
SystemError: bad argument to internal function SystemError: bad argument to internal function TypeError: '<' not supported between instances of 'str' and 'int'
0 ['a', 'b', 'c']
0 ['c', 'b', 'a'] Names
b'a\xc3\xa9\xff' UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 0: surrogates not allowed TypeError: bad argument type for built-in operation
["'a\\xe9\\udcff'", "'a\\xe9\\udcff'"] ('a', 'a\x00b')
text b'text' text
b'bytes' b'bytes' bytes
/a/b b'/a/b' /a/b
b'c' b'c' c
TypeError: expected Path.__fspath__() to return str or bytes, not int TypeError: expected Path.__fspath__() to return str or bytes, not int TypeError: expected Path.__fspath__() to return str or bytes, not int
TypeError: expected str, bytes or os.PathLike object, not int TypeError: expected str, bytes or os.PathLike object, not int TypeError: expected str, bytes or os.PathLike object, not int
a\0b ValueError: embedded null byte ValueError: embedded null character
b'a\x00b' ValueError: embedded null byte ValueError: embedded null character
TypeError: 'str' object cannot be interpreted as an integer TypeError: 'str' object cannot be interpreted as an integer
'\udcff' b'\xff'
""".replace("a\\0b ", "a\0b ")


def test_capi_names_and_contexts_reference(tmp_path):
    run_reference(tmp_path, "capinames", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.skipif(NO_SHARED_LINKER is not None, reason=str(NO_SHARED_LINKER))
def test_capi_names_and_contexts_pcc(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "capinames", EXTENSION, PROGRAM, EXPECTED, SYMBOLS, pcc_runtime_archive, monkeypatch)
