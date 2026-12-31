"""``async for``, ``aiter``, ``anext`` and ``await`` use the am_* slots of a C type.

https://docs.python.org/3.15/c-api/typeobj.html#async-object-structures: a slot is the special method of its type, so
an object whose type has am_anext has ``__anext__``. The other checks ask for a special method without calling it.
"""
import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

typedef struct { PyObject_HEAD long next, end; } Count;
typedef struct { PyObject_HEAD PyObject *value; } Ready;
static PyTypeObject *count_type, *ready_type, *bare_type;

static PyObject *self_new(PyObject *self) { return Py_NewRef(self); }
static PyObject *count_anext(PyObject *self) {
    Count *count = (Count *)self;
    Ready *ready = PyObject_New(Ready, ready_type);
    if (ready) ready->value = count->next < count->end ? PyLong_FromLong(count->next++) : NULL;
    return (PyObject *)ready;
}
static PyObject *ready_next(PyObject *self) {
    PyObject *value = ((Ready *)self)->value;
    ((Ready *)self)->value = NULL;
    if (value) { PyErr_SetObject(PyExc_StopIteration, value); Py_DECREF(value); }
    else PyErr_SetNone(PyExc_StopAsyncIteration);
    return NULL;
}
static void ready_dealloc(PyObject *self) {
    PyTypeObject *type = Py_TYPE(self);
    Py_XDECREF(((Ready *)self)->value);
    PyObject_Free(self);
    Py_DECREF(type);
}
static PyObject *item(PyObject *self, PyObject *key) { return PyUnicode_FromFormat("<%U>", key); }
static PyObject *indexed(PyObject *self, Py_ssize_t index) { return PyLong_FromSsize_t(index); }

static PyType_Slot count_slots[] = {{Py_am_aiter, self_new}, {Py_am_anext, count_anext}, {0, NULL}};
static PyType_Slot ready_slots[] = {
    {Py_am_await, self_new}, {Py_tp_iternext, ready_next}, {Py_tp_dealloc, ready_dealloc}, {0, NULL}};
static PyType_Slot bare_slots[] = {{Py_am_aiter, self_new}, {0, NULL}};
static PyType_Slot keyed_slots[] = {{Py_mp_subscript, item}, {0, NULL}};
static PyType_Slot indexed_slots[] = {{Py_sq_item, indexed}, {0, NULL}};
static PyType_Spec count_spec = {"counts.Count", sizeof(Count), 0, Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, count_slots};
static PyType_Spec ready_spec = {"counts.Ready", sizeof(Ready), 0, Py_TPFLAGS_DEFAULT, ready_slots};
static PyType_Spec bare_spec = {"counts.Bare", sizeof(PyObject), 0, Py_TPFLAGS_DEFAULT, bare_slots};
static PyType_Spec keyed_spec = {"counts.Keyed", sizeof(PyObject), 0, Py_TPFLAGS_DEFAULT, keyed_slots};
static PyType_Spec indexed_spec = {"counts.Indexed", sizeof(PyObject), 0, Py_TPFLAGS_DEFAULT, indexed_slots};

static PyObject *count(PyObject *self, PyObject *end) {
    Count *made = PyObject_New(Count, count_type);
    if (made) { made->next = 0; made->end = PyLong_AsLong(end); }
    return (PyObject *)made;
}
static PyMethodDef functions[] = {{"count", count, METH_O, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "counts", NULL, -1, functions};
static PyTypeObject *add(PyObject *m, PyType_Spec *spec) {
    PyTypeObject *type = (PyTypeObject *)PyType_FromSpec(spec);
    return type && PyModule_AddType(m, type) == 0 ? type : NULL;
}
PyMODINIT_FUNC PyInit_counts(void) {
    PyObject *m = PyModule_Create(&module);
    if (!m || !(count_type = add(m, &count_spec)) || !(ready_type = add(m, &ready_spec)) || !add(m, &bare_spec)
        || !add(m, &keyed_spec) || !add(m, &indexed_spec)) return NULL;
    return m;
}
"""
PROGRAM = """
import asyncio
import counts


class More(counts.Count):
    async def __anext__(self):
        raise StopAsyncIteration


async def main():
    print([value async for value in counts.count(4)])
    total = 0
    async for value in counts.count(5):
        total += value
    else:
        print('else', total)
    source = counts.count(2)
    print(aiter(source) is source, await anext(source), await anext(source), await anext(source, 'end'))
    try:
        await anext(source)
    except StopAsyncIteration as error:
        print(type(error).__name__, error.args)
    for wrong in (counts.Bare(), counts.Keyed()):
        try:
            async for value in wrong:
                pass
        except TypeError as error:
            print(error)
        for call in (aiter, anext):
            try:
                call(wrong)
            except TypeError as error:
                print(call.__name__, error)
    async for value in More():
        print('not here')


asyncio.run(main())
print('%(a)s-%(b)s' % counts.Keyed(), '%(a)s' % {'a': 1})
try:
    print('%(a)s' % counts.Indexed())
except TypeError as error:
    print(error)
print([value for value, _ in zip(counts.Indexed(), range(3))])
print([hasattr(counts.Count, name) for name in ('__aiter__', '__anext__', '__await__')], hasattr(counts.Ready, '__await__'))
"""
EXPECTED = """\
[0, 1, 2, 3]
else 10
True 0 1 end
StopAsyncIteration ()
'async for' received an object from __aiter__ that does not implement __anext__: counts.Bare
aiter counts.Bare.__aiter__() must return an async iterator, not counts.Bare
anext 'counts.Bare' object is not an async iterator
'async for' requires an object with __aiter__ method, got counts.Keyed
aiter 'counts.Keyed' object is not an async iterable
anext 'counts.Keyed' object is not an async iterator
<a>-<b> 1
format requires a mapping, not counts.Indexed
[0, 1, 2]
[True, True, False] True
"""


@pytest.mark.integration
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "counts", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "counts", EXTENSION, PROGRAM, EXPECTED,
               {"_PyType_FromSpec", "_PyErr_SetObject"}, pcc_runtime_archive, monkeypatch)
