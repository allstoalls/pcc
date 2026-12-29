"""Ordinary async calls hand coroutine ownership to registered output slots."""
from __future__ import annotations

import subprocess
import sys

import pytest

from tests.python.test_slot_call_operand_roots import _emit, _probe_function


@pytest.mark.parametrize("source", (
    "async def value():\n    return 42\n"
    "def probe():\n    return slot_operand_probe(value())\n",
    "async def value() -> int:\n    return 42\n"
    "def probe():\n    return slot_operand_probe(value())\n",
    "class Worker:\n    async def value(self):\n        return 42\n"
    "def probe(worker: Worker):\n    return slot_operand_probe(worker.value())\n",
    "class Worker:\n    @staticmethod\n    async def value():\n        return 42\n"
    "def probe():\n    return slot_operand_probe(Worker.value())\n",
    "class Worker:\n    @classmethod\n    async def value(cls):\n        return 42\n"
    "def probe():\n    return slot_operand_probe(Worker.value())\n",
))
def test_async_coroutine_construction_uses_owned_output(source):
    body = _probe_function(_emit(source))
    assert "@py_obj_call_value_roots(" in body
    assert "@py_coroutine_new_resumable(" not in body
    assert "@py_cpy_" not in body


def test_async_generator_binds_the_body_once():
    body = _probe_function(_emit("async def probe(value, *, other=1):\n    yield value + other\n"))
    assert body.count("@py_coroutine_new_resumable(") == 1
    assert "@py_func_new_static_def(" not in body
    assert "@py_func_new_signature_slots(" not in body
    lines = body.splitlines()
    index = next(i for i, line in enumerate(lines) if "@py_coroutine_new_resumable(" in line)
    result = lines[index].split()[0]
    assert lines[index + 1].strip().startswith("store ptr " + result + ", ptr ")


def test_async_generator_lifetime_matches_cpython(tmp_path, python_program_compiler, pcc_runtime_archive):
    source = tmp_path / "async_body.py"
    output = tmp_path / "async_body.out"
    source.write_text("""
events = []


def step(awaitable):
    try:
        awaitable.send(None)
    except StopIteration as done:
        return done.value


async def stream(value, /, *extra, factor=1, **options):
    events.append("started")
    try:
        reply = yield (value * factor, extra, options["key"])
        yield reply
    finally:
        events.append("finished")


def make(offset):
    async def nested(value):
        yield offset + value
    return nested


g = stream(2, 4, factor=3, key="name")
print(g.__name__, g.__qualname__, g.ag_code.co_name, g.ag_frame.f_generator is g)
print(g.ag_running, g.ag_suspended, g.ag_await, events)
print(step(g.__anext__()), g.ag_suspended, events)
sent = []
print(step(g.asend(sent)) is sent)
print(step(g.aclose()), g.ag_frame, events)
early = stream(1)
print(step(early.aclose()), early.ag_frame, events)
left = make(2)(3)
right = make(7)(4)
print(left.__qualname__, step(right.__anext__()), step(left.__anext__()))
print(step(left.aclose()), step(right.aclose()))
""", encoding="utf-8")
    ref = subprocess.run([sys.executable, "-I", "-S", str(source)],
                         check=True, timeout=20, capture_output=True)
    python_program_compiler(str(source), str(output), backend="self", runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(output)], timeout=20, capture_output=True)
    assert (result.returncode, result.stdout, result.stderr) == (0, ref.stdout, ref.stderr)
