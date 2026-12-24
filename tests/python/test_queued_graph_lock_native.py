"""Native queued graph handoff, stop admission, reuse, and nested depth.

One binary uses the real graph word: runtime helpers that run inside a graph
transaction must see that same owner. Cold queue metadata is inspected only
while the test's fast owner prevents any queued owner from dequeuing.
"""
from pathlib import Path
import hashlib
import json
import os

import pytest

from tests.owned_c_execution import compile_owned_c_with_runtime
from tests.python.process_timeout import run_process_group_timeout


SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern int64_t pcc_thread_start(void **, void *(*)(void *), void *);
extern int64_t pcc_thread_join(void *, void **);
extern int64_t pcc_py_gc_minor_graph_lock_depth(void);
extern void pcc_thread_graph_lock_acquire_for(void *, int64_t);
extern int64_t pcc_thread_graph_lock_release(void *);
extern int32_t g_pcc_py_gc_minor_graph_lock;
extern void *pcc_graph_wait_context_head_py;

/* Named private queue ABI for this invariant witness, matching the kernel.
 * Context fields: actual word +0, immutable next +8, atomic tail +16. */
enum { CONTEXT_WORD = 0, CONTEXT_NEXT = 8, CONTEXT_TAIL = 16, ROUNDS = 300 };
static int64_t entered, stop_completed, late_entered, failure, counter;
static int64_t order[3];
static int64_t handoff_payload;
struct Worker { int64_t id; int64_t rounds; };
static struct Worker workers[4];

static int64_t now(void) { return pcc_runtime_monotonic_us(); }
static void fail(int64_t code) { __atomic_store_n(&failure, code, __ATOMIC_RELEASE); }
static void *context_for_graph(void) {
    void *context = (void *)(uintptr_t)__atomic_load_n((uintptr_t *)&pcc_graph_wait_context_head_py, __ATOMIC_ACQUIRE);
    while (context) {
        void *key = *(void **)((char *)context + CONTEXT_WORD);
        if (key == (void *)&g_pcc_py_gc_minor_graph_lock) return context;
        context = *(void **)((char *)context + CONTEXT_NEXT);
    }
    return 0;
}
static uint64_t tail(void) {
    void *context = context_for_graph();
    if (!context) return 0;
    return __atomic_load_n((uint64_t *)((char *)context + CONTEXT_TAIL), __ATOMIC_ACQUIRE);
}
static int wait_tail_changes(uint64_t previous) {
    int64_t deadline = now() + 5000000;
    while (tail() == previous) {
        if (now() >= deadline) return 0;
        pcc_thread_safepoint();
    }
    return 1;
}
static void *queued_once(void *argument) {
    struct Worker *worker = (struct Worker *)argument;
    pcc_py_gc_minor_graph_lock();
    /* This read precedes entered's atomic RMW: the graph ownership edge
       itself must publish the preceding queued owner's plain write. */
    if (handoff_payload != worker->id) fail(24);
    handoff_payload = worker->id + 1;
    if (__atomic_load_n(&g_pcc_py_gc_minor_graph_lock, __ATOMIC_ACQUIRE) != 1) fail(25);
    /* Workers 1 and 2 queued behind worker 0, and 2 behind 1, before main
       released: a holder that acquired through the queue sees them, never
       its own node, which stays the tail until a later waiter links. */
    int64_t position = __atomic_fetch_add(&entered, 1, __ATOMIC_ACQ_REL);
    if (position < 0 || position >= 3) fail(20);
    else order[position] = worker->id;
    if (pcc_py_gc_minor_graph_lock_depth() != 1 || pcc_thread_no_park_depth() != 1) fail(21);
    pcc_py_gc_minor_graph_unlock();
    if (pcc_py_gc_minor_graph_lock_depth() != 0 || pcc_thread_no_park_depth() != 0) fail(22);
    return 0;
}
static void *late_newcomer(void *unused) {
    (void)unused;
    __atomic_store_n(&late_entered, 1, __ATOMIC_RELEASE);
    pcc_py_gc_minor_graph_lock();
    if (pcc_py_gc_minor_graph_lock_depth() != 1 || pcc_thread_no_park_depth() != 1) fail(23);
    pcc_py_gc_minor_graph_unlock();
    return 0;
}
static void *stopper(void *unused) {
    (void)unused;
    if (pcc_stop_the_world() != 0) { fail(30); return 0; }
    /* All linked waiters had to finish graph work/dequeue before parking. */
    if (__atomic_load_n(&entered, __ATOMIC_ACQUIRE) != 3 || tail() != 0) fail(31);
    if (__atomic_load_n(&g_pcc_py_gc_minor_graph_lock, __ATOMIC_ACQUIRE) != 0) fail(32);
    void *late = 0;
    if (pcc_thread_start(&late, late_newcomer, 0) != 0) {
        fail(33);
        pcc_resume_world();
        return 0;
    }
    int64_t deadline = now() + 5000000;
    while (pcc_thread_registration_waiter_count() == 0 && now() < deadline) { }
    if (pcc_thread_registration_waiter_count() != 1
            || __atomic_load_n(&late_entered, __ATOMIC_ACQUIRE) != 0) fail(34);
    __atomic_store_n(&stop_completed, 1, __ATOMIC_RELEASE);
    pcc_resume_world();
    void *result = 0;
    if (pcc_thread_join(late, &result) != 0 || result) fail(35);
    return 0;
}
static void *reuse(void *argument) {
    struct Worker *worker = (struct Worker *)argument;
    for (int64_t round = 0; round < worker->rounds; round++) {
        int outer = round % 17 == 0;
        if (outer) pcc_thread_no_park_enter();
        pcc_py_gc_minor_graph_lock();
        if (pcc_thread_no_park_depth() != 1 + outer) fail(40);
        pcc_py_gc_minor_graph_lock();
        if (pcc_py_gc_minor_graph_lock_depth() != 2 || pcc_thread_no_park_depth() != 1 + outer) fail(41);
        counter++;
        pcc_py_gc_minor_graph_unlock();
        if (pcc_py_gc_minor_graph_lock_depth() != 1) fail(42);
        pcc_py_gc_minor_graph_unlock();
        if (pcc_py_gc_minor_graph_lock_depth() != 0 || pcc_thread_no_park_depth() != outer) fail(43);
        if (outer) pcc_thread_no_park_exit();
    }
    return 0;
}
/* This word is never published to fixture workers or runtime owners. Only
 * this phase acquires it, so first-CAS success is deterministic even if a
 * background collector uses the separate public graph word. While held, call
 * only thread-state diagnostics, not helpers requiring the public graph. */
