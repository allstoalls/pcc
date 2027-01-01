"""PEP 525 and PEP 380 share a resume word without sharing the payload."""

from dataclasses import replace
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace

import pytest

from pcc.frontends.python.codegen.generator_lowering import _state_word
from pcc.ir.eqsat import async_yield
from pcc.proof import eqsat_yield
from pcc.runtime.py.py_abi_constants import PY_TYPE_COROUTINE, PY_TYPE_GEN
from tests.python.runtime_body_model import RUNTIME, load_functions
from tests.python.test_async_call_publication import _emit

LAYOUT = (1 << 22, 1 << 42, 1 << 62)


def test_extraction_binds_the_payload_and_the_layout(monkeypatch):
    assert async_yield.checked_layout(*LAYOUT) == list(LAYOUT)
    for i in range(3):
        changed = list(LAYOUT)
        changed[i] //= 2
        assert async_yield.checked_layout(*changed) is None
    state, mark, value, step = async_yield._search(LAYOUT[2])
    for bad in ((state, mark, value, replace(step, operands=(2, 1))),
                (state, replace(mark, value=0), value, step), (value, step)):
        monkeypatch.setattr(async_yield, "_search", lambda tag: bad)
        assert async_yield.checked_layout(*LAYOUT) is None


def test_the_compiler_only_elides_its_own_wrapper_after_acceptance(monkeypatch):
    def body():
        ir = _emit("async def probe(value):\n    reply = yield value\n    await reply\n    yield value\n")
        return ir.split("async_body_1__gen_resume(ptr %gen, ptr %frame) {", 1)[1].split("\n}")[0]

    fast = body()
    assert "__pcc_builtin_async_yield(" not in fast
    words = [int(w) for w in re.findall(r"store i64 (\d+), ptr %gen.exit.state", fast)]
    assert [eqsat_yield.fields(w)[3] for w in words] == [1, 0, 1]
    assert [eqsat_yield.fields(w)[0] for w in words] == [1, 2, 3]
    assert [eqsat_yield.fields(w)[1] > 0 for w in words] == [False, True, False]
    monkeypatch.setattr(eqsat_yield, "accepts", lambda layout: False)
    assert body().count("__pcc_builtin_async_yield(") == 2


def test_actual_resume_and_coroutine_readers_at_the_state_boundaries():
    class Delegation(Exception):
        pass

    def delegate(size):
        raise Delegation

    gen = load_functions(RUNTIME / "py_gen.py", (
        "py_gen_state", "py_gen_line", "_gen_waits", "_gen_resume",
    ), {
        "ptr_is_null": lambda obj: obj is None,
        "is_tagged_int": lambda obj: False,
        "load_i32": lambda obj, at: PY_TYPE_GEN,
        "load_i64": lambda obj, at: obj[at],
        "_set_send_value": lambda obj, value: obj.update(sent=value),
        "_gen_run": lambda obj: obj["sent"],
        "stack_alloc": delegate,
    }, local_helpers=False)
    coro = load_functions(RUNTIME / "py_coroutine.py", ("py_coroutine_async_yielded",), {
        "ptr_is_null": lambda obj: obj is None,
        "_type_of": lambda obj: PY_TYPE_COROUTINE,
        "load_i32": lambda obj, at: obj[at],
        "load_i64": lambda obj, at: obj[at],
        "py_coroutine_body": lambda obj: obj[48],
    }, local_helpers=False)
    read = coro["py_coroutine_async_yielded"]
    token = object()
    for line in (0, 1, (1 << 20) - 1):
        host = SimpleNamespace(
            module=SimpleNamespace(source_span=SimpleNamespace(line=line)), _stands_for_c_code=lambda: False,
        )
        for resume in (1, (1 << 21) - 1):
            marked = _state_word(host, resume, yield_layout=list(LAYOUT))
            assert 0 < marked < 1 << 63
            for word, cell, route in (
                (marked, 0, 1),
                (_state_word(host, resume), 0, 0),
                (_state_word(host, resume, 0), 1, 0),
                (_state_word(host, resume, (1 << 20) - 2) | LAYOUT[2], (1 << 20) - 1, 2),
            ):
                state = {32: word}
                assert eqsat_yield.fields(word)[:3] == [resume, cell, line]
                assert eqsat_yield.route(eqsat_yield.fields(word), 17)[0] == route
                assert gen["py_gen_state"](state) == gen["py_gen_state"]({32: -word}) == resume
                assert gen["py_gen_line"](state) == gen["py_gen_line"]({32: -word}) == line
                assert gen["_gen_waits"](state) == 0
                assert read({60: -2, 48: state}) == (-1 if cell else int(route == 1))
                assert read({60: 1, 48: state}) == 0
                if route == 2:
                    with pytest.raises(Delegation):
                        gen["_gen_resume"](state, token)
                else:
                    assert gen["_gen_resume"](state, token) is token
            assert gen["_gen_waits"]({32: _state_word(host, resume, waits=True)}) == 1


