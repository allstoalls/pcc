from __future__ import annotations

import os
import subprocess
import textwrap
from pathlib import Path

import pytest

from tests.owned_runtime_c_fixture import link_c_harness
from tests.python.vthread_pool_root_probe import CACHED_POOL_ROOT_PROBE

REPO_ROOT = Path(__file__).absolute().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"


def _slice_between(src: str, start: str, end: str) -> str:
    start_idx = src.index(start)
    end_idx = src.index(end, start_idx)
    return src[start_idx:end_idx]


def _compile(
    tmp_path: Path, source: str, runtime_archive: Path, *,
    extra_include_dirs: tuple[Path, ...] = (),
) -> Path:
    src = tmp_path / "vthread_ready_entry_pool_probe.c"
    exe = tmp_path / "vthread_ready_entry_pool_probe.out"
    src.write_text(CACHED_POOL_ROOT_PROBE + textwrap.dedent(source).lstrip(), encoding="utf-8")
    link_c_harness(
        src, exe, runtime_archive=runtime_archive,
        extra_include_dirs=(RUNTIME_DIR / "src", *extra_include_dirs),
    )
    return exe


@pytest.mark.integration
def test_completed_steps_drop_continuations_after_the_callback_returns(
    tmp_path: Path, threaded_pcc_runtime_archive: Path,
) -> None:
    """C ABI reference probe of the owned runtime, including captured data."""
    exe = _compile(tmp_path, r'''
        #include "py_runtime.h"
        #include "py_internal.h"
        #include <stdint.h>
        #include <stdio.h>
        #include <stdlib.h>

        static int callback_kept_capture;
        static int64_t resume(PyObject *thread, PyObject *continuation) {
            PyObject *value = py_continuation_get_slot(continuation, 0);
            if (value == NULL || py_list_len(value) != 0) return -1;
            if (py_virtual_thread_complete(thread, value) != 0) return -2;
            callback_kept_capture =
                ((PyVirtualThreadObject *)thread)->continuation == continuation
                && py_continuation_slot_count(continuation) == 1;
            py_decref(value);
            return callback_kept_capture ? 0 : -3;
        }
        int main(int argc, char **argv) {

            int32_t map[1] = {1};
            PyObject *value = py_list_new(0);
            PyObject *slots[1] = {value};
            PyObject *cont = py_continuation_new_typed(map, slots, (void *)&resume);
            if (value == NULL || cont == NULL) return 3;
            PyObject *thread = py_virtual_thread_new(cont);
            py_decref(value); value = NULL; slots[0] = NULL;
            py_decref(cont); cont = NULL;
            if (thread == NULL || py_virtual_thread_start(thread) != 0) return 4;
            if (py_virtual_thread_run_once() != 1 || !callback_kept_capture) return 5;
            if (((PyVirtualThreadObject *)thread)->continuation != NULL) return 6;
            (void)pcc_gc_collect(0);
            value = py_virtual_thread_result(thread);
            if (value == NULL || py_list_len(value) != 0) return 7;
            py_decref(value);
            py_decref(thread);
            puts("TERMINAL_CAPTURE_RELEASE_OK");
            return 0;
        }
    ''', threaded_pcc_runtime_archive)
    result = subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=30,
        env=dict(os.environ),
    )
    assert (result.returncode, result.stdout, result.stderr) == (
        0, "TERMINAL_CAPTURE_RELEASE_OK\n", "",
    )


def test_virtual_thread_ready_entry_pool_preserves_roots_across_backends(
    tmp_path: Path, pcc_runtime_archive: Path,
) -> None:
    exe = _compile(
        tmp_path,
        """
        #include "py_runtime.h"
        #include "py_internal.h"
        #include <stdio.h>
        #include <stdlib.h>

        static int empty_cached_root(void) {
            return cached_pool_roots() == 1 && pcc_gc_scheduler_root_count() == 1;
        }

        static int check_ready_pool(void) {
            if (pcc_gc_scheduler_root_count() != 0) return 0;

            for (int64_t i = 0; i < 192; i++) {
                PyObject *vt = py_virtual_thread_new(py_None);
                if (vt == 0) return 0;
                if (py_virtual_thread_start(vt) != 0) return 0;
                pcc_gc_release(vt);

                if (pcc_gc_scheduler_root_count() != 1) return 0;
                if (py_virtual_thread_ready_count() != 1) return 0;
                (void)pcc_gc_collect(0);

                PyObject *ready = py_virtual_thread_poll_ready();
                if (ready == 0) return 0;
                /* One bounded cached registration remains, holding NULL. */
                if (!empty_cached_root()) return 0;
                if (py_type_of(ready) != PY_TYPE_VIRTUAL_THREAD) return 0;
                if (py_virtual_thread_state(ready) != 2) return 0;
                if (py_virtual_thread_complete(ready, py_None) != 0) return 0;
                py_decref(ready);

                if (py_virtual_thread_ready_count() != 0) return 0;
                if (py_virtual_thread_timer_count() != 0) return 0;
                if (py_virtual_thread_io_wait_count() != 0) return 0;
                if (!empty_cached_root()) return 0;
            }
            if (py_virtual_thread_node_pool_stat(
                    PCC_VTHREAD_NODE_READY,
                    PCC_VTHREAD_POOL_ALLOCATIONS
                ) <= 0) return 0;
            if (py_virtual_thread_node_pool_stat(
                    PCC_VTHREAD_NODE_READY,
                    PCC_VTHREAD_POOL_REUSES
                ) <= 0) return 0;
            int64_t cached = py_virtual_thread_node_pool_stat(
                PCC_VTHREAD_NODE_READY,
                PCC_VTHREAD_POOL_CACHED
            );
            if (cached <= 0 || cached > 4096) return 0;
            return 1;
        }

        int main(void) {
            if (!check_ready_pool()) return 40;
            puts("READY_POOL_OK");
            return 0;
        }
        """,
        pcc_runtime_archive,
    )
    proc = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
    assert (proc.returncode, proc.stdout.strip(), proc.stderr) == (0, "READY_POOL_OK", "")


