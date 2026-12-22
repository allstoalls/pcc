"""Concurrent public set mutations: preserve ownership and visible contents."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from pcc.frontends.python.pipeline import compile_python


PROGRAM = '''import gc
import threading

def drain(shared, ready, start, output):
    saved = shared.pop
    ready.set()
    start.wait()
    while True:
        try:
            value = saved()
        except KeyError:
            break
        output.append(value)
        if len(output) == 1:
            gc.collect()

def edit(shared, ready, start):
    ready.set()
    start.wait()
    for i in range(40):
        shared.clear()
        shared.update([i, i + 1, i + 2])
        if i % 5 == 0:
            gc.collect()

def inspect(shared, ready, start, observed):
    ready.set()
    start.wait()
    for i in range(40):
        if not shared.isdisjoint([-100]):
            observed.append("unexpected")
        # Each snapshot is coherent even if the size changes between calls.
        values = list(shared)
        if len(values) != len(set(values)):
            observed.append("duplicate")
    observed.append("complete")

class NoHash:
    def __hash__(self):
        if self.sealed:
            raise ValueError("unexpected rehash")
        return 9
    def __eq__(self, other):
        if self.sealed:
            raise ValueError("unexpected equality")
        return self is other
    def __init__(self):
        self.sealed = False

def main():
    shared = set(range(64))
    left = []
    right = []
    ready1 = threading.Event()
    ready2 = threading.Event()
    start = threading.Event()
    a = threading.Thread(target=drain, args=(shared, ready1, start, left))
    b = threading.Thread(target=drain, args=(shared, ready2, start, right))
    a.start()
    b.start()
    ready1.wait()
    ready2.wait()
    start.set()
    a.join()
    b.join()
    print(len(shared), sorted(left + right) == list(range(64)))
    ready1 = threading.Event()
    ready2 = threading.Event()
    start = threading.Event()
    observed = []
    a = threading.Thread(target=edit, args=(shared, ready1, start))
    b = threading.Thread(target=inspect, args=(shared, ready2, start, observed))
    a.start()
    b.start()
    ready1.wait()
    ready2.wait()
    start.set()
    a.join()
    b.join()
    print(sorted(shared), observed)
    key = NoHash()
    shared = {key}
    key.sealed = True
    print(shared.pop() is key, len(shared))
    try:
        shared.pop()
    except KeyError:
        print("empty pop")
main()
'''


def test_two_threads_exhaust_and_replace_the_same_public_set(tmp_path: Path, pcc_runtime_archive):
    source = tmp_path / "shared_set.py"
    binary = tmp_path / "shared_set"
    source.write_text(PROGRAM, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], text=True, capture_output=True, timeout=15)
    assert reference.returncode == 0 and not reference.stderr, reference.stderr
    assert reference.stdout.splitlines() == ["0 True", "[39, 40, 41] ['complete']", "True 0", "empty pop"]
    compile_python(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    for gc in (0,):
        run = subprocess.run([str(binary)], text=True, capture_output=True, timeout=15,
                             env=dict(os.environ, PCC_GC_BACKEND=str(gc)))
        assert run.returncode == 0 and not run.stderr, (gc, run.returncode, run.stderr)
        assert run.stdout == reference.stdout, (gc, run.stdout)



SHARED_COPY = '''import threading

def copy_set(shared, result):
    try:
        for i in range(400):
            values = list(shared)
            if len(values) != len(set(values)):
                raise ValueError("duplicate")
            extended = [-1]
            extended.extend(shared)
        result.append("set copied")
    except RuntimeError as error:
        result.append(str(error))

def copy_dict(shared, result):
    try:
        for i in range(400):
            list(shared)
            list(shared.keys())
            list(shared.values())
            list(shared.items())
        result.append("dict copied")
    except RuntimeError as error:
        result.append(str(error))

def main():
    numbers = set(range(50))
    table = {i: str(i) for i in range(50)}
    result = []
    stop = threading.Event()

    def change():
        i = 100
        while not stop.is_set():
            numbers.add(i)
            table[i] = "new"
            numbers.discard(i)
            table.pop(i)
            i = 100 + (i + 1) % 50

    writer = threading.Thread(target=change)
    readers = [threading.Thread(target=copy_set, args=(numbers, result)),
               threading.Thread(target=copy_dict, args=(table, result))]
    writer.start()
    for reader in readers:
        reader.start()
    for reader in readers:
        reader.join()
    stop.set()
    writer.join()
    print(sorted(result))

main()
'''


def test_list_copies_a_set_or_dict_that_another_thread_changes(tmp_path: Path, pcc_runtime_archive):
    """Each copy is one step, as under CPython, so none sees a size change."""
    source = tmp_path / "shared_copy.py"
    binary = tmp_path / "shared_copy"
    source.write_text(SHARED_COPY, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], text=True, capture_output=True, timeout=60)
    assert (run.returncode, run.stdout, run.stderr) == (0, "['dict copied', 'set copied']\n", "")


def test_native_set_clear_detaches_before_key_destructor_reentry(tmp_path: Path, pcc_runtime_archive):
    # Ordinary RC runs qualifying finalizers synchronously. Do not require
    # other collectors to mimic its scheduling; moving/retention are covered
    # separately by the real selected GC4 and five-backend public programs.
    source = tmp_path / "clear_callback.py"
    exe = tmp_path / "clear_callback"
    source.write_text('''import gc
active = {17, 19}
events = []
class Released:
    def __init__(self, label):
        self.label = label
    def __hash__(self):
        return self.label
    def __del__(self):
        events.append(17 in active or 19 in active)
        active.add(777)
        gc.collect()
def fill():
    active.add(Released(1))
    active.add(Released(2))
def run():
    fill()
    saved_clear = active.clear
    saved_clear()
    gc.collect()
    print(len(events), any(events), len(active), 777 in active)
run()
''', encoding="utf-8")
    ref = subprocess.run([sys.executable, str(source)], text=True, capture_output=True, timeout=10)
    assert ref.returncode == 0 and ref.stdout.strip() == "2 False 1 True", (ref.stdout, ref.stderr)
    compile_python(str(source), str(exe), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(exe)], text=True, capture_output=True, timeout=15,
                         env=dict(os.environ, PCC_GC_BACKEND="0"))
    assert run.returncode == 0 and run.stdout == ref.stdout and not run.stderr, (run.stdout, run.stderr)


TYPED_MUTATORS = '''import gc
class Payload:
    def __init__(self, value):
        self.value = value
    def __hash__(self):
        return self.value

def typed_pop(shared: set):
    return shared.pop()

def typed_clear(shared: set):
    return shared.clear()

def dynamic_pop(shared):
    return shared.pop()

def main():
    obj = Payload(31)
    saved = {obj}.pop()
    gc.collect()
    print(saved is obj, saved.value)
    print(typed_pop({Payload(32)}).value)
    print(dynamic_pop({Payload(33)}).value)
    print(typed_clear({Payload(34)}) is None)
    try:
        typed_pop(set())
    except KeyError:
        print("original key error")
    def pop_through_callee(value):
        return value
    s = {Payload(35)}
    print(pop_through_callee(s.pop()).value, len(s))
main()
'''

def test_public_pop_and_clear_keep_original_method_result_and_error(tmp_path: Path, pcc_runtime_archive):
    source = tmp_path / "set_result.py"
    binary = tmp_path / "set_result"
    source.write_text(TYPED_MUTATORS, encoding="utf-8")
    ref = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=15)
    assert ref.returncode == 0 and not ref.stderr, ref.stderr
    assert ref.stdout.splitlines() == ["True 31", "32", "33", "True", "original key error", "35 0"]
    compile_python(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15,
                             env=dict(os.environ, PCC_GC_BACKEND=str(backend)))
        assert run.returncode == 0 and not run.stderr, (backend, run.stdout, run.stderr)
        assert run.stdout == ref.stdout, (backend, run.stdout)
