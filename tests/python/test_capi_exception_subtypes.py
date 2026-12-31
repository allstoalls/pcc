"""C types that derive from exception classes.

``Status`` is laid out as Cython writes ``cdef class Status(Exception)``: its
own fields follow a PyBaseExceptionObject, and its slots call those of
Exception. The types of ``plainexc`` take everything from their bases.

https://docs.python.org/3.15/c-api/typeobj.html#c.Py_TPFLAGS_BASE_EXC_SUBCLASS
"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


STATUS = r"""
#include <Python.h>
#include <stddef.h>
typedef struct {
    PyBaseExceptionObject base;
    long code;
    PyObject *details;
} Status;

static PyObject *exception_slot(int slot) { return (PyObject *)PyType_GetSlot((PyTypeObject *)PyExc_Exception, slot); }

static PyObject *status_new(PyTypeObject *type, PyObject *args, PyObject *kwargs) {
    newfunc make = (newfunc)exception_slot(Py_tp_new);
    Status *self = (Status *)make(type, args, kwargs);
    if (!self) return NULL;
    self->code = 7;
    self->details = Py_None;
    Py_INCREF(Py_None);
    return (PyObject *)self;
}
static int status_init(PyObject *o, PyObject *args, PyObject *kwargs) {
    static char *names[] = {"code", "details", NULL};
    Status *self = (Status *)o;
    PyObject *details = NULL;
    if (!PyArg_ParseTupleAndKeywords(args, kwargs, "l|O", names, &self->code, &details)) return -1;
    if (details) { PyObject *old = self->details; Py_INCREF(details); self->details = details; Py_DECREF(old); }
    return 0;
}
static void status_dealloc(PyObject *o) {
    Status *self = (Status *)o;
    PyObject_GC_UnTrack(o);
    Py_CLEAR(self->details);
    PyObject_GC_Track(o);
    ((destructor)exception_slot(Py_tp_dealloc))(o);
}
static int status_traverse(PyObject *o, visitproc visit, void *arg) {
    traverseproc base = (traverseproc)exception_slot(Py_tp_traverse);
    if (base) { int e = base(o, visit, arg); if (e) return e; }
    Py_VISIT(((Status *)o)->details);
    return 0;
}
static int status_clear(PyObject *o) {
    inquiry base = (inquiry)exception_slot(Py_tp_clear);
    if (base) base(o);
    Py_CLEAR(((Status *)o)->details);
    return 0;
}
static PyObject *status_code(PyObject *o, PyObject *unused) { return PyLong_FromLong(((Status *)o)->code); }
static PyObject *get_details(PyObject *o, void *unused) {
    PyObject *value = ((Status *)o)->details;
    Py_INCREF(value);
    return value;
}
static PyMethodDef status_methods[] = {{"code", status_code, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyGetSetDef status_getset[] = {{"details", get_details, NULL, NULL, NULL}, {NULL, NULL, NULL, NULL, NULL}};
static PyType_Slot status_slots[] = {
    {Py_tp_dealloc, (void *)status_dealloc}, {Py_tp_traverse, (void *)status_traverse},
    {Py_tp_clear, (void *)status_clear}, {Py_tp_methods, status_methods}, {Py_tp_getset, status_getset},
    {Py_tp_init, (void *)status_init}, {Py_tp_new, (void *)status_new}, {0, NULL}};
static PyType_Spec status_spec = {"statusexc.Status", sizeof(Status), 0,
    Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE | Py_TPFLAGS_HAVE_GC, status_slots};

static PyObject *fail(PyObject *module, PyObject *args) {
    PyObject *type = PyObject_GetAttrString(module, "Status");
    if (!type) return NULL;
    PyObject *value = PyObject_CallObject(type, args);
    if (value) { PyErr_SetObject(type, value); Py_DECREF(value); }
    Py_DECREF(type);
    return NULL;
}
static PyObject *caught(PyObject *module, PyObject *call) {
    PyObject *result = PyObject_CallNoArgs(call);
    if (result) return result;
    PyObject *type = PyObject_GetAttrString(module, "Status");
    int match = PyErr_ExceptionMatches(type);
    PyObject *value = PyErr_GetRaisedException();
    long code = match && Py_TYPE(value) == (PyTypeObject *)type ? ((Status *)value)->code : -1;
    Py_DECREF(value);
    Py_DECREF(type);
    return PyLong_FromLong(code);
}
static PyMethodDef methods[] = {{"fail", fail, METH_VARARGS, NULL}, {"caught", caught, METH_O, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "statusexc", NULL, -1, methods};
PyMODINIT_FUNC PyInit_statusexc(void) {
    PyObject *m = PyModule_Create(&module);
    if (!m) return NULL;
    PyObject *type = PyType_FromSpecWithBases(&status_spec, PyExc_Exception);
    if (!type || PyModule_AddObject(m, "Status", type) < 0) { Py_XDECREF(type); Py_DECREF(m); return NULL; }
    return m;
}
"""
STATUS_PROGRAM = r"""
import gc
import statusexc
from statusexc import Status

print(Status.__name__, Status.__module__, Status.__mro__[1] is Exception, issubclass(Status, BaseException))
plain = Status(3, "lost")
print(plain.code(), plain.details, plain.args, str(plain), repr(plain))
print(isinstance(plain, Exception), type(plain) is Status, plain.__cause__, plain.__traceback__)
try:
    raise Status(5, details=["a"])
except Exception as error:
    print(type(error) is Status, error.code(), error.details, error.args, error.__traceback__ is not None)
try:
    raise Status(6) from ValueError("why")
except Status as error:
    print(error.code(), error.details, repr(error.__cause__), error.__suppress_context__)
try:
    statusexc.fail(8, "x")
except Status as error:
    print(error.code(), error.details, error.args)
def thrower():
    raise Status(41)
def other():
    raise KeyError(1)
print(statusexc.caught(thrower), statusexc.caught(other))
class Derived(Status):
    def __init__(self, code, extra):
        super().__init__(code, extra)
        self.extra = extra
    def __str__(self):
        return "derived " + str(self.code())
try:
    raise Derived(12, "more")
except Status as error:
    print(type(error).__name__, error.code(), error.details, error.extra, str(error), error.args)
plain.note = 1
plain.add_note("hint")
print(plain.note, plain.__notes__)
try:
    Status("bad")
except TypeError as error:
    print("TypeError")
try:
    try:
        raise Status(1)
    except Status:
        raise Status(2)
except Status as error:
    print(error.code(), error.__context__.code())
loop = Status(9, [])
loop.details.append(loop)
del loop
gc.collect()
print([Status(i).code() for i in range(4)])
"""
STATUS_EXPECTED = r"""
Status statusexc True True
3 lost (3, 'lost') (3, 'lost') Status(3, 'lost')
True True None None
True 5 ['a'] (5,) True
6 None ValueError('why') True
8 x (8, 'x')
41 -1
Derived 12 more more derived 12 (12, 'more')
1 ['hint']
TypeError
2 1
[0, 1, 2, 3]
""".lstrip()

PLAIN = r"""
#include <Python.h>

static PyObject *raise_text(PyObject *module, PyObject *args) {
    PyObject *type;
    const char *text;
    if (!PyArg_ParseTuple(args, "Os", &type, &text)) return NULL;
    PyErr_SetString(type, text);
    return NULL;
}
static PyObject *raise_none(PyObject *module, PyObject *type) { PyErr_SetNone(type); return NULL; }
static PyObject *raise_value(PyObject *module, PyObject *args) {
    PyObject *type, *value;
    if (!PyArg_ParseTuple(args, "OO", &type, &value)) return NULL;
    PyErr_SetObject(type, value);
    return NULL;
}
static PyObject *kinds(PyObject *module, PyObject *args) {
    PyObject *value, *type;
    if (!PyArg_ParseTuple(args, "OO", &value, &type)) return NULL;
    return Py_BuildValue("iii", PyExceptionClass_Check(value) != 0, PyExceptionInstance_Check(value) != 0,
                         PyErr_GivenExceptionMatches(value, type));
}
static PyObject *call_and_describe(PyObject *module, PyObject *args) {
    PyObject *call, *type;
    if (!PyArg_ParseTuple(args, "OO", &call, &type)) return NULL;
    PyObject *result = PyObject_CallNoArgs(call);
    if (result) return result;
    int same = PyErr_Occurred() == type, match = PyErr_ExceptionMatches(type);
    PyObject *kind, *value, *trace;
    PyErr_Fetch(&kind, &value, &trace);
    PyErr_NormalizeException(&kind, &value, &trace);
    result = Py_BuildValue("iiiOO", same, match, kind == (PyObject *)Py_TYPE(value), PyExceptionInstance_Class(value), value);
    Py_XDECREF(kind); Py_XDECREF(value); Py_XDECREF(trace);
    return result;
}
static PyObject *derived(PyObject *module, PyObject *base) {
    return PyErr_NewException("plainexc.Derived", base, NULL);
}
static PyObject *cause_of(PyObject *module, PyObject *args) {
    PyObject *value, *cause;
    if (!PyArg_ParseTuple(args, "OO", &value, &cause)) return NULL;
    Py_INCREF(cause);
    PyException_SetCause(value, cause);
    PyObject *arguments = PyException_GetArgs(value), *kept = PyException_GetCause(value);
    if (!arguments) { Py_XDECREF(kept); return NULL; }
    return Py_BuildValue("NN", arguments, kept);
}
static PyMethodDef methods[] = {
    {"raise_text", raise_text, METH_VARARGS, NULL}, {"raise_none", raise_none, METH_O, NULL},
    {"raise_value", raise_value, METH_VARARGS, NULL}, {"kinds", kinds, METH_VARARGS, NULL},
    {"call_and_describe", call_and_describe, METH_VARARGS, NULL}, {"derived", derived, METH_O, NULL},
    {"cause_of", cause_of, METH_VARARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "plainexc", NULL, -1, methods};

static PyObject *twice(PyObject *self, PyObject *unused) {
    PyObject *args = PyObject_GetAttrString(self, "args");
    if (!args) return NULL;
    PyObject *result = PySequence_Repeat(args, 2);
    Py_DECREF(args);
    return result;
}
static PyMethodDef plain_methods[] = {{"twice", twice, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyType_Slot plain_slots[] = {{Py_tp_methods, plain_methods}, {0, NULL}};

static int add(PyObject *m, const char *name, const char *full, PyObject *bases) {
    PyType_Spec spec = {full, 0, 0, Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, plain_slots};
    PyObject *type = PyType_FromSpecWithBases(&spec, bases);
    if (!type) return -1;
    if (PyModule_AddObject(m, name, type) < 0) { Py_DECREF(type); return -1; }
    return 0;
}
PyMODINIT_FUNC PyInit_plainexc(void) {
    PyObject *m = PyModule_Create(&module);
    if (!m) return NULL;
    PyObject *both = PyTuple_Pack(2, PyExc_KeyError, PyExc_ValueError);
    if (!both || add(m, "Plain", "plainexc.Plain", PyExc_Exception) < 0
        || add(m, "Os", "plainexc.Os", PyExc_OSError) < 0
        || add(m, "Key", "plainexc.Key", both) < 0
        || add(m, "Stop", "plainexc.Stop", PyExc_StopIteration) < 0
        || add(m, "Missing", "plainexc.Missing", PyExc_ImportError) < 0
        || add(m, "Quit", "plainexc.Quit", PyExc_BaseException) < 0) { Py_XDECREF(both); Py_DECREF(m); return NULL; }
    Py_DECREF(both);
    return m;
}
"""
PLAIN_PROGRAM = r"""
import sys
import traceback
import plainexc
from plainexc import Plain, Os, Key, Stop, Missing, Quit

def shown(call, *args):
    try:
        call(*args)
    except BaseException as error:
        return type(error).__name__, error.args, str(error), repr(error)
    return None

print(shown(plainexc.raise_text, Plain, "text"), shown(plainexc.raise_none, Plain))
print(shown(plainexc.raise_value, Plain, (1, 2)), shown(plainexc.raise_value, Plain, "one"))
print(shown(plainexc.raise_value, Plain, Plain(9)), shown(plainexc.raise_value, Exception, Plain(9)))
print(shown(plainexc.raise_text, Quit, "bye"), isinstance(Quit(), Exception))
error = Os(2, "no such", "name")
print(error.errno, error.strerror, error.filename, error.args, str(error), repr(error), error.twice())
print(repr(Os("only")), str(Os()), Os("only").errno)
print(str(Key("k")), repr(Key("k")), issubclass(Key, LookupError), issubclass(Key, ValueError), Key.__mro__[1:3] == (KeyError, ValueError))
print(Stop(5).value, Stop().value)
missing = Missing("gone", name="n", path="p")
print(missing.name, missing.path, missing.msg, str(missing))
print(plainexc.kinds(Plain, Exception), plainexc.kinds(Plain(), Plain), plainexc.kinds(Plain(), KeyError), plainexc.kinds(KeyError, Plain))
print(plainexc.kinds(Key("k"), (Plain, ValueError)), plainexc.kinds(3, Plain), plainexc.kinds(int, Plain))
def throw():
    raise Plain("thrown")
print(plainexc.call_and_describe(throw, Plain))
for made in (Plain, Plain("ready")):
    try:
        raise made
    except (KeyError, Plain) as error:
        print(type(error) is Plain, error.args, traceback.extract_tb(error.__traceback__)[0].name)
class Low(Plain):
    kind = "low"
    def __init__(self, first, *, extra=None):
        super().__init__(first, extra)
        self.extra = extra
low = Low(1, extra="e")
print(low.args, low.extra, low.kind, low.twice(), repr(low), str(low), vars(low))
class Mixed(Plain, ValueError):
    pass
print(Mixed("m").args, isinstance(Mixed(), ValueError), plainexc.kinds(Mixed(), ValueError))
print(plainexc.cause_of(Plain(1, 2), KeyError(3)))
Derived = plainexc.derived(Plain)
print(Derived.__name__, Derived.__module__, Derived.__bases__ == (Plain,), Derived(4).twice(), issubclass(Derived, Plain))
def steps():
    try:
        yield 1
    except Plain as error:
        yield error.args
        raise error
walk = steps()
next(walk)
print(walk.throw(Plain("in")))
try:
    next(walk)
except Plain as error:
    print("out", error.args)
try:
    try:
        raise Plain("inner")
    except Plain as error:
        raise Os(1, "outer") from error
except OSError as error:
    text = "".join(traceback.format_exception(error))
    print([line for line in text.splitlines() if not line.startswith("  ")])
plain = Plain(1)
plain.args = [3, 4]
plain.__cause__ = ValueError("c")
print(plain.args, plain.__cause__, plain.__suppress_context__, plain.with_traceback(None) is plain)
try:
    plain.args = 5
except TypeError as error:
    print("TypeError", error)
try:
    plain.nothing
except AttributeError as error:
    print(error)
plain.x = 1
print(plain.__dict__, hasattr(plain, "y"))
del plain.x
print(plain.__dict__)
try:
    raise ExceptionGroup("g", [Plain(1), ValueError(2)])
except* Plain as group:
    print([type(one).__name__ for one in group.exceptions])
except* ValueError as group:
    print("rest", group.exceptions)
class Fielded(Os):
    def __init__(self, number):
        print(self.args, self.errno)
        super().__init__(number, "made")
class Early(Os):
    def __new__(cls, number):
        return super().__new__(cls, number, "early")
    def __init__(self, number):
        super().__init__(number, "late")
for made in (Fielded(3), Early(4)):
    print(made.errno, made.strerror, made.args, str(made))
"""
PLAIN_EXPECTED = r"""
('Plain', ('text',), 'text', "Plain('text')") ('Plain', (), '', 'Plain()')
('Plain', (1, 2), '(1, 2)', 'Plain(1, 2)') ('Plain', ('one',), 'one', "Plain('one')")
('Plain', (9,), '9', 'Plain(9)') ('Plain', (9,), '9', 'Plain(9)')
('Quit', ('bye',), 'bye', "Quit('bye')") False
2 no such name (2, 'no such') [Errno 2] no such: 'name' Os(2, 'no such') (2, 'no such', 2, 'no such')
Os('only')  None
'k' Key('k') True True False
5 None
n p gone gone
(1, 0, 1) (0, 1, 1) (0, 1, 0) (1, 0, 0)
(0, 1, 1) (0, 0, 0) (0, 0, 0)
(1, 1, 1, <class 'plainexc.Plain'>, Plain('thrown'))
True () <module>
True ('ready',) <module>
(1, 'e') e low (1, 'e', 1, 'e') Low(1, 'e') (1, 'e') {'extra': 'e'}
('m',) True (0, 1, 1)
((1, 2), KeyError(3))
Derived plainexc True (4, 4) True
('in',)
out ('in',)
['Traceback (most recent call last):', 'plainexc.Plain: inner', '', 'The above exception was the direct cause of the following exception:', '', 'Traceback (most recent call last):', 'plainexc.Os: [Errno 1] outer']
(3, 4) c True True
TypeError 'int' object is not iterable
'plainexc.Plain' object has no attribute 'nothing'
{'x': 1} False
{}
['Plain']
rest (ValueError(2),)
() None
3 made (3, 'made') [Errno 3] made
4 early (4, 'early') [Errno 4] early
""".lstrip()
CASES = [
    ("statusexc", STATUS, STATUS_PROGRAM, STATUS_EXPECTED, {"_PyExc_Exception", "_PyType_GetSlot"}),
    ("plainexc", PLAIN, PLAIN_PROGRAM, PLAIN_EXPECTED, {"_PyErr_NewException", "_PyExceptionInstance_Check"}),
]


@pytest.mark.integration
@pytest.mark.parametrize("name, source, program, expected, symbols", CASES, ids=[row[0] for row in CASES])
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_reference(tmp_path, name, source, program, expected, symbols):
    run_reference(tmp_path, name, source, program, expected)


@pytest.mark.integration
@pytest.mark.parametrize("name, source, program, expected, symbols", CASES, ids=[row[0] for row in CASES])
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_extension(tmp_path, name, source, program, expected, symbols, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, name, source, program, expected, symbols, pcc_runtime_archive, monkeypatch)
