"""When ``with`` and ``async with`` let go of a manager and its value.

CPython drops both as the block is left, before the next statement runs, and
drops the value of ``as (a, b)`` also if the assignment fails. That assignment
is part of the block: the manager's exit answers its failure.
"""

import pytest

from tests.python.program_comparison import assert_same_as_cpython

_MANAGERS = '''\
import asyncio
log = []
class R:
    def __init__(self, name): self.name = name
    def __enter__(self): log.append("+" + self.name); return None
    def __exit__(self, *a): log.append("-" + self.name); return a[0] is KeyError
    async def __aenter__(self): log.append("+" + self.name); return None
    async def __aexit__(self, *a): await asyncio.sleep(0); log.append("-" + self.name); return a[0] is KeyError
    def __del__(self): log.append("gone " + self.name)
def plain():
    with R("p"): log.append("in")
    log.append("after")
def early():
    for i in range(2):
        with R("e%d" % i):
            if i: return log.append("returning")
        log.append("after")
def gen():
    with R("g"): yield 1
    log.append("after"); yield 2
    for i in range(2):
        with R("l%d" % i):
            if i: break
            yield 3
        log.append("loop end")
    log.append("after loop"); yield 4
    with R("swallow"):
        yield 5
        raise KeyError
    log.append("after swallow"); yield 6
    try:
        with R("raise"):
            yield 7
            raise ValueError("v")
    except ValueError: log.append("caught")
    yield 8
    with R("two1"), R("two2") as x: yield 9
    log.append("after two")
async def co():
    async with R("c"): await asyncio.sleep(0)
    log.append("after"); await asyncio.sleep(0)
    for i in range(3):
        async with R("l%d" % i):
            if i == 0: continue
            if i == 1: await asyncio.sleep(0)
            if i == 2: break
        log.append("loop end")
    log.append("after loop"); await asyncio.sleep(0)
    async with R("swallow"):
        raise KeyError
    log.append("after swallow"); await asyncio.sleep(0)
    try:
        async with R("raise"): raise ValueError("v")
    except ValueError: log.append("caught")
    await asyncio.sleep(0)
    async with R("two1"), R("two2"): await asyncio.sleep(0)
    log.append("after two")
    with R("sync in co"): await asyncio.sleep(0)
    log.append("after sync in co")
    with R("sync in co, no await"): pass
    log.append("after that")
    async with R("return"):
        return log.append("returning")
class Value:
    def __init__(self, name): self.name = name
    def __del__(self): log.append("gone value " + self.name)
    def __bool__(self): log.append("asked " + self.name); return True
class V(R):
    async def __aenter__(self): log.append("+" + self.name); return Value(self.name)
    async def __aexit__(self, *a): log.append("-" + self.name + str(a[0])); return Value("exit " + self.name)
class Target:
    def __setattr__(self, name, value): raise ValueError("no " + name)
async def values():
    async with V("unused"): log.append("in")
    log.append("after")
    async with V("used") as v: log.append("in " + v.name); v = None; log.append("dropped")
    log.append("after")
    try:
        async with R("propagates") as Target().x: log.append("never")
    except ValueError as e: log.append(str(e))
    async with V("nested"):
        async with V("inner"): raise KeyError("k")
        log.append("between")
    log.append("end")
class Fails:
    async def __aenter__(self): return None
    async def __aexit__(self, *a): log.append("leaving"); raise OSError("exit failed")
async def failing():
    try:
        async with Fails(): pass
    except OSError as e: log.append(repr(e) + repr(e.__context__))
    log.append("next")
    try:
        async with Fails(): raise KeyError("body")
    except OSError as e: log.append(repr(e) + repr(e.__context__))
    log.append("end")
def show(name):
    print(name, log); log.clear()
plain(); show("plain")
early(); show("early")
for v in gen(): log.append(v)
show("gen")
g = gen(); next(g); g.close(); show("closed"); del g; show("deleted")
asyncio.run(co()); show("co")
asyncio.run(values()); show("values")
asyncio.run(failing()); show("failing")
'''

_TARGETS = '''\
import asyncio
log = []
class Value:
    def __init__(self, name): self.name = name
    def __del__(self): log.append("gone " + self.name)
class V:
    def __init__(self, name): self.name = name
    async def __aenter__(self): return Value(self.name)
    async def __aexit__(self, *a): return True
    def __enter__(self): return Value(self.name)
    def __exit__(self, *a): return True
async def co():
    async with V("C") as (a, b): log.append("never")
    log.append("end C")
    async with V("C2") as log["x"]: log.append("never")
    log.append("end C2")
async def loop():
    for i in range(3):
        async with V("L%d" % i) as [a, *b]: log.append("never")
        log.append("turn")
def sync(n):
    for i in range(n):
        with V("S%d" % i) as (a, b): log.append("never")
        log.append("turn")
    with V("S") as [a, b]: log.append("never")
    log.append("end S")
def gen():
    with V("G") as (a, b): yield "never"
    yield 1
    with V("G2") as (a, b): yield "never"
    yield 2
def fine():
    d = {}
    class P(V):
        def __enter__(self): return Value(self.name), 2
    with P("F") as (a, b): log.append(a.name); del a; log.append(b)
    with P("F2") as d["x"]: log.append("in")
    d.clear(); log.append("end")
def show(name): print(name, log); log.clear()
asyncio.run(co()); show("co")
asyncio.run(loop()); show("loop")
sync(2); show("sync")
for v in gen(): log.append(v)
show("gen")
fine(); show("fine")
with V("M") as (a, b): pass
show("module")
class K:
    with V("K") as (a, b): pass
    show("class")
    print([n for n in dir() if "pcc" in n])
'''


@pytest.mark.parametrize("program", [_MANAGERS, _TARGETS], ids=["managers", "targets"])
def test_with_lets_go_as_cpython_does(tmp_path, python_program_compiler, pcc_runtime_archive, program):
    assert_same_as_cpython(tmp_path, {"main.py": program}, python_program_compiler, pcc_runtime_archive)
