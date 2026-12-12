"""Iterators and generators have CPython 3.15's classes.

type() of a builtin iterator names the iterator class CPython uses for its
source (list_iterator, tuple_iterator, str_ascii_iterator, dict_keyiterator,
set_iterator, callable_iterator, the sequence-protocol iterator, ...) and a
generator is a generator. pcc keeps every such iterator under one object tag
and once reported them all as object. Each class is one object: two list
iterators share it, isinstance() checks it, and error messages name it. The
program must print CPython 3.15's output.
"""

import os
import subprocess

import pytest

from pcc.frontends.python.pipeline import compile_python


_PROGRAM = '''def gen():
    received = yield 1
    yield received


class Seq:
    def __getitem__(self, index):
        if index < 2:
            return index
        raise IndexError(index)


def ticks():
    return 1


samples = [iter([1]), iter((1,)), iter("ab"), iter("\\u00e9"), iter({1: 2}), iter({1}),
           iter(frozenset({1})), iter(b"a"), iter(bytearray(b"a")), iter(memoryview(b"a")),
           iter(Seq()), iter(ticks, 2), gen()]
for sample in samples:
    print(type(sample).__name__, type(sample).__mro__, repr(sample).split(" object")[0])
first = iter([1, 2])
print(type(first) is type(iter([3])), isinstance(first, type(iter([]))),
      isinstance(iter("a"), type(first)), isinstance(gen(), type(gen())), isinstance(first, object))
for attempt in (lambda: first[0], lambda: len(gen())):
    try:
        attempt()
    except TypeError as exc:
        print("TypeError", exc)
running = gen()
print(next(running), running.send(5), next(first), list(first))
'''

_EXPECTED = """list_iterator (<class 'list_iterator'>, <class 'object'>) <list_iterator
tuple_iterator (<class 'tuple_iterator'>, <class 'object'>) <tuple_iterator
str_ascii_iterator (<class 'str_ascii_iterator'>, <class 'object'>) <str_ascii_iterator
str_iterator (<class 'str_iterator'>, <class 'object'>) <str_iterator
dict_keyiterator (<class 'dict_keyiterator'>, <class 'object'>) <dict_keyiterator
set_iterator (<class 'set_iterator'>, <class 'object'>) <set_iterator
set_iterator (<class 'set_iterator'>, <class 'object'>) <set_iterator
bytes_iterator (<class 'bytes_iterator'>, <class 'object'>) <bytes_iterator
bytearray_iterator (<class 'bytearray_iterator'>, <class 'object'>) <bytearray_iterator
memory_iterator (<class 'memory_iterator'>, <class 'object'>) <memory_iterator
iterator (<class 'iterator'>, <class 'object'>) <iterator
callable_iterator (<class 'callable_iterator'>, <class 'object'>) <callable_iterator
generator (<class 'generator'>, <class 'object'>) <generator
True True False True True
TypeError 'list_iterator' object is not subscriptable
TypeError object of type 'generator' has no len()
1 5 1 [2]
"""


@pytest.fixture(scope="module")
def iterator_types_program(tmp_path_factory):
    work = tmp_path_factory.mktemp("iterator_types")
    path = work / "iterator_types.py"
    path.write_text(_PROGRAM, encoding="utf-8")
    executable = work / "iterator_types.out"
    compile_python(str(path), str(executable), backend="self",
                   ir_scaffold_mode="on")
    return executable


def test_iterator_and_generator_types_match_cpython(iterator_types_program):
    run = subprocess.run(
        [str(iterator_types_program)], capture_output=True, text=True, timeout=60,
        env=dict(os.environ, PATH="/nonexistent"),
    )
    assert (run.returncode, run.stderr) == (0, "")
    assert run.stdout == _EXPECTED