static int32_t fast_word;
static int registered_fast_phase(void) {
    int64_t thread_id = pcc_current_thread_id();
    if (thread_id <= 0 || pcc_thread_no_park_depth() != 0
            || pcc_py_gc_minor_graph_lock_depth() != 0) return 60;
    for (int outer = 0; outer < 4; outer++) {
        for (int level = 0; level < outer; level++) pcc_thread_no_park_enter();
        if (__atomic_load_n(&fast_word, __ATOMIC_ACQUIRE) != 0) return 61;
        pcc_thread_graph_lock_acquire_for(&fast_word, outer);
        if (pcc_py_gc_minor_graph_lock_depth() != 1
                || pcc_thread_no_park_depth() != outer + 1
                || pcc_current_thread_id() != thread_id) return 62;
        pcc_thread_graph_lock_acquire_for(&fast_word, (outer + 1) % 4);
        if (pcc_py_gc_minor_graph_lock_depth() != 2
                || pcc_thread_no_park_depth() != outer + 1) return 63;
        if (pcc_thread_graph_lock_release(&fast_word) != 0) return 64;
        if (__atomic_load_n(&fast_word, __ATOMIC_ACQUIRE) != 1
                || pcc_py_gc_minor_graph_lock_depth() != 1
                || pcc_thread_no_park_depth() != outer + 1) return 65;
        if (pcc_thread_graph_lock_release(&fast_word) != 0) return 66;
        if (__atomic_load_n(&fast_word, __ATOMIC_ACQUIRE) != 0
                || pcc_py_gc_minor_graph_lock_depth() != 0
                || pcc_thread_no_park_depth() != outer) return 67;
        for (int level = 0; level < outer; level++) pcc_thread_no_park_exit();
        if (pcc_thread_no_park_depth() != 0
                || pcc_current_thread_id() != thread_id) return 68;
    }
    return 0;
}

