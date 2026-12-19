"""Run the carrier and split wait with deterministic clocks and interleavings."""

import ast
from pathlib import Path

import pytest


RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime/py"


def implementation(module, names, namespace):
    path = RUNTIME / module
    nodes = [n for n in ast.parse(path.read_text()).body
             if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes} == set(names)
    for node in nodes:
        node.decorator_list = []
    exec(compile(ast.Module(nodes, type_ignores=[]), str(path), "exec"), namespace)
    return namespace


@pytest.mark.parametrize(("platform", "machine", "epoll", "winsock"), [
    ("linux", "x86_64", 1, 0), ("linux", "aarch64", 1, 0),
    ("linux", "arm64", 1, 0), ("linux", "armv7l", 0, 0),
    ("darwin", "arm64", 0, 0), ("win32", "AMD64", 0, 1),
    ("wasi", "wasm32", 0, 0),
])
def test_waitset_target_names_are_exact(platform, machine, epoll, winsock):
    def cstr(text):
        return text.encode() + b"\0"

    ns = implementation("freestanding_io_waitset.py", [
        "_name_matches", "_is_linux", "_is_linux_x86_64", "_has_linux_epoll",
        "pcc_io_waitset_wsapoll_available",
    ], {
        "i64": int, "cstr": cstr, "load_i8": bytes.__getitem__,
        "target_sys_platform": lambda: cstr(platform),
        "target_platform_machine": lambda: cstr(machine),
    })
    assert ns["_has_linux_epoll"]() == epoll
    assert ns["_is_linux_x86_64"]() == (platform == "linux" and machine == "x86_64")
    assert ns["pcc_io_waitset_wsapoll_available"]() == winsock


@pytest.mark.parametrize("timeout", [0, 400, -1])
@pytest.mark.parametrize("status", [0, 2, -1])
def test_wsapoll_preserves_full_width_handles_and_reenters_on_error(timeout, status):
    import struct

    records = bytearray(32)
    struct.pack_into("<qqqq", records, 0, 12, 1, 21, 5)
    events = []
    def poll(buffer, count, wait):
        assert count == 2 and wait == timeout
        assert struct.unpack_from("<Qhh4xQhh4x", buffer) == (
            2**40 + 12, 256, 0, 2**40 + 21, 272, 0)
        events.append("wait")
        if status == 2:
            struct.pack_into("<h", buffer, 10, 256)
            struct.pack_into("<h", buffer, 26, 16 | 1 | 2 | 4)
        return status

    ns = implementation("freestanding_windows_socket.py", [
        "_poll_interest", "_poll_ready", "socket_poll_many",
    ], {
        "i64": int, "c_ptr": memoryview,
        "ptr_add": lambda p, offset: memoryview(p)[offset:],
        "ptr_is_null": lambda p: p is None,
        "store_i64": lambda p, i, value: struct.pack_into("<q", p, i, value),
        "load_i64": lambda p, i: struct.unpack_from("<q", p, i)[0],
        "load_i32": lambda p, i: struct.unpack_from("<i", p, i)[0],
        "raw": lambda fd: fd + 2**40, "frame_address": lambda: 9,
        "blocking_enter": lambda frame: events.append(("enter", frame)) or 7,
        "blocking_leave": lambda token: events.append(("leave", token)),
        "WSAPoll": poll, "failure": lambda: -88,
    })
    run = ns["socket_poll_many"]
    assert run(None, 2, timeout) == run(records, 0, timeout) == -22
    assert run(records, 2, timeout) == (-88 if status < 0 else status)
    assert events == ([("enter", 9), "wait", ("leave", 7)] if timeout else ["wait"])
    if status >= 0:
        assert struct.unpack_from("<8xq8xq", records) == ((1, 60) if status else (0, 0))


def run_carrier(steps, *, live=1, register_at=(), during_poll=False, tick_at=(), failed_at=()):
    epoch = "pcc_vthread_io_registration_epoch_py"
    pending = "pcc_vthread_io_count_py"
    state = {epoch: 0, pending: live, "pcc_vthread_io_ready_pending_py": 0,
             "pcc_vthread_persistent_pool_stop_py": 0}
    ran = 0
    tick = 5
    polls = []
    timers = []

    def step():
        nonlocal ran, tick
        ran += 1
        assert ran <= steps
        if ran in register_at:
            state[pending] = 1
            state[epoch] += 1
        if ran in tick_at:
            tick += 1
        if ran == steps:
            state["pcc_vthread_persistent_pool_stop_py"] = 1
        return 1

    def poll(timeout):
        assert timeout == 0
        polls.append(ran)
        if during_poll and ran == 0:
            state[epoch] += 1
        return -1 if ran in failed_at else 0

    ns = implementation("py_virtual_thread_runtime.py", ["_persistent_carrier_worker"], {
        "global_addr": lambda key: key, "load_i64": lambda *args: 0,
        "load_i32": lambda *args: -1, "store_i32": lambda *args: None,
        "_counter_add": lambda *args: 0, "_counter": state.__getitem__,
        "atomic_load_i64": lambda key, off, order: state[key], "_now_ms": lambda: tick,
        "py_virtual_thread_poll_timers": lambda: timers.append(ran),
        "py_virtual_thread_poll_io": poll, "py_virtual_thread_ready_count": lambda: 96,
        "_run_ready_step": step, "null": lambda: None,
    })
    ns["_persistent_carrier_worker"](None)
    assert ran == steps and timers == polls
    return polls


@pytest.mark.parametrize("steps", [16, 64, 256])
def test_quiet_listener_allows_bounded_ready_batches(steps):
    assert run_carrier(steps) == list(range(0, steps, 8))
    assert run_carrier(steps, live=0) == list(range(0, steps, 64))


def test_new_or_replaced_wait_interrupts_next_step_even_when_count_is_unchanged():
    assert run_carrier(10, live=0, register_at=(2, 4)) == [0, 2, 4]
    assert run_carrier(10, during_poll=True) == [0, 1, 9]


def test_io_batch_rechecks_deadlines_and_retries_failed_poll():
    assert run_carrier(12, tick_at=(3, 8), failed_at=(3, 4)) == [0, 3, 4, 5, 8]


@pytest.mark.parametrize("backend", [1, 2])
@pytest.mark.parametrize("deadline", [90, 100, 110, -1])
def test_only_nonblocking_wait_avoids_thread_exit(backend, deadline):
    batch = {0: 123, 8: 3, 24: 100, 32: deadline, 48: backend}
    events = []

    def wait(*args):
        events.append("poll")
        return 0

    ns = implementation("freestanding_io_waitset.py", ["_remaining_ms", "pcc_io_waitset_wait_block"], {
        "i64": int, "ptr_is_null": lambda v: v is None, "null": lambda: None,
        "load_ptr": dict.__getitem__, "load_i64": dict.__getitem__,
        "load_i32": dict.__getitem__, "store_i64": dict.__setitem__,
        "stack_alloc": lambda n: {}, "frame_address": lambda: 1,
        "pcc_thread_blocking_enter": lambda _: events.append("exit") or 7,
        "pcc_thread_blocking_leave": lambda token: events.append(("reenter", token)),
        "_write_timeout": lambda *args: None, "kevent_call": wait, "epoll_wait": wait,
        "_monotonic_ms": lambda: 105,
    })
    assert ns["pcc_io_waitset_wait_block"]({0: backend, 72: 9}, batch) == 0
    assert events == (["poll"] if 0 <= deadline <= 100 else ["exit", "poll", ("reenter", 7)])
    assert batch[24] == 105 and batch[16] == batch[56] == 0
