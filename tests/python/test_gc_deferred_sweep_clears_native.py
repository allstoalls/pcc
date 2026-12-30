"""The collector thread clears and destroys a settled sweep's plain garbage.

Specification: docs/project-intent.md (five-GC lifetime equality); Python
language reference 3.1 (objects are never destroyed while reachable) and
the threading and weakref library documentation. A GC1-GC3 automatic sweep
that ran no finalizer or weak callback leaves its eligible candidates
(instances, lists, dicts, tuples, bytearrays, idle Locks and Events)
uncleared to the collector thread, which clears each right before its
teardown (pcc_gc_concurrent_sweep_slice) while the mutators run. Generators
whose close runs no user code (finished or never started) are among them.

The program builds cycles of those kinds from four threads, keeps a rotating
set of survivors whose contents it checks, and gives one early object a weak
callback so that one sweep takes the clearing path in the stopped world. The
printed results must equal CPython's.
"""
from __future__ import annotations

import os
import subprocess
import sys

PROGRAM = '''import threading
import weakref


class Node:
    def __init__(self, value):
        self.value = value
        self.peer = None
        self.items = [value, str(value), (value, value + 1)]
        self.table = {"value": value, "half": value // 2}


callbacks = [0]
callback_lock = threading.Lock()


def note(ref):
    with callback_lock:
        callbacks[0] += 1


def countdown(n):
    while n > 0:
        yield n
        n -= 1


def churn(tid, rounds, kept):
    total = 0
    k = 0
    refs = []
    while k < rounds:
        value = tid * 1000000 + k
        a = Node(value)
        b = Node(value + 1)
        a.peer = b
        b.peer = a
        lock = threading.Lock()
        event = threading.Event()
        buffer = bytearray(b"x" * (k % 48))
        holder = {"a": a, "buffer": buffer, "pair": [a, b], "lock": lock, "event": event}
        a.holder = holder
        # A finished and a never-started generator: neither one's close
        # runs user code, so the collector thread may destroy them.
        total += sum(countdown(k % 5))
        holder["pending"] = countdown(k % 3)
        with lock:
            total += len(holder["pair"]) + len(buffer)
        if not event.is_set():
            total += 1
        if tid == 0 and k == 0:
            # One weak callback: the collection that sees its referent die
            # clears in the stopped world; the others (the program makes
            # about four) are settled.
            refs.append(weakref.ref(b, note))
        if k % 64 == 0:
            kept[k % 8] = a
        k += 1
    checked = 0
    for node in kept:
        if node is not None:
            if node.peer.peer is not node or node.items[1] != str(node.value):
                return -1
            if node.table["half"] != node.value // 2 or node.holder["a"] is not node:
                return -1
            checked += 1
    return total * 100 + checked


results = [0, 0, 0, 0]
survivors = [[None] * 8 for _ in range(4)]


def worker(tid):
    results[tid] = churn(tid, 30000, survivors[tid])


threads = [threading.Thread(target=worker, args=(t,)) for t in range(4)]
for t in threads:
    t.start()
for t in threads:
    t.join()
print(results)
print(sum(1 for group in survivors for node in group if node is not None))
'''


def _env() -> dict[str, str]:
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    return env


def test_settled_sweeps_leave_plain_garbage_uncleared_to_the_collector_thread(tmp_path):
    src = tmp_path / "deferred_sweep.py"
    src.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, str(src)], text=True, capture_output=True, timeout=300, env=_env()
    )
    assert expected.returncode == 0, expected.stderr
    assert "-1" not in expected.stdout.splitlines()[0]
    exe = tmp_path / "deferred_sweep.bin"
    built = subprocess.run(
        ["uv", "run", "pcc", "--backend", "self", "--ir-scaffold=on", str(src), "-o", str(exe)],
        text=True, capture_output=True, timeout=900, env=_env(),
    )
    assert built.returncode == 0, built.stderr
    env = _env()
    run = subprocess.run([str(exe)], text=True, capture_output=True, timeout=180, env=env)
    assert run.returncode == 0, (run.stdout, run.stderr)
    assert run.stdout == expected.stdout, (run.stdout, expected.stdout)
