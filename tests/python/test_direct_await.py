"""Coroutine completion through await and send, Language Reference 3.4."""

import subprocess
import sys


PROGRAM = """
import gc

events = []


class Request:
    def __await__(self):
        received = yield "pause"
        return received


class Payload:
    def __init__(self, value):
        self.value = value

    def __del__(self):
        events.append(self.value)


async def child(item, pause):
    if pause:
        answer = await Request()
        if answer is not None:
            return answer
    return item


async def parent(item, pause):
    result = await child(item, pause)
    gc.collect()
    return result


async def thrown():
    try:
        await child(None, True)
    except KeyError as e:
        return e.args[0]


async def bad():
    raise StopIteration(18)


async def converted():
    try:
        await bad()
    except RuntimeError as e:
        return isinstance(e.__cause__, StopIteration)


def drive(item, pause):
    coro = parent(item, pause)
    if pause:
        print(coro.send(None))
    try:
        coro.send(None)
    except StopIteration as stop:
        print(stop.value is item)
    try:
        coro.send(None)
    except RuntimeError as error:
        print(str(error))


def exercise():
    for pause in (False, True):
        for item in (None, 0, 1 << 90, (1, 2), [], Payload(pause)):
            drive(item, pause)
    other = parent(None, True)
    print(other.send(None))
    sent = []
    try:
        other.send(sent)
    except StopIteration as stop:
        print(stop.value is sent)
    c = thrown()
    print(c.send(None))
    try:
        c.throw(KeyError("yes"))
    except StopIteration as stop:
        print(stop.value)
    try:
        converted().send(None)
    except StopIteration as stop:
        print(stop.value)


exercise()
gc.collect()
print(sorted(events))
"""


def test_direct_await_matches_cpython(tmp_path, python_program_compiler, pcc_runtime_archive):
    source = tmp_path / "await_return.py"
    output = tmp_path / "await_return.out"
    source.write_text(PROGRAM, encoding="utf-8")
    ref = subprocess.run([sys.executable, "-I", "-S", str(source)],
                         check=True, timeout=20, capture_output=True)
    python_program_compiler(str(source), str(output), backend="self", runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(output)], timeout=20, capture_output=True)
    assert (result.returncode, result.stdout, result.stderr) == (0, ref.stdout, ref.stderr)
