"""A class made in a generator or a coroutine reads its body's names from the
class namespace first, compared with CPython. A handler that is active around
the class, and around a suspension after it, keeps its exception."""

from __future__ import annotations

import pytest

from tests.python.cpython_comparison import run_both

PROGRAMS = {
    "generator": r'''
import sys

kind = "module"


def make(word):
    outer = word * 2

    class First:
        inner = outer
        copied = inner
        shown = kind
        size = len(inner)

    yield First.inner, First.copied, First.shown, First.size
    try:
        raise ValueError(word)
    except ValueError as error:
        class Second(First):
            kind = "own"
            seen = kind
            held = str(sys.exception())
            size = len(outer) + 1

        yield Second.seen, Second.held, Second.size, Second.copied
        yield repr(error), repr(sys.exception())
    yield repr(sys.exception())


for part in make("ab"):
    print(part)


def missing():
    try:
        class Broken:
            value = absent
    except NameError as error:
        yield str(error), repr(error.__context__)
    yield "after"


print(list(missing()))
''',
    "coroutine": r'''
import asyncio


class Server:
    def __init__(self):
        self.seen = {}

    async def open(self, address, data):
        class Protocol(asyncio.DatagramProtocol):
            limit = len(data)
            both = limit + 1

            def __init__(prot, first):
                prot.first = first
                self.seen[address] = prot

            def received(prot):
                return prot.first, prot.limit, prot.both, address

        await asyncio.sleep(0)
        make = lambda: Protocol(data)
        await asyncio.sleep(0)
        return make().received()


server = Server()
print(asyncio.run(server.open("here", b"abc")), list(server.seen))
''',
}


@pytest.mark.integration
@pytest.mark.parametrize("name", tuple(PROGRAMS))
def test_local_class_in_a_generator_matches_cpython(tmp_path, threaded_pcc_runtime_archive, name):
    run_both(tmp_path, threaded_pcc_runtime_archive, PROGRAMS[name])
