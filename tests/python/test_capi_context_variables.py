"""PyContextVar_* read and write the variables that Python code sees.

pcc gave an extension an object of its own with one value for the whole
program. NumPy keeps np.errstate in such a variable, so one asyncio task's
state reached the others. The variable is a contextvars.ContextVar now, and
PyContextVar_Get answers repeated reads from a cache of the thread.
https://docs.python.org/3.15/c-api/contextvars.html
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference

EXTENSION = r"""
#include <Python.h>

static PyObject *make(PyObject *self, PyObject *args) {
    PyObject *value = PyTuple_Size(args) == 2 ? PyTuple_GetItem(args, 1) : NULL;
    return PyContextVar_New(PyUnicode_AsUTF8(PyTuple_GetItem(args, 0)), value);
}

/* get(var): the value, or "nothing" for NULL. get(var, value) passes a default. */
static PyObject *get(PyObject *self, PyObject *args) {
    PyObject *fallback = PyTuple_Size(args) == 2 ? PyTuple_GetItem(args, 1) : NULL;
    PyObject *value = NULL;
    if (PyContextVar_Get(PyTuple_GetItem(args, 0), fallback, &value) < 0) return NULL;
    return value != NULL ? value : PyUnicode_FromString("nothing");
}

static PyObject *set(PyObject *self, PyObject *args) {
    return PyContextVar_Set(PyTuple_GetItem(args, 0), PyTuple_GetItem(args, 1));
}

static PyObject *reset(PyObject *self, PyObject *args) {
    if (PyContextVar_Reset(PyTuple_GetItem(args, 0), PyTuple_GetItem(args, 1)) < 0) return NULL;
    Py_RETURN_NONE;
}

static PyMethodDef methods[] = {
    {"make", make, METH_VARARGS, NULL}, {"get", get, METH_VARARGS, NULL},
    {"set", set, METH_VARARGS, NULL}, {"reset", reset, METH_VARARGS, NULL}, {NULL, NULL, 0, NULL}
};
static PyModuleDef definition = {PyModuleDef_HEAD_INIT, "capicontext", NULL, -1, methods};
PyMODINIT_FUNC PyInit_capicontext(void) { return PyModule_Create(&definition); }
"""
PROGRAM = '''import asyncio
import contextvars
import gc
import threading

import capicontext as c

state = c.make("state", "default")
bare = c.make("bare")
print(type(state) is contextvars.ContextVar, state.name, bare.name)
print(c.get(state), c.get(state), c.get(state, "given"), state.get())
print(c.get(bare), c.get(bare, "given"), c.get(bare))

# Either side sees what the other one set.
first = c.set(state, "from C")
print(state.get(), c.get(state), c.get(state, "given"), first.old_value is contextvars.Token.MISSING)
second = state.set("from Python")
print(c.get(state), second.old_value)
c.reset(state, second)
print(c.get(state), state.get())
state.reset(first)
print(c.get(state), c.get(state, "given"))

python = contextvars.ContextVar("python", default=1)
print(c.get(python), c.set(python, 2).var is python, python.get(), c.get(python))

# Token.MISSING is a value even when passed across the C boundary.
marker = contextvars.Token.MISSING
initial = c.make("initial", marker)
print(c.get(initial) is marker, c.get(initial) is marker, c.get(bare, marker) is marker)
outer = c.set(bare, marker)
inner = bare.set("temporary")
print(outer.old_value is marker, inner.old_value is marker)
c.reset(bare, inner)
print(bare in contextvars.copy_context(), c.get(bare) is marker, c.get(bare, None) is marker)
bare.reset(outer)
print(bare in contextvars.copy_context(), c.get(bare))

for call in (lambda: c.get("text"), lambda: c.set(3, 4), lambda: c.reset(None, second),
             lambda: c.reset(state, second), lambda: c.reset(python, first)):
    try:
        call()
    except (TypeError, RuntimeError, ValueError) as error:
        print(type(error).__name__ + (": " + str(error) if type(error) is TypeError else ""))

# More variables than the cache holds, and variables at addresses used before.
many = [c.make("v" + str(i), i) for i in range(9)]
print([c.get(v) for v in many], [c.get(v) for v in many])
for i, variable in enumerate(many):
    c.set(variable, i * 10)
print([c.get(v) for v in many], [v.get() for v in many])
seen = []
for i in range(50):
    seen.append(c.get(c.make("short", i)))
print(seen == list(range(50)))


# A context holds the value; the cache does not.
class Value:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        ended.append((self.name, c.get(state)))


ended = []
token = c.set(state, Value("a"))
print(c.get(state).name, ended)
c.reset(state, token)
del token
gc.collect()
print(c.get(state), ended)


def inner():
    before = c.get(state)
    c.set(state, Value("b"))
    return before, c.get(state).name


print(contextvars.copy_context().run(inner), c.get(state))
gc.collect()
print(ended)

# Each thread has a context of its own.
c.set(state, "main")
ready, go = threading.Event(), threading.Event()
found = []


def other():
    found.append(c.get(state))
    c.set(state, "thread")
    ready.set()
    go.wait()
    found.append(c.get(state))


thread = threading.Thread(target=other, context=contextvars.Context())
thread.start()
ready.wait()
print(c.get(state))
c.set(state, "changed")
go.set()
thread.join()
print(found, c.get(state))


def loop(name, answers):
    good = True
    for i in range(2000):
        mark = c.set(state, name + str(i))
        good = good and c.get(state) == name + str(i) and c.get(state) == state.get()
        c.reset(state, mark)
        good = good and c.get(state) == "default"
    answers.append(good)


answers = []
threads = [threading.Thread(target=loop, args=(str(n), answers), context=contextvars.Context()) for n in range(4)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print(answers, c.get(state))


# Tasks interleave, each in a copy of the context that made it.
async def task(name, delay):
    seen = [c.get(state)]
    mark = c.set(state, name)
    for _ in range(3):
        await asyncio.sleep(delay)
        seen.append(c.get(state))
    c.reset(state, mark)
    return seen + [c.get(state)]


async def main():
    print(await asyncio.gather(task("one", 0.003), task("two", 0.002), task("three", 0)))
    print(c.get(state))


asyncio.run(main())
print(c.get(state))
'''
EXPECTED = '''True state bare
default default given default
nothing given nothing
from C from C from C True
from Python from C
from C from C
default given
1 True 2 2
True True True
True True
True True True
False nothing
TypeError: an instance of ContextVar was expected
TypeError: an instance of ContextVar was expected
TypeError: an instance of ContextVar was expected
RuntimeError
RuntimeError
[0, 1, 2, 3, 4, 5, 6, 7, 8] [0, 1, 2, 3, 4, 5, 6, 7, 8]
[0, 10, 20, 30, 40, 50, 60, 70, 80] [0, 10, 20, 30, 40, 50, 60, 70, 80]
True
a []
default [('a', 'default')]
('default', 'b') default
[('a', 'default'), ('b', 'default')]
main
['default', 'thread'] changed
[True, True, True, True] changed
[['changed', 'one', 'one', 'one', 'changed'], ['changed', 'two', 'two', 'two', 'changed'], ['changed', 'three', 'three', 'three', 'changed']]
changed
changed
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_context_variables(tmp_path):
    run_reference(tmp_path, "capicontext", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_context_variables(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "capicontext", EXTENSION, PROGRAM, EXPECTED,
               {"_PyContextVar_New", "_PyContextVar_Get", "_PyContextVar_Set", "_PyContextVar_Reset"},
               pcc_runtime_archive, monkeypatch)
