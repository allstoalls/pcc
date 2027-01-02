"""Python classes over C types, and C types over Python exceptions.

They have the slots, the dictionary, the pickled form and the constructor that
CPython gives them.
https://docs.python.org/3/reference/datamodel.html#slots
https://docs.python.org/3/library/pickle.html#object.__reduce_ex__
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
#include <structmember.h>
#include <datetime.h>

typedef struct { PyObject_HEAD long value; } Holder;

static PyObject *holder_new(PyTypeObject *type, PyObject *args, PyObject *keywords) {
    long value = 0;
    if (!PyArg_ParseTuple(args, "|l", &value)) return NULL;
    Holder *made = (Holder *)type->tp_alloc(type, 0);
    if (made) made->value = value;
    return (PyObject *)made;
}
static void holder_dealloc(PyObject *self) {
    PyTypeObject *type = Py_TYPE(self);
    type->tp_free(self);
    Py_DECREF(type);
}
static PyObject *holder_args(PyObject *self, PyObject *unused) { return Py_BuildValue("(l)", ((Holder *)self)->value); }
static PyObject *holder_state(PyObject *self, PyObject *unused) { return PyLong_FromLong(((Holder *)self)->value); }
static PyObject *holder_set(PyObject *self, PyObject *state) {
    ((Holder *)self)->value = PyLong_AsLong(state);
    if (PyErr_Occurred()) return NULL;
    Py_RETURN_NONE;
}
static PyMemberDef members[] = {{"value", T_LONG, offsetof(Holder, value), 0, NULL}, {NULL}};
static PyMethodDef with_args[] = {{"__getnewargs__", holder_args, METH_NOARGS, NULL}, {NULL}};
static PyMethodDef with_state[] = {{"__getstate__", holder_state, METH_NOARGS, NULL}, {"__setstate__", holder_set, METH_O, NULL}, {NULL}};
static PyType_Slot args_slots[] = {
    {Py_tp_new, holder_new}, {Py_tp_dealloc, holder_dealloc}, {Py_tp_members, members}, {Py_tp_methods, with_args}, {0, NULL}};
static PyType_Slot state_slots[] = {
    {Py_tp_new, holder_new}, {Py_tp_dealloc, holder_dealloc}, {Py_tp_members, members}, {Py_tp_methods, with_state}, {0, NULL}};
static PyType_Slot bare_slots[] = {{Py_tp_new, holder_new}, {Py_tp_dealloc, holder_dealloc}, {Py_tp_members, members}, {0, NULL}};
static PyType_Slot empty_slots[] = {{Py_tp_dealloc, holder_dealloc}, {0, NULL}};
#define FLAGS (Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE)
static PyType_Spec specs[] = {
    {"nativesub.WithArgs", sizeof(Holder), 0, FLAGS, args_slots}, {"nativesub.WithState", sizeof(Holder), 0, FLAGS, state_slots},
    {"nativesub.Bare", sizeof(Holder), 0, FLAGS, bare_slots}, {"nativesub.Empty", sizeof(PyObject), 0, FLAGS, empty_slots}};

/* An exception whose own tp_new calls that of ValueError. */
static PyObject *fault_type;
static PyObject *fault_new(PyTypeObject *type, PyObject *args, PyObject *keywords) {
    long code;
    if (!PyArg_ParseTuple(args, "l", &code)) return NULL;
    PyObject *message = PyUnicode_FromFormat("fault %ld", code), *inner = message ? PyTuple_Pack(1, message) : NULL;
    PyObject *made = inner ? ((PyTypeObject *)PyExc_ValueError)->tp_new(type, inner, NULL) : NULL;
    Py_XDECREF(message);
    Py_XDECREF(inner);
    if (made) *(long *)PyObject_GetTypeData(made, (PyTypeObject *)fault_type) = code;
    return made;
}
static PyObject *fault_code(PyObject *self, void *closure) {
    return PyLong_FromLong(*(long *)PyObject_GetTypeData(self, (PyTypeObject *)fault_type));
}
static PyGetSetDef fault_getset[] = {{"code", fault_code, NULL, NULL, NULL}, {NULL}};
static PyType_Slot fault_slots[] = {{Py_tp_new, fault_new}, {Py_tp_getset, fault_getset}, {0, NULL}};
static PyType_Spec fault_spec = {"nativesub.Fault", -(int)sizeof(long), 0, FLAGS, fault_slots};

/* A time zone whose own tp_new calls that of datetime.tzinfo. */
static PyObject *zone_type;
static PyObject *zone_new(PyTypeObject *type, PyObject *args, PyObject *keywords) {
    long minutes = 0;
    if (!PyArg_ParseTuple(args, "|l", &minutes)) return NULL;
    PyObject *none = PyTuple_New(0), *made = none ? PyDateTimeAPI->TZInfoType->tp_new(type, none, NULL) : NULL;
    Py_XDECREF(none);
    if (made) *(long *)PyObject_GetTypeData(made, (PyTypeObject *)zone_type) = minutes;
    return made;
}
static PyObject *zone_offset(PyObject *self, PyObject *when) {
    return PyDelta_FromDSU(0, (int)*(long *)PyObject_GetTypeData(self, (PyTypeObject *)zone_type) * 60, 0);
}
static PyMethodDef zone_methods[] = {{"utcoffset", zone_offset, METH_O, NULL}, {NULL}};
static PyType_Slot zone_slots[] = {{Py_tp_new, zone_new}, {Py_tp_methods, zone_methods}, {0, NULL}};
static PyType_Spec zone_spec = {"nativesub.Zone", -(int)sizeof(long), 0, FLAGS, zone_slots};

static PyObject *make(PyObject *module, PyObject *args) {
    PyObject *type, *given;
    if (!PyArg_ParseTuple(args, "O!O!", &PyType_Type, &type, &PyTuple_Type, &given)) return NULL;
    return ((PyTypeObject *)type)->tp_new((PyTypeObject *)type, given, NULL);
}
static PyObject *size(PyObject *module, PyObject *value) { return PyLong_FromSsize_t(Py_SIZE(value)); }
static PyObject *with_metaclass(PyObject *module, PyObject *meta) {
    static PyType_Slot slots[] = {{0, NULL}};
    static PyType_Spec spec = {"nativesub.Made", 0, 0, FLAGS, slots};
    return PyType_FromMetaclass((PyTypeObject *)meta, module, &spec, NULL);
}
static PyObject *text(PyObject *module, PyObject *count) {
    Py_ssize_t length = PyLong_AsSsize_t(count);
    PyObject *made = PyUnicode_New(length, 127);
    if (made == NULL) return NULL;
    for (Py_ssize_t at = 0; at < length; at++) PyUnicode_WRITE(PyUnicode_KIND(made), PyUnicode_DATA(made), at, 'a' + at % 26);
    return made;
}
static PyObject *plain_set(PyObject *module, PyObject *args) {
    PyObject *object, *name, *value = NULL;
    if (!PyArg_ParseTuple(args, "OO|O", &object, &name, &value)) return NULL;
    if (PyObject_GenericSetAttr(object, name, value) < 0) return NULL;
    Py_RETURN_NONE;
}
static PyObject *plain_get(PyObject *module, PyObject *args) {
    PyObject *object, *name;
    if (!PyArg_ParseTuple(args, "OO", &object, &name)) return NULL;
    return PyObject_GenericGetAttr(object, name);
}
static PyObject *utf8(PyObject *module, PyObject *value) {
    Py_ssize_t length;
    const char *text = PyUnicode_AsUTF8AndSize(value, &length);
    return text ? PyBytes_FromStringAndSize(text, length) : NULL;
}
static PyObject *again(PyObject *module, PyObject *function) { return PyObject_CallOneArg(function, function); }
static PyMethodDef functions[] = {
    {"plain_set", plain_set, METH_VARARGS, NULL}, {"plain_get", plain_get, METH_VARARGS, NULL},
    {"utf8", utf8, METH_O, NULL}, {"again", again, METH_O, NULL},
    {"make", make, METH_VARARGS, NULL}, {"size", size, METH_O, NULL},
    {"with_metaclass", with_metaclass, METH_O, NULL}, {"text", text, METH_O, NULL}, {NULL}};

static int fill(PyObject *module) {
    for (int at = 0; at < 4; at++) {
        PyObject *type = PyType_FromSpec(&specs[at]);
        if (!type) return -1;
        int bad = PyModule_AddObjectRef(module, strchr(specs[at].name, '.') + 1, type);
        Py_DECREF(type);
        if (bad) return -1;
    }
    fault_type = PyType_FromSpecWithBases(&fault_spec, PyExc_ValueError);
    if (!fault_type || PyModule_AddObjectRef(module, "Fault", fault_type) < 0) return -1;
    PyDateTime_IMPORT;
    if (!PyDateTimeAPI) return -1;
    zone_type = PyType_FromSpecWithBases(&zone_spec, (PyObject *)PyDateTimeAPI->TZInfoType);
    return zone_type ? PyModule_AddObjectRef(module, "Zone", zone_type) : -1;
}
static PyModuleDef_Slot slots[] = {{Py_mod_exec, fill}, {0, NULL}};
static struct PyModuleDef module = {PyModuleDef_HEAD_INIT, "nativesub", NULL, 0, functions, slots};
PyMODINIT_FUNC PyInit_nativesub(void) { return PyModuleDef_Init(&module); }
"""
PROGRAM = r"""
import copy
import datetime
import gc
import pickle
import weakref

import nativesub


def tries(function):
    try:
        print(function())
    except Exception as error:
        print(type(error).__name__, error)


class More(nativesub.WithArgs):
    pass


class One(nativesub.WithArgs):
    __slots__ = ("a", "__private", "b")

    def hide(self):
        self.__private = 5
        return self.__private


class Two(One):
    __slots__ = "c"


class Three(Two):
    pass


class Four(nativesub.Bare):
    __slots__ = ("d", "__dict__")


class Five(nativesub.Bare):
    __slots__ = ("e", "__weakref__")


class Six(nativesub.Bare):
    __slots__ = ()


class Named(nativesub.Bare):
    __slots__ = {"doc": "what it is"}


print("- pickle and copy")


def show(name, obj):
    for protocol in range(6):
        try:
            back = pickle.loads(pickle.dumps(obj, protocol))
            print(name, protocol, type(back) is type(obj), [getattr(back, n, None) for n in ("value", "__dict__", "a")])
        except Exception as error:
            print(name, protocol, type(error).__name__, error)
    for function in (copy.copy, copy.deepcopy):
        try:
            back = function(obj)
            print(name, function.__name__, type(back) is type(obj), getattr(back, "value", None))
        except Exception as error:
            print(name, function.__name__, type(error).__name__, error)


more, one = More(7), One(8)
more.x = [1]
one.a = "a"
show("args", nativesub.WithArgs(4))
show("state", nativesub.WithState(5))
show("bare", nativesub.Bare(6))
show("empty", nativesub.Empty())
show("more", more)
show("slots", one)
print([part if not callable(part) else part.__name__ for part in more.__reduce_ex__(2)])
print(one.__getstate__(), Six(1).__getstate__(), nativesub.Empty().__getstate__())

print("- slots")
o = One(3)
tries(lambda: o.a)
o.a, o.b = [1], "b"
print(o.a, o.b, o.hide(), o._One__private, o.value)
tries(lambda: setattr(o, "zz", 1))
tries(lambda: o.__dict__)
del o.a
tries(lambda: o.a)
tries(lambda: delattr(o, "a"))
t = Two(4)
t.a, t.c = 1, 2
print(t.a, t.c, t.value)
tries(lambda: setattr(t, "d", 1))
h = Three(5)
h.a, h.c, h.free = 1, 3, 4
print(h.a, h.c, h.free, h.__dict__, h.value)
f = Four(6)
f.d, f.other = 1, 2
print(f.d, f.other, f.__dict__)
v = Five(7)
v.e = 9
held = weakref.ref(v)
print(held() is v, v.e)
del v
gc.collect()
print(held())
tries(lambda: setattr(Six(1), "x", 1))
n = Named(2)
n.doc = 3
print(n.doc, Named.__slots__, type(One.a).__name__, One.a)
for body in ({"__slots__": ("a",), "a": 1}, {"__slots__": (1,)}, {"__slots__": 5}, {"__slots__": ("a b",)},
             {"__slots__": ("__dict__", "__dict__")}):
    tries(lambda: type("Bad", (nativesub.Bare,), body).__name__)


class Dead:
    def __del__(self):
        print("dead")


o.a = Dead()
del o
gc.collect()
print("after")
t.a, t.c = t, Dead()
del t
gc.collect()
print("cycle gone")

print("- dir")
root = set(dir(object))
for shown in (nativesub.WithArgs, nativesub.WithState(1), h, Named):
    print(sorted(set(dir(shown)) - root))
print(sorted(root - set(dir(nativesub.Bare(1)))))

print("- exceptions")


class Worse(nativesub.Fault):
    pass


for kind in (nativesub.Fault, Worse):
    try:
        raise kind(12)
    except ValueError as error:
        print(type(error).__name__, error, error.args, error.code)
tries(nativesub.Fault)

print("- time zones")


class Place(nativesub.Zone):
    def __new__(cls, minutes, name):
        made = super().__new__(cls, minutes)
        made.name = name
        return made

    def tzname(self, when):
        return self.name

    def dst(self, when):
        return datetime.timedelta(0)


when = datetime.datetime(2026, 1, 2, 3, tzinfo=nativesub.Zone(90))
print(when.isoformat(), isinstance(when.tzinfo, datetime.tzinfo), nativesub.Zone.__mro__[1])
print(when.astimezone(Place(-60, "west")).strftime("%H:%M %Z %z"))

print("- tp_new of Python classes")


class Plain:
    def __init__(self):
        print("not called")


class Made:
    def __new__(cls, *args):
        made = super().__new__(cls)
        made.args = args
        return made


class Text(str):
    pass


class Pair(tuple):
    pass


class Meta(type):
    pass


print(type(nativesub.make(Plain, ())).__name__, nativesub.make(Made, (1, 2)).args)
print(repr(nativesub.make(Text, ("t",))), nativesub.make(Pair, ((1, 2),)), nativesub.make(int, ("12",)))
print(type(nativesub.with_metaclass(Meta)).__name__, nativesub.with_metaclass(Meta).__name__)

print("- sizes")


class Data(bytes):
    pass


class Room(bytearray):
    pass


class Items(list):
    pass


print([nativesub.size(value) for value in (Data(b"abc"), Room(b"abcd"), Items([1, 2]), Pair((1, 2, 3, 4, 5)), b"ab", (1,))])
print(nativesub.text(30), nativesub.text(0) == "", nativesub.text(5) == "abcde", hash(nativesub.text(5)) == hash("abcde"))

print("- generic attributes")


class Locked:
    level = 1

    def __init__(self):
        object.__setattr__(self, "kept", 2)

    def __setattr__(self, name, value):
        raise AttributeError("locked")

    def __delattr__(self, name):
        raise AttributeError("locked")

    def __getattribute__(self, name):
        return "mine"

    def __getattr__(self, name):
        return "late"


class Lax(nativesub.WithArgs):
    def __setattr__(self, name, value):
        raise AttributeError("lax")

    def __getattribute__(self, name):
        return "lax"


for target in (Locked(), Lax(3)):
    tries(lambda: setattr(target, "a", 1))
    print(nativesub.plain_set(target, "a", 5), target.a, nativesub.plain_get(target, "a"))
    print(nativesub.plain_get(target, "__dict__"), nativesub.plain_get(target, "__class__").__name__)
    print(nativesub.plain_set(target, "a"))
    tries(lambda: nativesub.plain_get(target, "a"))
    tries(lambda: nativesub.plain_set(target, "a"))

print("- text and recursion")
print(nativesub.utf8("a\u00e9\U0001f600"))
for text in ("\ud800", "ab\udfffc", "\ud83d\ude00"):
    tries(lambda: nativesub.utf8(text))


def deeper(function):
    return nativesub.again(function)


try:
    deeper(deeper)
except RecursionError as error:
    print(type(error).__name__)
print(nativesub.again(lambda function: "still works"))


def named():
    class Local(nativesub.WithArgs):
        def __new__(cls, *args):
            return super().__new__(cls, *args)

        def __class_getitem__(cls, item):
            return cls.__name__, item

    return Local


def change(cls, name, value=None):
    if value is None:
        delattr(cls, name)
    else:
        setattr(cls, name, value)
    return cls.__name__, cls.__qualname__, [name for name in vars(cls) if "name" in name], repr(cls)


print("- names")
Local = named()
Given = type("Given", (nativesub.WithArgs,), {"__module__": "m", "__qualname__": "k.Given"})
print(Local, Local.__qualname__, "__qualname__" in vars(Local), Local(8).value, Local[3], Given, Given.__qualname__, "__qualname__" in vars(Given))
print([type(vars(Local)[name]).__name__ for name in ("__new__", "__class_getitem__")], hasattr(Local(8), "__qualname__"))
tries(lambda: change(Local, "__qualname__", "a.b"))
tries(lambda: change(Local, "__name__", "New"))
for name, value in (("__qualname__", 3), ("__name__", 3.5), ("__qualname__", None)):
    tries(lambda: change(Given, name, value))
tries(lambda: type("Bad", (nativesub.WithArgs,), {"__qualname__": 5}))
"""
OUTPUT = """\
- pickle and copy
args 0 TypeError cannot pickle 'WithArgs' object
args 1 TypeError cannot pickle 'WithArgs' object
args 2 True [4, None, None]
args 3 True [4, None, None]
args 4 True [4, None, None]
args 5 True [4, None, None]
args copy True 4
args deepcopy True 4
state 0 TypeError cannot pickle 'WithState' object
state 1 TypeError cannot pickle 'WithState' object
state 2 True [5, None, None]
state 3 True [5, None, None]
state 4 True [5, None, None]
state 5 True [5, None, None]
state copy True 5
state deepcopy True 5
bare 0 TypeError cannot pickle 'Bare' object
bare 1 TypeError cannot pickle 'Bare' object
bare 2 TypeError cannot pickle 'nativesub.Bare' object
bare 3 TypeError cannot pickle 'nativesub.Bare' object
bare 4 TypeError cannot pickle 'nativesub.Bare' object
bare 5 TypeError cannot pickle 'nativesub.Bare' object
bare copy TypeError cannot pickle 'nativesub.Bare' object
bare deepcopy TypeError cannot pickle 'nativesub.Bare' object
empty 0 True [None, None, None]
empty 1 True [None, None, None]
empty 2 True [None, None, None]
empty 3 True [None, None, None]
empty 4 True [None, None, None]
empty 5 True [None, None, None]
empty copy True None
empty deepcopy True None
more 0 TypeError 'More' object cannot be interpreted as an integer
more 1 TypeError 'More' object cannot be interpreted as an integer
more 2 True [7, {'x': [1]}, None]
more 3 True [7, {'x': [1]}, None]
more 4 True [7, {'x': [1]}, None]
more 5 True [7, {'x': [1]}, None]
more copy True 7
more deepcopy True 7
slots 0 TypeError 'One' object cannot be interpreted as an integer
slots 1 TypeError 'One' object cannot be interpreted as an integer
slots 2 True [8, None, 'a']
slots 3 True [8, None, 'a']
slots 4 True [8, None, 'a']
slots 5 True [8, None, 'a']
slots copy True 8
slots deepcopy True 8
['__newobj__', (<class '__main__.More'>, 7), {'x': [1]}, None, None]
(None, {'a': 'a'}) None None
- slots
AttributeError 'One' object has no attribute 'a'
[1] b 5 5 3
AttributeError 'One' object has no attribute 'zz' and no __dict__ for setting new attributes
AttributeError 'One' object has no attribute '__dict__'
AttributeError 'One' object has no attribute 'a'
AttributeError a
1 2 4
AttributeError 'Two' object has no attribute 'd' and no __dict__ for setting new attributes
1 3 4 {'free': 4} 5
1 2 {'other': 2}
True 9
None
AttributeError 'Six' object has no attribute 'x' and no __dict__ for setting new attributes
3 {'doc': 'what it is'} member_descriptor <member 'a' of 'One' objects>
ValueError 'a' in __slots__ conflicts with class variable
TypeError __slots__ items must be strings, not 'int'
TypeError 'int' object is not iterable
TypeError __slots__ must be identifiers
TypeError __dict__ slot disallowed: we already got one
dead
after
dead
cycle gone
- dir
['__getnewargs__', '__module__', '__slotnames__', 'value']
['__module__', '__setstate__', 'value']
['_One__private', '__dict__', '__firstlineno__', '__getnewargs__', '__module__', '__slotnames__', '__slots__', '__static_attributes__', '__weakref__', 'a', 'b', 'c', 'free', 'hide', 'value']
['__firstlineno__', '__module__', '__slotnames__', '__slots__', '__static_attributes__', 'doc', 'value']
[]
- exceptions
Fault 12 (12,) 12
Worse 12 (12,) 12
TypeError function takes exactly 1 argument (0 given)
- time zones
2026-01-02T03:00:00+01:30 True <class 'datetime.tzinfo'>
00:30 west -0100
- tp_new of Python classes
Plain (1, 2)
't' (1, 2) 12
Meta Made
- sizes
[3, 4, 2, 5, 2, 1]
abcdefghijklmnopqrstuvwxyzabcd True True True
- generic attributes
AttributeError locked
None mine 5
{'kept': 2, 'a': 5} Locked
None
AttributeError 'Locked' object has no attribute 'a'
AttributeError 'Locked' object has no attribute 'a'
AttributeError lax
None lax 5
{'a': 5} Lax
None
AttributeError 'Lax' object has no attribute 'a'
AttributeError 'Lax' object has no attribute 'a'
- text and recursion
b'a\\xc3\\xa9\\xf0\\x9f\\x98\\x80'
UnicodeEncodeError 'utf-8' codec can't encode character '\\ud800' in position 0: surrogates not allowed
UnicodeEncodeError 'utf-8' codec can't encode character '\\udfff' in position 2: surrogates not allowed
UnicodeEncodeError 'utf-8' codec can't encode characters in position 0-1: surrogates not allowed
RecursionError
still works
- names
<class '__main__.named.<locals>.Local'> named.<locals>.Local False 8 ('Local', 3) <class 'm.k.Given'> k.Given False
['staticmethod', 'classmethod'] False
('Local', 'a.b', [], "<class '__main__.a.b'>")
('New', 'a.b', [], "<class '__main__.a.b'>")
TypeError can only assign string to Given.__qualname__, not 'int'
TypeError can only assign string to Given.__name__, not 'float'
TypeError cannot delete '__qualname__' attribute of type 'Given'
TypeError type __qualname__ must be a str, not int
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a C compiler driver")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "nativesub", EXTENSION, PROGRAM, OUTPUT)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "nativesub", EXTENSION, PROGRAM, OUTPUT, {"_PyObject_GetTypeData", "_PyType_FromMetaclass", "_PyUnicode_New"},
               pcc_runtime_archive, monkeypatch)
