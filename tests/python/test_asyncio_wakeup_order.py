"""A Future wakes its waiting Task in the deferred completion callback."""

import asyncio
import contextvars
import subprocess
import sys

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime
from tests.python.test_native_asyncio_taskgroup import model


BODY = '''
slot = contextvars.ContextVar("slot", default="parent")

async def receive(gate, events):
    slot.set("child")
    me = asyncio.current_task()
    try:
        value = await gate
        events.append(("value", value))
    except LookupError as error:
        events.append(("error", str(error)))
    except asyncio.CancelledError as cancelled:
        events.append(("cancelled", me.cancelling(), cancelled.args))
    events.append(("resumed", slot.get(), me is asyncio.current_task()))
    await asyncio.sleep(0)
    events.append(("finished", slot.get()))

async def scenario(mode):
    loop = asyncio.get_running_loop()
    gate = loop.create_future()
    events = []
    child = asyncio.create_task(receive(gate, events))
    await asyncio.sleep(0)
    if mode == "error":
        gate.set_exception(LookupError("marker"))
    elif mode == "cancel":
        child.cancel()
    else:
        gate.set_result(42)
        if mode == "late":
            child.cancel("late")
    events.append(("deferred", slot.get()))
    loop.call_soon(events.append, "next callback")
    await asyncio.sleep(0)
    events.append(("next turn", slot.get(), child.done()))
    await child
    return events

async def cancel_and_return(message):
    asyncio.current_task().cancel(message)
    return "unobserved"

async def finishing(message):
    child = asyncio.create_task(cancel_and_return(message))
    try:
        return await child
    except asyncio.CancelledError as error:
        return child.done(), child.cancelled(), child.cancelling(), error.args
'''
PROGRAM = "import asyncio\nimport contextvars\n" + BODY + '''
for mode in ("value", "error", "cancel", "late"):
    print(mode, asyncio.run(scenario(mode)))
for reason in (None, "return"):
    print(asyncio.run(finishing(reason)))
'''


def observe(api, mode):
    namespace = {"asyncio": api, "contextvars": contextvars}
    exec(BODY, namespace)
    return api.run(namespace["scenario"](mode))


@pytest.mark.parametrize("mode", ["value", "error", "cancel", "late"])
def test_wakeup_turn_matches_cpython(model, mode):
    expected = observe(asyncio, mode)
    assert expected[0] == ("deferred", "parent")
    assert expected[2] == ("resumed", "child", True)
    assert expected[3] == "next callback"
    assert expected[-1] == ("finished", "child")
    assert observe(model, mode) == expected


@pytest.mark.parametrize("reason", [None, "return"])
def test_cancel_before_return_matches_cpython(model, reason):
    def run(api):
        namespace = {"asyncio": api, "contextvars": contextvars}
        exec(BODY, namespace)
        return api.run(namespace["finishing"](reason))

    expected = run(asyncio)
    assert expected[:3] == (True, True, 1)
    assert run(model) == expected


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_native_wakeup_turn_matches_cpython(
    tmp_path, capfd, request, python_program_compiler, explicit_owned_runtime,
):
    oracle = subprocess.run(
        [sys.executable, "-I", "-c", PROGRAM], timeout=15, check=True,
        text=True, capture_output=True,
    )
    assert oracle.stderr == ""
    lane = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, oracle.stdout, tmp_path, python_program_compiler,
                         lane, explicit_owned_runtime, capfd, provenance_probe="2")
