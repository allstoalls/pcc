"""Virtual-thread timer ordering, equal-deadline FIFO, partial drains and batches."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest




# The probe drives the scheduler timer path directly. Each virtual thread
# carries a single continuation slot holding its integer label (as a py int
# object), so wake order is observable by draining the ready queue after
# poll_timers. All inserted timers are made due at once by a single wait, so
# the wake ordering is decided by the min-heap (deadline, seq), not by when
# the poll happens; see the module docstring for how each phase stays immune
# to ms-clock ticks between the individual parks.
_PROBE = r"""
#include "py_runtime.h"
#include "py_internal.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>

/* Retry budget for the phases that need a timing window (see below). Real
 * ordering bugs fail on every attempt, so retrying never masks one. */
#define PROBE_MAX_ATTEMPTS 50
extern int64_t pcc_platform_wall_time_us(void);
extern int64_t pcc_platform_sleep_ns(int64_t);

static void resume_a(void) {}

/* Same clock and arithmetic as the scheduler's pcc_vthread_now_ms(). */
static int64_t probe_now_ms(void) {
    return pcc_platform_wall_time_us() / 1000;
}

static PyObject *make_vthread(int64_t label) {
    int32_t frame_map[1] = {1};
    PyObject *slots[1] = {0};
    PyObject *local = py_int_from_i64(label);
    if (local == 0) return 0;
    pcc_gc_store_root(&slots[0], local);
    PyObject *cont = py_continuation_new(frame_map, slots, (void *)&resume_a);
    pcc_gc_store_root(&slots[0], 0);
    pcc_gc_release(local);
    if (cont == 0) return 0;
    PyObject *vt = py_virtual_thread_new(cont);
    pcc_gc_release(cont);
    return vt;
}

static int64_t vthread_label(PyObject *vthread) {
    PyVirtualThreadObject *vt = (PyVirtualThreadObject *)vthread;
    PyObject *cont = pcc_gc_load_ptr(vthread, &vt->continuation);
    if (cont == 0) return -1;
    PyObject *got = py_continuation_get_slot(cont, 0);
    if (got == 0) return -1;
    int overflow = 0;
    int64_t v = py_int_to_i64(got, &overflow);
    py_decref(got);
    if (overflow) return -1;
    return v;
}

/* Sleep `delay_ms` on a fresh vthread labelled `label`; returns 0 on success. */
static int park_timer(int64_t label, int64_t delay_ms) {
    PyObject *vt = make_vthread(label);
    if (vt == 0) return -1;
    int rc = py_virtual_thread_sleep(vt, delay_ms);
    pcc_gc_release(vt);
    return rc;
}

/* Drain every currently-ready vthread into out[] (labels), completing each.
 * Returns the count drained (<= cap). */
static int64_t drain_ready(int64_t *out, int64_t cap) {
    int64_t n = 0;
    for (;;) {
        PyObject *ready = py_virtual_thread_poll_ready();
        if (ready == 0) break;
        if (n < cap) out[n] = vthread_label(ready);
        n++;
        py_virtual_thread_complete(ready, py_None);
        py_decref(ready);
    }
    return n;
}

/* --- ordering: out-of-order inserts wake in ascending-deadline order ------ */
static int check_order(void) {
    /* Insert delays out of order; all are short so a single wait makes them
     * all due at once -> wake order is decided purely by the min-heap.
     * Each park computes deadline = now_ms + delay from its own clock read,
     * so the label-derived expected order only holds when all five parks
     * land inside a window narrower than the 10ms delay spacing. Bracket the
     * parks with clock reads: when the window is too wide (this worker was
     * descheduled), skip only the order assertion and retry; the count and
     * drain-total invariants are clock-independent and always asserted. */
    static const int64_t delays[5] = {50, 10, 40, 20, 30};
    for (int attempt = 0; attempt < PROBE_MAX_ATTEMPTS; attempt++) {
        int64_t t0 = probe_now_ms();
        for (int i = 0; i < 5; i++)
            if (park_timer(delays[i], delays[i]) != 0) return 0;
        int64_t t1 = probe_now_ms();
        if (py_virtual_thread_timer_count() != 5) return 0;
        pcc_platform_sleep_ns(90000000); /* past 50ms (oversleeping only makes all more due) */
        if (py_virtual_thread_poll_timers() != 5) return 0;
        if (py_virtual_thread_timer_count() != 0) return 0;
        int64_t got[8];
        int64_t n = drain_ready(got, 8);
        if (n != 5) return 0;
        if (t1 - t0 >= 10) continue; /* deadlines may interleave: retry */
        /* labels == delays, so ascending deadline == 10,20,30,40,50 */
        if (got[0] != 10 || got[1] != 20 || got[2] != 30
            || got[3] != 40 || got[4] != 50) return 0;
        return 1;
    }
    return 0;
}

