"""Of several threads, the only one that runs works as the one thread of a process does."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tests.owned_c_execution import compile_owned_c_with_runtime
from tests.python.program_comparison import assert_same_as_cpython

WORDS = r"""
#include "py_runtime.h"
#include <stdio.h>

extern int64_t pcc_thread_start(void **, void *(*)(void *), void *);
extern int64_t pcc_thread_join(void *, void **);
extern void pcc_list_lock(PyObject *list);
extern void pcc_list_unlock(PyObject *list);
extern int32_t pcc_one_runs, pcc_one_runs_holds;
extern int32_t pcc_container_lock_stripes[];
static int waits, go, ran;

static void *peer(void *unused) {
    (void)unused;
    int64_t entered = pcc_thread_blocking_enter(__builtin_frame_address(0));
    __atomic_store_n(&waits, 1, __ATOMIC_RELEASE);
    while (!__atomic_load_n(&go, __ATOMIC_ACQUIRE)) {}
    pcc_thread_blocking_leave(entered);
    __atomic_store_n(&ran, 1, __ATOMIC_RELEASE);
    return NULL;
}

static void polls(int64_t us) {
    int64_t end = pcc_runtime_monotonic_us() + us;
    while (pcc_runtime_monotonic_us() < end) { pcc_thread_safepoint_gate(); pcc_thread_safepoint_turn(); }
}

int main(void) {
    void *thread;
    PyObject *list = py_list_new(0);
    if (!list || pcc_current_thread_id() <= 0 || pcc_thread_start(&thread, peer, NULL) != 0) return 1;
    while (!__atomic_load_n(&waits, __ATOMIC_ACQUIRE)) pcc_thread_safepoint_turn();
    polls(1000);
    /* The other one waits, so this one runs alone and only counts a lock. */
    if (pcc_one_runs != 1) return 2;
    pcc_list_lock(list);
    if (pcc_one_runs_holds != 1) return 3;
    __atomic_store_n(&go, 1, __ATOMIC_RELEASE);
    /* It does not run again inside that lock. */
    polls(20000);
    if (pcc_one_runs != 1 || __atomic_load_n(&ran, __ATOMIC_ACQUIRE)) return 4;
    pcc_list_unlock(list);
    if (pcc_one_runs_holds != 0) return 5;
    /* A poll inside the runtime keeps the word, one of the program does not. */
    for (int i = 0; i < 1000; i++) pcc_thread_safepoint();
    if (pcc_one_runs != 1 || __atomic_load_n(&ran, __ATOMIC_ACQUIRE)) return 6;
    while (!__atomic_load_n(&ran, __ATOMIC_ACQUIRE)) pcc_thread_safepoint_turn();
    void *result;
    if (pcc_thread_join(thread, &result) != 0) return 7;
    py_decref(list);
    puts("alone, then not");
    return 0;
}
"""


@pytest.mark.integration
def test_the_word_follows_the_threads_that_run(tmp_path, threaded_pcc_runtime_archive):
    source, binary = tmp_path / "words.c", tmp_path / "words"
    source.write_text(WORDS, encoding="utf-8")
    compile_owned_c_with_runtime(source, binary, runtime_archive=Path(threaded_pcc_runtime_archive))
    for _ in range(20):
        run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
        assert (run.returncode, run.stdout, run.stderr) == (0, "alone, then not\n", "")


#: Each step waits for what another thread does only after a while. A wait that
#: kept the others from running would not end.
WAITS = r'''
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time


def later(act, *args):
    def run():
        time.sleep(0.02)
        act(*args)
    thread = threading.Thread(target=run)
    thread.start()
    return thread


def take_all(fd, sizes):
    while True:
        got = os.read(fd, 65536)
        if not got:
            break
        sizes.append(len(got))


def full_pipe():
    reading, writing = os.pipe()
    sizes = []
    thread = later(take_all, reading, sizes)
    data, sent = b"x" * 1_000_000, 0
    while sent < len(data):
        sent += os.write(writing, data[sent:])
    os.close(writing)
    thread.join()
    os.close(reading)
    return sum(sizes)


def give(path, text):
    with open(path, "w") as out:
        out.write(text)


def children(folder):
    place = os.path.join(folder, "pipe")
    os.mkfifo(place)
    thread = later(give, place, "one")
    got = subprocess.check_output(["/bin/cat", place])
    thread.join()
    thread = later(give, place, "two")
    child = subprocess.Popen(["/bin/cat", place], stdout=subprocess.DEVNULL)
    code = child.wait()
    thread.join()
    thread = later(give, place, "three")
    with open(place) as source:
        text = source.read()
    thread.join()
    return got, code, text


def arrived():
    seen = []
    signal.signal(signal.SIGUSR1, lambda number, frame: seen.append(number == signal.SIGUSR1))

    def send():
        while not seen:
            os.kill(os.getpid(), signal.SIGUSR1)
            time.sleep(0.01)
    thread = later(send)
    signal.pause()
    thread.join()
    return all(seen)


def count(limit: int) -> int:
    total: int = 0
    i: int = 0
    while i < limit:
        total = total + (i & 3)
        i = i + 1
    return total


def busy_loop():
    """A loop on machine integers lets the others run."""
    ticks, done = [], threading.Event()

    def tick():
        while not done.is_set():
            time.sleep(0.001)
            ticks.append(1)
    thread = threading.Thread(target=tick)
    thread.start()
    limit = 400_000_000 if sys.implementation.name == "pcc" else 4_000_000
    total = count(limit)
    during = len(ticks)
    done.set()
    thread.join()
    return total == limit // 4 * 6, during > 3


def busy_objects():
    ticks, done = [], threading.Event()

    def tick():
        while not done.is_set():
            time.sleep(0.001)
            ticks.append(1)
    thread = threading.Thread(target=tick)
    thread.start()
    end, kept = time.monotonic() + 0.1, {}
    while time.monotonic() < end:
        kept[len(kept) % 100] = [str(len(kept))]
    during = len(ticks)
    done.set()
    thread.join()
    return during > 3


print("pipe", full_pipe())
with tempfile.TemporaryDirectory() as folder:
    print("children", children(folder))
print("signal", arrived())
print("loops", busy_loop(), busy_objects())
'''


@pytest.mark.integration
def test_others_run_while_a_thread_waits_or_computes(tmp_path, python_program_compiler, pcc_runtime_archive):
    assert_same_as_cpython(tmp_path, {"main.py": WAITS}, python_program_compiler, pcc_runtime_archive)


STRESS = Path(__file__).parent / "fixtures" / "threads_take_turns_program.py"


@pytest.mark.integration
def test_threads_of_every_kind_take_turns(tmp_path, python_program_compiler, pcc_runtime_archive):
    assert_same_as_cpython(
        tmp_path, {"main.py": STRESS.read_text(encoding="utf-8")}, python_program_compiler, pcc_runtime_archive)