int main(void) {
    if (pcc_threads_enabled() != 1) return 1;
    int backend = (int)pcc_gc_backend();
    pcc_current_thread_id();
    int fast_result = registered_fast_phase();
    if (fast_result != 0) return fast_result;
    void *handles[4] = {0, 0, 0, 0};
    pcc_py_gc_minor_graph_lock();
    if (tail() != 0) return 2;
    /* A fast-path holder with an empty queue has no waiter to hand over to. */
    for (int i = 0; i < 3; i++) {
        workers[i].id = i;
        uint64_t previous = tail();
        if (pcc_thread_start(&handles[i], queued_once, &workers[i]) != 0) return 3;
        if (!wait_tail_changes(previous)) return 4;
    }
    if (__atomic_load_n(&entered, __ATOMIC_ACQUIRE) != 0) return 5;
    if (pcc_thread_start(&handles[3], stopper, 0) != 0) return 6;
    int64_t deadline = now() + 5000000;
    while (!pcc_thread_stop_requested_acquire() && now() < deadline) { }
    if (!pcc_thread_stop_requested_acquire()) return 7;
    /* Outermost release services the stop only after releasing the word.
       Queued waiters remain no-park and drain before stopper can finish. */
    pcc_py_gc_minor_graph_unlock();
    for (int i = 0; i < 4; i++) {
        void *result = 0;
        if (pcc_thread_join(handles[i], &result) != 0 || result) return 8;
    }
    if (__atomic_load_n(&failure, __ATOMIC_ACQUIRE)) return (int)failure;
    if (!stop_completed || late_entered != 1 || entered != 3) return 9;
    if (order[0] != 0 || order[1] != 1 || order[2] != 2 || tail() != 0
            || handoff_payload != 3) return 10;
    for (int i = 0; i < 4; i++) {
        workers[i].rounds = ROUNDS;
        if (pcc_thread_start(&handles[i], reuse, &workers[i]) != 0) return 11;
    }
    for (int i = 0; i < 4; i++) {
        void *result = 0;
        if (pcc_thread_join(handles[i], &result) != 0 || result) return 12;
    }
    if (__atomic_load_n(&failure, __ATOMIC_ACQUIRE)) return (int)failure;
    if (counter != 4 * ROUNDS || tail() != 0
            || pcc_thread_no_park_depth() != 0 || pcc_py_gc_minor_graph_lock_depth() != 0) return 13;
    if (pcc_stop_the_world() != 0) return 14;
    if (tail() != 0) return 15;
    if (pcc_resume_world() != 0) return 16;
    printf("QUEUED_GRAPH_OK gc=%d fifo=012 reuse=%lld\n", backend, (long long)counter);
    return 0;
}
'''


@pytest.mark.integration
def test_queued_graph_native_handoff_stop_registration_and_reuse(tmp_path, threaded_pcc_runtime_archive):
    source = tmp_path / 'queued_graph.c'
    source.write_text(SOURCE)
    binary = tmp_path / 'queued_graph'
    compile_owned_c_with_runtime(source, binary, runtime_archive=threaded_pcc_runtime_archive)
    receipt = {'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
               'binary_sha256': hashlib.sha256(binary.read_bytes()).hexdigest(), 'runs': []}
    for backend in (0,):
        result = run_process_group_timeout(
            [str(binary)], timeout=45,
            env=dict(os.environ, PCC_GC_BACKEND=str(backend), PCC_THREADS='1', PCC_REFCOUNT_KIND='atomic'),
        )
        (tmp_path / f'gc{backend}.stdout').write_text(result.stdout)
        (tmp_path / f'gc{backend}.stderr').write_text(result.stderr)
        receipt['runs'].append({'backend': backend, 'returncode': result.returncode,
                                'stdout': result.stdout, 'stderr': result.stderr})
        (tmp_path / 'queued-graph.json').write_text(json.dumps(receipt, indent=2) + '\n')
        assert (result.returncode, result.stdout, result.stderr) == (
            0, f'QUEUED_GRAPH_OK gc={backend} fifo=012 reuse=1200\n', '',
        ), backend


SLEEPING_SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern int64_t pcc_thread_start(void **, void *(*)(void *), void *);
extern int64_t pcc_thread_join(void *, void **);
extern int64_t pcc_platform_sleep_ns(int64_t);
extern int32_t g_pcc_py_gc_minor_graph_lock;
extern void *pcc_graph_wait_context_head_py;

enum { WAITERS = 3, WORKERS = 8, ROUNDS = 40 };
static int64_t entered, failure, counter, finished;
static int64_t order[WAITERS];
static int64_t ids[WORKERS] = {0, 1, 2, 3, 4, 5, 6, 7};

static void fail(int64_t code) { __atomic_store_n(&failure, code, __ATOMIC_RELEASE); }
static uint64_t tail(void) {
    void *context = (void *)(uintptr_t)__atomic_load_n((uintptr_t *)&pcc_graph_wait_context_head_py, __ATOMIC_ACQUIRE);
    while (context) {
        if (*(void **)context == (void *)&g_pcc_py_gc_minor_graph_lock)
            return __atomic_load_n((uint64_t *)((char *)context + 16), __ATOMIC_ACQUIRE);
        context = *(void **)((char *)context + 8);
    }
    return 0;
}
static void *wait_once(void *argument) {
    pcc_py_gc_minor_graph_lock();
    order[entered++] = *(int64_t *)argument;
    pcc_py_gc_minor_graph_unlock();
    return 0;
}
/* Every hold outlasts a waiter's polls, so every handoff meets a sleeper. */
static void *hold_long(void *unused) {
    (void)unused;
    for (int64_t round = 0; round < ROUNDS; round++) {
        pcc_py_gc_minor_graph_lock();
        int64_t before = counter;
        pcc_platform_sleep_ns(200000);
        if (counter != before) fail(20);
        counter = before + 1;
        pcc_py_gc_minor_graph_unlock();
        if (pcc_thread_no_park_depth() != 0) fail(21);
    }
    __atomic_fetch_add(&finished, 1, __ATOMIC_ACQ_REL);
    return 0;
}

int main(void) {
    void *handles[WORKERS], *result = 0;
    pcc_current_thread_id();
    pcc_py_gc_minor_graph_lock();
    for (int i = 0; i < WAITERS; i++) {
        uint64_t previous = tail();
        if (pcc_thread_start(&handles[i], wait_once, &ids[i]) != 0) return 1;
        for (int polls = 0; tail() == previous; polls++) {
            if (polls == 5000) return 2;
            pcc_platform_sleep_ns(1000000);
        }
    }
    pcc_platform_sleep_ns(500000000);
    if (entered != 0) return 3;
    pcc_py_gc_minor_graph_unlock();
    for (int i = 0; i < WAITERS; i++)
        if (pcc_thread_join(handles[i], &result) != 0 || result) return 4;
    if (entered != 3 || order[0] != 0 || order[1] != 1 || order[2] != 2 || tail() != 0) return 5;

    for (int i = 0; i < WORKERS; i++)
        if (pcc_thread_start(&handles[i], hold_long, 0) != 0) return 6;
    int64_t stops = 0;
    while (__atomic_load_n(&finished, __ATOMIC_ACQUIRE) != WORKERS) {
        /* A stop waits for the sleepers: none of them counts as stopped. */
        if (pcc_stop_the_world() != 0) return 7;
        if (tail() != 0 || __atomic_load_n(&g_pcc_py_gc_minor_graph_lock, __ATOMIC_ACQUIRE) != 0) return 8;
        if (pcc_resume_world() != 0) return 9;
        stops++;
        pcc_platform_sleep_ns(3000000);
    }
    for (int i = 0; i < WORKERS; i++)
        if (pcc_thread_join(handles[i], &result) != 0 || result) return 10;
    if (__atomic_load_n(&failure, __ATOMIC_ACQUIRE)) return (int)failure;
    if (counter != WORKERS * ROUNDS || tail() != 0 || stops == 0) return 11;
    printf("SLEEPING_GRAPH_OK fifo=012 rounds=%lld\n", (long long)counter);
    return 0;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(dep='resource')
def test_long_graph_waits_sleep_and_hand_the_lock_over(tmp_path, threaded_pcc_runtime_archive):
    import resource

    source = tmp_path / 'sleeping_graph.c'
    source.write_text(SLEEPING_SOURCE)
    binary = tmp_path / 'sleeping_graph'
    compile_owned_c_with_runtime(source, binary, runtime_archive=threaded_pcc_runtime_archive)

    def cpu_seconds():
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        return usage.ru_utime + usage.ru_stime

    before = cpu_seconds()
    result = run_process_group_timeout(
        [str(binary)], timeout=45,
        env=dict(os.environ, PCC_GC_BACKEND='0', PCC_THREADS='1', PCC_REFCOUNT_KIND='atomic'),
    )
    used = cpu_seconds() - before
    assert (result.returncode, result.stdout, result.stderr) == (
        0, 'SLEEPING_GRAPH_OK fifo=012 rounds=320\n', '')
    # Three waiters of a 0.5 s hold use 1.5 s when they keep polling.
    assert used < 0.75