/* --- FIFO among equal deadlines ------------------------------------------- */
static int check_fifo_equal(void) {
    /* Same delay for all four: each deadline is its own park's now_ms + 25,
     * so deadlines are nondecreasing in insertion order and the seq tiebreak
     * keeps equal deadlines FIFO -> wake order is the insertion order
     * 100,101,102,103 no matter how the ms clock ticks between parks. */
    for (int64_t label = 100; label <= 103; label++)
        if (park_timer(label, 25) != 0) return 0;
    pcc_platform_sleep_ns(60000000);
    if (py_virtual_thread_poll_timers() != 4) return 0;
    int64_t got[8];
    int64_t n = drain_ready(got, 8);
    if (n != 4) return 0;
    if (got[0] != 100 || got[1] != 101 || got[2] != 102 || got[3] != 103)
        return 0;
    return 1;
}

/* --- partial expiry leaves a future timer registered, then drains it ------ */
static int check_partial_retention(void) {
    /* usleep(40ms) only guarantees a minimum: a descheduled worker can blow
     * past timer 3's 120ms deadline before the first poll. Waking all three
     * then means the retention window was missed, not violated -- drain and
     * retry. Any other unexpected wake count is a real failure. */
    for (int attempt = 0; attempt < PROBE_MAX_ATTEMPTS; attempt++) {
        if (park_timer(1, 10) != 0) return 0;
        if (park_timer(2, 10) != 0) return 0;
        if (park_timer(3, 120) != 0) return 0; /* later, but drainable in-test */
        if (py_virtual_thread_timer_count() != 3) return 0;
        pcc_platform_sleep_ns(40000000); /* past 10ms, before 120ms (unless descheduled) */
        int64_t woken = py_virtual_thread_poll_timers();
        int64_t got[8];
        if (woken == 3) { /* stalled past 120ms: window missed, retry */
            if (py_virtual_thread_timer_count() != 0) return 0;
            if (drain_ready(got, 8) != 3) return 0;
            continue;
        }
        if (woken != 2) return 0;
        /* id 3 not yet due -> still registered (root retained across the
         * poll). Wake order {1, 2} is deadline/FIFO-robust: deadlines are
         * nondecreasing in insertion order (10, 10, 120ms delays). */
        if (py_virtual_thread_timer_count() != 1) return 0;
        int64_t n = drain_ready(got, 8);
        if (n != 2) return 0;
        if (got[0] != 1 || got[1] != 2) return 0;
        /* Now drain the retained future timer so global state resets cleanly. */
        pcc_platform_sleep_ns(120000000); /* past 120ms */
        if (py_virtual_thread_poll_timers() != 1) return 0;
        if (py_virtual_thread_timer_count() != 0) return 0;
        n = drain_ready(got, 8);
        if (n != 1 || got[0] != 3) return 0;
        return 1;
    }
    return 0;
}

/* --- large-N drain crosses the internal drain batch (64) ------------------ */
static int check_large_n(void) {
    const int64_t N = 200; /* > PCC_VTHREAD_TIMER_DRAIN_BATCH */
    for (int64_t label = 0; label < N; label++) {
        /* One shared delay for every timer: each deadline is that park's own
         * now_ms + 5, so deadlines are nondecreasing in insertion order no
         * matter how often the ms clock ticks during this loop, and the
         * heap's seq tiebreak makes the wake order exactly the insertion
         * order 0..N-1. (Distinct per-label delays would re-derive expected
         * deadlines from the labels, silently assuming all N parks share one
         * clock read -- the insert loop routinely spans a ms boundary.) */
        if (park_timer(label, 5) != 0) return 0;
    }
    if (py_virtual_thread_timer_count() != N) return 0;
    pcc_platform_sleep_ns(40000000);
    if (py_virtual_thread_poll_timers() != N) return 0;
    if (py_virtual_thread_timer_count() != 0) return 0;
    int64_t got[256];
    int64_t n = drain_ready(got, 256);
    if (n != N) return 0;
    /* Exactly insertion order: nondecreasing deadlines with FIFO seq
     * tiebreak inside each equal-deadline run. */
    for (int64_t i = 0; i < N; i++)
        if (got[i] != i) return 0;
    return 1;
}

static int check_scheduler(void) {
    /* Each sub-check fully drains its own timers (timer_count back to 0), so
     * the global scheduler heap starts each phase clean. */
    if (!check_order()) return 0;
    if (!check_fifo_equal()) return 0;
    if (!check_partial_retention()) return 0;
    if (!check_large_n()) return 0;
    return py_virtual_thread_timer_count() == 0
        && py_virtual_thread_ready_count() == 0;
}

int main(void) {
    if (!check_scheduler()) return 40;
    puts("TIMER_HEAP_OK");
    return 0;
}
"""


@pytest.mark.parametrize("runtime_fixture", ["pcc_runtime_archive", "threaded_pcc_runtime_archive"])
def test_timer_heap_scheduler_ordering(tmp_path, request, runtime_fixture):
    from tests.owned_runtime_c_fixture import link_c_harness

    source = tmp_path / "timer_heap.c"
    binary = tmp_path / "timer_heap"
    source.write_text(_PROBE)
    archive = request.getfixturevalue(runtime_fixture)
    runtime = Path(__file__).resolve().parents[2] / "pcc/runtime"
    link_c_harness(source, binary, runtime_archive=archive, extra_include_dirs=(runtime / "src",))
    run = subprocess.run([binary], capture_output=True, text=True, timeout=60)
    assert (run.returncode, run.stdout.strip(), run.stderr) == (0, "TIMER_HEAP_OK", "")