PROGRAM = """
async def exchange(token):
    try:
        reply = yield token
        again = await Pause(reply)
        try:
            yield again
        except LookupError as exc:
            yield exc
    finally:
        seen.append(await Pause(token))


class Pause:
    def __init__(self, value):
        self.value = value

    def __await__(self):
        return (yield self.value)


def outcome(step, value):
    try:
        return ("paused", step.send(value))
    except StopIteration as stop:
        return ("delivered", stop.value)


def main():
    data = []
    gen = exchange(data)
    first = gen.__anext__()
    tag, result = outcome(first, None)
    print(tag, result is data, gen.ag_running)
    try:
        first.send(None)
    except RuntimeError as error:
        print(str(error))
    sent = {}
    step = gen.asend(sent)
    tag, result = outcome(step, None)
    print(tag, result is sent, gen.ag_running, gen.ag_await is not None)
    try:
        gen.__anext__().send(None)
    except RuntimeError as error:
        print(str(error))
    tag, result = outcome(step, data)
    print(tag, result is data, gen.ag_running, gen.ag_await is None)
    reason = LookupError("injected")
    tag, result = outcome(gen.athrow(reason), None)
    print(tag, result is reason)
    close = gen.aclose()
    tag, result = outcome(close, None)
    print(tag, result is data)
    print(outcome(close, sent), seen[0] is sent, gen.ag_frame is None)


async def bare():
    yield
    yield (1, 2)


seen = []
main()
other = bare()
print(outcome(other.__anext__(), None))
print(outcome(other.asend(None), None))
print(outcome(other.aclose(), None))


class Listener:
    def __await__(self):
        return self

    def __iter__(self):
        return self

    def __next__(self):
        return "ready"

    def send(self, value):
        events.append("method")
        raise StopIteration(value)


class Descriptor:
    def __get__(self, instance, owner):
        events.append("load")
        return instance.receive


class Custom(Listener):
    send = Descriptor()

    def receive(self, value):
        events.append("receive")
        raise failure


async def request(listener):
    return await listener


def override(value):
    events.append("shadow")
    raise StopIteration(value)


# An await is free to pass an object of the fallback wrapper's own type.
try:
    from _pcc_async import Yielded
except ImportError:
    class Yielded:
        def __init__(self, value):
            self.value = value


async def relay(token):
    yield await Pause(token)


wrapped = Yielded("user payload")
stream = relay(wrapped)
step = stream.__anext__()
tag, result = outcome(step, None)
print(tag, result is wrapped)
tag, result = outcome(step, wrapped)
print(tag, result is wrapped)
print(outcome(stream.aclose(), None))

events = []
failure = LookupError("user send")
item = []
listener = Listener()
task = request(listener)
print(task.send(None))
print(outcome(task, item)[1] is item)
task = request(listener)
print(task.send(None))
listener.send = override
print(outcome(task, item)[1] is item)
task = request(Custom())
print(task.send(None))
try:
    task.send(item)
except LookupError as caught:
    print(caught is failure)
print(events)
"""


@pytest.mark.integration
def test_yields_and_awaits_pass_identical_objects_on_distinct_paths(
    tmp_path: Path, python_program_compiler, pcc_runtime_archive,
):
    source = tmp_path / "mixed_suspensions.py"
    output = tmp_path / "mixed_suspensions"
    source.write_text(PROGRAM)
    reference = subprocess.run([sys.executable, "-I", "-S", str(source)], check=True, timeout=20, capture_output=True)
    python_program_compiler(str(source), str(output), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(output)], timeout=20, capture_output=True)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, reference.stdout, reference.stderr)