@pytest.mark.integration
def test_local_deque_overflow_and_queued_roots_on_five_collectors(
    tmp_path: Path, threaded_pcc_runtime_archive: Path,
) -> None:
    """C-linked runtime probe: one carrier deterministically fills its deque."""
    exe = _compile(tmp_path, r'''
        #define _DEFAULT_SOURCE 1
        #include "py_runtime.h"
        #include <stdint.h>
        #include <stdio.h>
        #include <stdlib.h>
        #include <unistd.h>

        extern int64_t py_virtual_thread_carrier_queue_depth(int64_t);
        /* Inspect the actual private layout accessor in this runtime probe. */
        extern void *user_py_virtual_thread_runtime__carrier_queue(int64_t);
        extern void *user_py_virtual_thread_runtime__node_pool_lock_word(int64_t);
        extern void *pcc_vthread_carrier_queues_py[];
        extern void *pcc_vthread_node_pool_locks_py[];
        enum { JOBS = 600 };
        static int seen[JOBS];
        static int executed, parent_done, failure;
        static int64_t parent_identity;

        static void fail(int code) {
            int expected = 0;
            __atomic_compare_exchange_n(&failure, &expected, code, 0,
                                        __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
        }

        static int start(void *resume) {
            int32_t frame_map[1] = {0};
            int result = -1;
            /* Raw C temporaries stay immobile until their queued root owns
               them; collection resumes after both local references retire. */
            (void)pcc_current_thread_id();
            pcc_thread_no_park_enter();
            PyObject *continuation = py_continuation_new_typed(frame_map, NULL, resume);
            if (continuation != NULL) {
                PyObject *thread = py_virtual_thread_new(continuation);
                py_decref(continuation);
                if (thread != NULL) {
                    result = (int)py_virtual_thread_start(thread);
                    py_decref(thread);
                }
            }
            pcc_thread_no_park_exit();
            return result;
        }

        static int64_t child(PyObject *thread, PyObject *continuation) {
            (void)continuation;
            int64_t index = py_virtual_thread_current_identity() - parent_identity - 1;
            if (index < 0 || index >= JOBS) fail(10);
            else if (__atomic_exchange_n(&seen[index], 1, __ATOMIC_ACQ_REL)) fail(11);
            __atomic_add_fetch(&executed, 1, __ATOMIC_ACQ_REL);
            return py_virtual_thread_complete(thread, py_None);
        }

        static int64_t parent(PyObject *thread, PyObject *continuation) {
            (void)continuation;
            parent_identity = py_virtual_thread_current_identity();
            for (int i = 0; i < JOBS; ++i) {
                if (start((void *)&child) != 0) { fail(12); break; }
            }
            /* No other carrier exists; none of these children can run yet. */
            if (py_virtual_thread_carrier_queue_depth(0) != 256) fail(13);
            if (py_virtual_thread_ready_count() != JOBS) fail(14);
            (void)pcc_gc_collect(0);
            __atomic_store_n(&parent_done, 1, __ATOMIC_RELEASE);
            return py_virtual_thread_complete(thread, py_None);
        }

        int main(int argc, char **argv) {

            uintptr_t storage = (uintptr_t)pcc_vthread_carrier_queues_py;
            for (int i = 0; i < 64; ++i) {
                uintptr_t queue = (uintptr_t)user_py_virtual_thread_runtime__carrier_queue(i);
                if (queue % 128 || queue < storage || queue + 2176 > storage + 17424 * 8) return 19;
            }
            storage = (uintptr_t)pcc_vthread_node_pool_locks_py;
            for (int i = 1; i <= 3; ++i) {
                uintptr_t word = (uintptr_t)user_py_virtual_thread_runtime__node_pool_lock_word(i);
                if (word % 128 || word < storage || word + 8 > storage + 64 * 8) return 20;
            }
            if (start((void *)&parent) != 0) return 3;
            if (py_virtual_thread_carrier_pool_start(1) != 1) return 4;
            for (int i = 0; i < 20000; ++i) {
                if (__atomic_load_n(&failure, __ATOMIC_ACQUIRE)) break;
                if (__atomic_load_n(&parent_done, __ATOMIC_ACQUIRE)
                    && __atomic_load_n(&executed, __ATOMIC_ACQUIRE) == JOBS) break;
                pcc_thread_safepoint();
                usleep(100);
            }
            if (py_virtual_thread_carrier_pool_stop() != 1) return 5;
            if (failure) return failure;
            if (executed != JOBS || !parent_done) return 15;
            for (int i = 0; i < JOBS; ++i) if (seen[i] != 1) return 16;
            if (py_virtual_thread_ready_count() != 0) return 17;
            int64_t cached = cached_pool_roots();
            if (cached <= 0 || pcc_gc_scheduler_root_count() != cached) return 18;
            puts("deque-overflow-roots-ok");
            return 0;
        }
    ''', threaded_pcc_runtime_archive)
    result = subprocess.run([str(exe)], capture_output=True,
                            text=True, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (
        0, "deque-overflow-roots-ok\n", "",
    ), (result.stdout, result.stderr)
